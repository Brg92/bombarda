# Domain Model

> Status: **draft** (backlog task M0-4). Design only: the code blocks are pseudocode with Python syntax, not product code.
> Names, fields and signatures can change when the architecture spikes are done (see [§8](#8-pending-spike-outcomes)) and when vertical slices arrive ([ADR-0001](adr/0001-clean-architecture-vertical-slices.md)).

References: [Specification §4](00-specification.md) · [ADRs](adr/) · [Backlog](02-backlog.md) · [Spikes](05-spikes.md) · [Crash catalog](../fixtures/dummy-app/CRASH-CATALOG.md)

---

## 1. Principles

- **Standard library only** ([ADR-0005](adr/0005-pure-domain-pydantic-in-adapters.md)). Pydantic stays in adapters, which map validated models to domain objects.
- **Frozen dataclasses** (`@dataclass(frozen=True)`). Collections are `tuple` and `frozenset`; "changing" an object returns a new one. There are two documented exceptions: `Secret` is not a dataclass ([§2.2](#22-secrets-and-text-input)) and `SessionContext` is mutable ([§3.6](#36-sessioncontext)).
- **Invariants in `__post_init__`**, which raises a domain exception. An invalid object cannot exist.
- **No I/O.** The domain may hold a `pathlib.Path` as a value but never opens it. Parsing device output (logcat, UI XML, manifests) belongs to adapters.
- **Synchronous domain** ([ADR-0008](adr/0008-async-core-thread-bridged-adapters.md)): no `asyncio` import. Ports declare `async def` signatures and use `collections.abc` types. The one method that returns a stream is a plain `def` returning `AsyncIterator`, which is how an asynchronous generator is typed.
- **Time** is a timezone-aware `datetime` in UTC; durations are `timedelta`. Adapters convert device timestamps to host time before building domain objects.
- **Platform neutrality** ([ADR-0003](adr/0003-no-ios-placeholders.md)): no ADB serials, logcat lines or Android library types in signatures. See inconsistency I-1 for the Android vocabulary that remains.

### Errors

```python
class BombardaError(Exception): ...
class InvariantViolation(BombardaError, ValueError): ...   # raised by __post_init__

class PortError(BombardaError): ...                        # raised by adapters through ports
class DeviceUnavailable(PortError): ...
class CommandFailed(PortError): ...
class UnsupportedCommand(PortError): ...
class AnalysisFailed(PortError): ...
class CaptureFailed(PortError): ...
class NavigationFailed(PortError): ...
```

A crash of the target app is **data**, never an exception.

### Where each element is introduced

| Milestone | Elements |
|---|---|
| M1 | value objects, `AppMetadata`, `UINode`, `CrashEvent`, `ActionCommand`, events, `SessionContext`, `DeviceDriver`, `CrashSentinel`, `StaticAnalyzer` |
| M2 | `PlatformFactory` |
| M3 | `CrashSignature`, `CrashGroup`, `CommandRingBuffer` |
| M4 | `UIAdapter`, `ScreenState`, `StateHash`, `NavigationGraph` |
| M5 | `NavigatorPort`, secret placeholders in text input |
| M6 | severity classification, deobfuscated stack traces |

---

## 2. Value objects

### 2.1 Identity, geometry and configuration

```python
@dataclass(frozen=True)
class PackageName:
    value: str
    # matches [A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+ ; at most 255 characters

@dataclass(frozen=True)
class DeviceId:
    value: str                     # opaque to the domain; non-empty, no whitespace

@dataclass(frozen=True)
class SessionId:
    value: str                     # non-empty

@dataclass(frozen=True)
class Coordinates:
    x: int                         # device pixels, >= 0
    y: int                         # device pixels, >= 0

@dataclass(frozen=True)
class Bounds:
    left: int
    top: int
    right: int                     # >= left
    bottom: int                    # >= top
    # negative values are valid (off-screen nodes), zero area is valid
    # center() -> Coordinates raises InvariantViolation if the area is zero or the center is off-screen

@dataclass(frozen=True)
class Seed:
    value: int                     # 0 <= value < 2**63
    # derive(label: str) -> Seed : stable SHA-256 derivation, one independent stream per chaos vector
```

```python
class IntensityProfile(Enum):      # ADR-0004
    LIGHT = "light"
    MAXIMA = "maxima"
    # default_duration: 3 min / 30 min (ADR-0010)
    # vectors: frozenset[ChaosVector]

class NavigationMode(Enum):        # ADR-0004
    LLM = "llm"                    # default
    BLIND = "blind"                # no LLM calls

class ChaosVector(Enum):
    INPUT_FUZZING = "input_fuzzing"
    ROTATION = "rotation"
    INTENT_FUZZING = "intent_fuzzing"
    CONCURRENCY = "concurrency"
    NETWORK = "network"
    PERMISSIONS = "permissions"
    PROCESS_LIFECYCLE = "process_lifecycle"

@dataclass(frozen=True)
class SessionConfig:
    intensity: IntensityProfile
    navigation: NavigationMode
    active_duration: timedelta     # > 0; setup and teardown excluded (ADR-0010)
    seed: Seed
    history_size: int              # >= 1; capacity of the command ring buffer (ADR-0011)
    model: str | None = None       # required (non-empty) when navigation is LLM (ADR-0018)
```

Proposed vector sets (see open question Q-5): `LIGHT` = input fuzzing, rotation, intent fuzzing; `MAXIMA` = all.

### 2.2 Secrets and text input

[ADR-0014](adr/0014-test-credential-handling.md): real values never reach logs, the ring buffer, reports or the LLM.

```python
@final
class Secret:                      # NOT a dataclass: asdict() and fields() would expose the value
    __slots__ = ("_value",)
    def __init__(self, value: str) -> None: ...     # non-empty
    def reveal(self) -> str: ...                    # called only by the DeviceDriver adapter
    def __str__(self) -> str: ...                   # "***"
    def __repr__(self) -> str: ...                  # "***"
    def __format__(self, spec: str) -> str: ...     # "***"
    def __reduce__(self) -> NoReturn: ...           # cannot be pickled
    def __copy__(self) -> Secret: ...               # returns self
    def __deepcopy__(self, memo: object) -> Secret: ...

class Placeholder(Enum):
    USERNAME = "{{username}}"
    PASSWORD = "{{password}}"

@dataclass(frozen=True)
class TextTemplate:
    parts: tuple[str | Placeholder, ...]
    # structured, never parsed from a string: a fuzz payload containing "{{password}}" stays literal text
```

Typed values can reappear in the UI tree, screenshots and logs. A pure function `mask_secrets(text, secrets) -> str` is proposed so that every captured text is masked before it is stored or sent (see I-6 and Q-4).

### 2.3 Intents and deep links

```python
class ComponentKind(Enum):
    ACTIVITY = "activity"
    SERVICE = "service"
    RECEIVER = "receiver"
    PROVIDER = "provider"

@dataclass(frozen=True)
class ComponentName:
    package: PackageName
    class_name: str                # non-empty, fully qualified
    kind: ComponentKind

class ExtraType(Enum):
    STRING = "string"
    BOOLEAN = "boolean"
    INT = "int"
    LONG = "long"
    FLOAT = "float"
    URI = "uri"
    COMPONENT = "component"
    INT_LIST = "int_list"
    STRING_LIST = "string_list"
    NULL = "null"

@dataclass(frozen=True)
class IntentExtra:
    key: str                       # non-empty
    type: ExtraType
    value: str | bool | int | float | tuple[int, ...] | tuple[str, ...] | None
    # the Python type of value matches `type`; None if and only if type is NULL

@dataclass(frozen=True)
class IntentSpec:
    action: str | None = None
    component: ComponentName | None = None
    data_uri: str | None = None    # deliberately NOT validated as a URI: fuzzed values are legitimate
    extras: tuple[IntentExtra, ...] = ()   # keys are unique
    categories: tuple[str, ...] = ()
    flags: int = 0                 # >= 0
    # at least one of action, component, data_uri is set
```

The type of an extra is declared, so "wrong type" fuzzing (INT-02) means choosing a type the target does not expect, not breaking the value object. Because payloads are deliberately hostile, quoting and escaping them for a device shell is the adapter's responsibility.

### 2.4 UI stack, crash kind and severity

```python
class UiStack(Enum):
    VIEWS = "views"
    COMPOSE = "compose"
    FLUTTER = "flutter"
    REACT_NATIVE = "react_native"
    WEBVIEW = "webview"
    CUSTOM_DRAWN = "custom_drawn"  # canvas and game engines: no useful tree (ADR-0016)
    UNKNOWN = "unknown"
    # an app has a frozenset of stacks (hybrid apps are common)

class CrashKind(Enum):
    JAVA = "java"                  # fatal Java or Kotlin exception
    NATIVE = "native"              # fatal signal
    ANR = "anr"
    NON_FATAL = "non_fatal"        # logged exception, process survives
    STRICT_MODE = "strict_mode"
    # is_failure: True for JAVA, NATIVE, ANR (drives the --ci exit code, see Q-3)

class Severity(IntEnum):           # ADR-0015; ordered, so max() picks the worst
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4
```

### 2.5 Stack traces and crash signature

```python
@dataclass(frozen=True)
class StackFrame:
    owner: str                     # class (managed code) or library (native); non-empty
    symbol: str | None             # method or native symbol
    file: str | None = None
    line: int | None = None        # >= 1
    offset: int | None = None      # native only, >= 0

@dataclass(frozen=True)
class StackTrace:
    error_type: str                # exception class or signal name; non-empty
    message: str | None
    frames: tuple[StackFrame, ...]
    cause: StackTrace | None = None
    # root_cause() -> StackTrace : the deepest element of the cause chain

class SignaturePrecision(Enum):
    FULL = "full"                  # error type and application frames
    PARTIAL = "partial"            # error type and framework frames only
    MINIMAL = "minimal"            # no frames available

@dataclass(frozen=True)
class CrashSignature:
    kind: CrashKind
    error_type: str
    frames: tuple[str, ...]        # normalized "owner.symbol", at most 5
    precision: SignaturePrecision  # MINIMAL if and only if frames is empty
    # digest -> str : SHA-256 of (kind, error_type, frames); precision is not part of identity
```

Normalization is a pure domain function, `signature_of(event, app_namespaces) -> CrashSignature`:

1. Use the **root cause**, not the wrapper (`RuntimeException: Unable to start activity` is not the error).
2. Drop the message, which carries dynamic values.
3. Keep up to 5 frames owned by the application; if there are none, the top 5 frames (`PARTIAL`).
4. Drop file names, line numbers, addresses and lambda or synthetic-class counters.
5. Native: signal plus (library, symbol). When a symbol is missing, keep the library offset, the only discriminator left.
6. ANR: main-thread frames of the application. Without a trace, the error type alone (`MINIMAL`).
7. StrictMode: violation type plus application frames.

Two occurrences are the same crash when their digests are equal.

---

## 3. Entities

### 3.1 Device and application

```python
class DeviceKind(Enum):
    PHYSICAL = "physical"
    VIRTUAL = "virtual"

class DeviceLink(Enum):
    USB = "usb"
    NETWORK = "network"            # network chaos would cut the control channel (R-03, S-05)
    LOCAL = "local"                # emulator on the host

@dataclass(frozen=True)
class DeviceInfo:
    id: DeviceId
    kind: DeviceKind
    link: DeviceLink
    model: str
    os_api_level: int              # >= 1
    rooted: bool
    abis: tuple[str, ...]          # for split selection (ADR-0009)

@dataclass(frozen=True)
class AppArtifact:
    base: Path
    splits: tuple[Path, ...] = ()

@dataclass(frozen=True)
class EntryPoint:
    component: ComponentName
    exported: bool
    actions: tuple[str, ...] = ()
    deep_links: tuple[str, ...] = ()       # URI patterns, e.g. "dummy://item/{id}"
    permission: str | None = None          # permission required to call it

@dataclass(frozen=True)
class AppMetadata:
    package: PackageName
    version_name: str | None
    version_code: int              # >= 0
    target_api_level: int          # >= 1
    debuggable: bool
    entry_points: tuple[EntryPoint, ...]   # components are unique and belong to `package`
    permissions: tuple[str, ...]
    ui_stacks: frozenset[UiStack]          # never empty; {UNKNOWN} when undetected
    native_libraries: tuple[str, ...]
    namespaces: tuple[str, ...]            # code prefixes that make a frame "application owned"
    declared_destinations: tuple[str, ...] = ()   # from declarative navigation graphs (spec §5)
```

### 3.2 Screen: `UINode` and `ScreenState`

```python
class NodeRole(Enum):
    BUTTON = "button"
    TEXT_INPUT = "text_input"
    TEXT = "text"
    IMAGE = "image"
    TOGGLE = "toggle"
    LIST = "list"
    WEB_CONTENT = "web_content"
    CONTAINER = "container"
    OTHER = "other"

class NodeTrait(Enum):
    CLICKABLE = "clickable"
    LONG_CLICKABLE = "long_clickable"
    SCROLLABLE = "scrollable"
    FOCUSABLE = "focusable"
    ENABLED = "enabled"
    CHECKED = "checked"
    PASSWORD = "password"

@dataclass(frozen=True)
class UINode:
    role: NodeRole
    bounds: Bounds
    traits: frozenset[NodeTrait]
    class_name: str | None = None
    resource_id: str | None = None
    text: str | None = None        # must be None for PASSWORD nodes
    description: str | None = None
    children: tuple[UINode, ...] = ()

@dataclass(frozen=True)
class NodeSelector:                # how a command remembers its target, for replay and reports
    resource_id: str | None = None
    description: str | None = None
    text: str | None = None
    index: int = 0                 # >= 0; at least one of the three fields above is set

@dataclass(frozen=True)
class StateHash:
    value: str                     # 64 hexadecimal characters

@dataclass(frozen=True)
class ScreenState:
    root: UINode                   # already pruned by the adapter
    screen_label: str | None       # activity or window name, informational
    stacks: frozenset[UiStack]
    captured_at: datetime
    # state_hash -> StateHash
```

**State hash** (pure function over `ScreenState`, proposed in the domain, see Q-9):

- includes role, resource id, `CLICKABLE`, `LONG_CLICKABLE`, `SCROLLABLE`, `PASSWORD` and the tree shape;
- excludes text, descriptions, bounds, `CHECKED`, `ENABLED` and focus;
- collapses consecutive siblings with identical subtree hashes, so a list of 3 rows equals a list of 30;
- includes `screen_label` when present.

### 3.3 `NavigationGraph`

```python
@dataclass(frozen=True)
class DeclaredDestination:
    name: str                      # known from static analysis, not yet observed

GraphNode = StateHash | DeclaredDestination

@dataclass(frozen=True)
class Transition:
    source: GraphNode
    command: ActionCommand
    target: GraphNode
    count: int = 1                 # >= 1

@dataclass(frozen=True)
class NavigationGraph:
    nodes: frozenset[GraphNode] = frozenset()
    transitions: tuple[Transition, ...] = ()
    # every transition connects nodes that are in `nodes`
    # with_transition(source, command, target) -> NavigationGraph
    # visited() -> frozenset[StateHash]
    # tried(source) -> tuple[ActionCommand, ...]      (guides exploration away from loops)
```

### 3.4 `ActionCommand` hierarchy

Every action on the device is a command: plain data, no behavior, serializable for replay ([ADR-0011](adr/0011-replay-and-rerun.md)). The `DeviceDriver` adapter interprets it.

```python
@dataclass(frozen=True)
class ActionCommand:               # abstract
    kind: ClassVar[str]            # stable serialization tag

class Orientation(Enum):
    PORTRAIT = "portrait"
    LANDSCAPE = "landscape"

class NetworkState(Enum):
    ONLINE = "online"
    OFFLINE = "offline"

# --- input
@dataclass(frozen=True)
class TapCommand(ActionCommand):
    point: Coordinates
    target: NodeSelector | None = None

@dataclass(frozen=True)
class TapBurstCommand(ActionCommand):      # concurrency_hammer
    point: Coordinates
    count: int                             # >= 2
    interval: timedelta                    # >= 0
    target: NodeSelector | None = None

@dataclass(frozen=True)
class LongPressCommand(ActionCommand):
    point: Coordinates
    duration: timedelta                    # > 0

@dataclass(frozen=True)
class SwipeCommand(ActionCommand):
    start: Coordinates
    end: Coordinates                       # != start
    duration: timedelta                    # > 0

@dataclass(frozen=True)
class InputTextCommand(ActionCommand):     # types into the focused field, or into target
    text: TextTemplate                     # secrets appear only as placeholders
    target: NodeSelector | None = None

@dataclass(frozen=True)
class BackCommand(ActionCommand): ...

# --- environment
@dataclass(frozen=True)
class SendIntentCommand(ActionCommand):
    intent: IntentSpec

@dataclass(frozen=True)
class RotateCommand(ActionCommand):
    orientation: Orientation

@dataclass(frozen=True)
class SetNetworkCommand(ActionCommand):
    state: NetworkState

@dataclass(frozen=True)
class RevokePermissionCommand(ActionCommand):
    permission: str                        # non-empty

@dataclass(frozen=True)
class GrantPermissionCommand(ActionCommand):    # restores state in TEARDOWN
    permission: str

# --- lifecycle
@dataclass(frozen=True)
class LaunchAppCommand(ActionCommand): ...
@dataclass(frozen=True)
class StopAppCommand(ActionCommand): ...        # force stop
@dataclass(frozen=True)
class BackgroundAppCommand(ActionCommand): ...
@dataclass(frozen=True)
class ForegroundAppCommand(ActionCommand): ...
@dataclass(frozen=True)
class KillProcessCommand(ActionCommand): ...    # as the system would, keeping the task
@dataclass(frozen=True)
class ClearAppDataCommand(ActionCommand): ...   # --wipe
```

Serialization: a pure pair `to_record(command) -> Mapping[str, object]` and `from_record(record) -> ActionCommand` using only primitive values, the `kind` tag and a schema version. Encoding to JSON and writing files belong to the reporting adapter. `from_record(to_record(c)) == c` is a property-based test ([ADR-0019](adr/0019-testing-strategy.md)).

Some commands kill the process on purpose (stop, kill, clear data, and permission revocation on Android). They must not be reported as crashes.

### 3.5 `CommandRingBuffer`, `CrashEvent` and `CrashGroup`

```python
class CommandStatus(Enum):
    DONE = "done"
    FAILED = "failed"

@dataclass(frozen=True)
class CommandResult:
    status: CommandStatus
    detail: str | None = None

@dataclass(frozen=True)
class ExecutedCommand:
    sequence: int                  # >= 0, strictly increasing within a session
    command: ActionCommand
    started_at: datetime
    finished_at: datetime          # >= started_at; replay reproduces the gaps (races need timing)
    result: CommandResult
    state_before: StateHash | None = None

@dataclass(frozen=True)
class CommandRingBuffer:
    capacity: int                  # >= 1
    entries: tuple[ExecutedCommand, ...] = ()   # len <= capacity, increasing sequence
    dropped: int = 0               # >= 0; > 0 means the history is partial
    # append(entry) -> CommandRingBuffer
    # until(instant) -> tuple[ExecutedCommand, ...]  : entries started at or before instant
```

Crashes are detected asynchronously, sometimes seconds late (ANR, system reports), so more commands may have run in between. The history attached to a crash is `until(crash.occurred_at)`, not the whole buffer. Chaos vectors send commands through a single executor, one at a time, so the history has one order.

```python
@dataclass(frozen=True)
class CrashEvent:                  # what the sentinel observed, with no interpretation
    id: str                        # non-empty, unique within a session
    kind: CrashKind
    package: PackageName
    process: str                   # may differ from the package (secondary processes)
    pid: int | None                # > 0
    occurred_at: datetime
    error_type: str                # exception class, signal, ANR reason category or violation name;
                                   # never carries dynamic values
    stack: StackTrace | None       # required for JAVA
    raw_report: str                # opaque excerpt for forensics, already masked

class TriggerClass(Enum):
    USER_FLOW = "user_flow"
    EXTERNAL_INTENT = "external_intent"
    UNKNOWN = "unknown"

@dataclass(frozen=True)
class CrashFacts:                  # context the sentinel cannot know, added by the application
    trigger: TriggerClass
    during_startup: bool
    in_crash_loop: bool

@dataclass(frozen=True)
class CrashOccurrence:
    event: CrashEvent
    facts: CrashFacts
    history: tuple[ExecutedCommand, ...]
    history_truncated: bool

@dataclass(frozen=True)
class CrashGroup:                  # one finding in the report
    signature: CrashSignature
    occurrences: tuple[CrashOccurrence, ...]    # non-empty
    # severity -> Severity : max(classify(o.event.kind, o.facts) for o in occurrences)
    # add(occurrence) -> CrashGroup
```

Deduplication **groups** occurrences instead of discarding them, because a later occurrence can raise the severity.

**Severity rules** (pure function `classify(kind, facts) -> Severity`, first match wins):

| # | Condition | Severity |
|---|---|---|
| 1 | kind is `NON_FATAL` or `STRICT_MODE` | LOW |
| 2 | kind is `NATIVE` | CRITICAL |
| 3 | kind is `ANR` | MEDIUM |
| 4 | `in_crash_loop` or `during_startup` | CRITICAL |
| 5 | `trigger` is `EXTERNAL_INTENT` | MEDIUM |
| 6 | otherwise (`USER_FLOW` or `UNKNOWN`) | HIGH |

How the facts are established (proposed, see Q-1, Q-2 and Q-10):

- `trigger` is `EXTERNAL_INTENT` when the last command before the crash is `SendIntentCommand`. "Reachable **only** through a malformed Intent" cannot be proven from one occurrence: taking the maximum over the group implements it.
- `during_startup`: the last command is `LaunchAppCommand` and the app crashed before showing a stable screen. A process started by an Intent, or restored after a kill, is **not** a startup.
- `in_crash_loop`: the app crashed on two consecutive launches with no other input.

### 3.6 `SessionContext`

All session state lives here and is injected ([ADR-0012](adr/0012-single-device-per-session.md)); there are no global singletons. It is the one **mutable** aggregate: it holds immutable values and is changed only from the event loop (Q-8).

```python
@dataclass
class SessionContext:
    id: SessionId
    config: SessionConfig
    device: DeviceInfo
    secrets: Mapping[Placeholder, Secret]
    history: CommandRingBuffer
    app: AppMetadata | None = None             # known after BOOTSTRAP
    graph: NavigationGraph = field(default_factory=NavigationGraph)
    screen: ScreenState | None = None
    crashes: dict[str, CrashGroup] = field(default_factory=dict)   # key: signature digest
    active_elapsed: timedelta = timedelta()    # never exceeds the budget by more than one command
```

The state machine phase is deliberately absent: it is defined by task M0-5.

---

## 4. Domain events

Events are immutable facts. The **application layer** publishes them on the asynchronous bus (M1-7).

```python
@dataclass(frozen=True)
class DomainEvent:
    session: SessionId
    at: datetime

class RestartReason(Enum):
    AFTER_CRASH = "after_crash"
    AFTER_HANG = "after_hang"
    LEFT_APP = "left_app"
    PLANNED = "planned"            # requested by a chaos vector

class EndReason(Enum):
    TIMEOUT = "timeout"
    EXHAUSTED = "exhausted"        # nothing left to try
    CRASH_LOOP = "crash_loop"      # the app can no longer be restarted
    INTERRUPTED = "interrupted"    # Ctrl-C
    ERROR = "error"

@dataclass(frozen=True)
class SessionStarted(DomainEvent):
    config: SessionConfig
    device: DeviceInfo
    app: AppMetadata

@dataclass(frozen=True)
class StateChanged(DomainEvent):
    previous: StateHash | None
    current: StateHash
    caused_by: int | None          # command sequence

@dataclass(frozen=True)
class CommandExecuted(DomainEvent):
    executed: ExecutedCommand

@dataclass(frozen=True)
class CrashDetected(DomainEvent):
    crash: CrashEvent

@dataclass(frozen=True)
class AppRestarted(DomainEvent):
    reason: RestartReason
    attempt: int                   # >= 1, consecutive restarts

@dataclass(frozen=True)
class SessionTimeout(DomainEvent):
    active_elapsed: timedelta      # the active budget is spent

@dataclass(frozen=True)
class SessionEnded(DomainEvent):
    reason: EndReason
    setup_time: timedelta          # ADR-0010: the summary shows all three
    active_time: timedelta
    total_time: timedelta          # >= setup_time + active_time
```

---

## 5. Ports

Ports are stateless ([ADR-0012](adr/0012-single-device-per-session.md)): the device is a parameter, and a running capture lives in a handle. They are abstract base classes; each one gets a reusable contract test suite run against the fake platform and the Android adapter ([ADR-0003](adr/0003-no-ios-placeholders.md), [ADR-0019](adr/0019-testing-strategy.md)).

### 5.1 Needed in M1

```python
class DeviceDriver(ABC):
    async def list_devices(self) -> Sequence[DeviceInfo]: ...
    async def list_apps(self, device: DeviceId) -> Sequence[PackageName]: ...
    async def install(self, device: DeviceId, artifact: AppArtifact) -> PackageName: ...
    async def fetch_artifact(
        self, device: DeviceId, app: PackageName, destination: Path
    ) -> AppArtifact: ...
    async def execute(
        self,
        device: DeviceId,
        app: PackageName,
        command: ActionCommand,
        secrets: Mapping[Placeholder, Secret],     # substituted here and nowhere else
    ) -> CommandResult: ...
    async def is_running(self, device: DeviceId, app: PackageName) -> bool: ...

class StaticAnalyzer(ABC):
    async def analyze(self, artifact: AppArtifact) -> AppMetadata: ...

class CrashWatch(ABC):                             # one running capture
    def events(self) -> AsyncIterator[CrashEvent]: ...
    async def close(self) -> None: ...             # ends the iterator; safe to call twice

class CrashSentinel(ABC):
    async def open(self, device: DeviceId, app: PackageName) -> CrashWatch: ...
    # returns only once capture is active, so no crash caused afterwards can be missed
```

Contract of `CrashWatch.events()`: each crash is yielded **once**, even when several data sources report it; it keeps working across app restarts; process deaths requested by a command are not yielded; `DeviceUnavailable` is raised if the capture is lost.

M1 declares these ports; the Android implementations arrive in M2 (driver) and M3 (analyzer, sentinel).

### 5.2 Arriving later

```python
class PlatformFactory(ABC):                        # M2, used by the Composition Root
    def device_driver(self) -> DeviceDriver: ...
    def static_analyzer(self) -> StaticAnalyzer: ...
    def crash_sentinel(self) -> CrashSentinel: ...
    def ui_adapter(self) -> UIAdapter: ...         # added in M4

class UIAdapter(ABC):                              # M4
    async def capture(self, device: DeviceId) -> ScreenState: ...
    async def wait_until_idle(self, device: DeviceId, timeout: timedelta) -> bool: ...

@dataclass(frozen=True)
class NavigationRequest:
    screen: ScreenState
    app: AppMetadata
    recent: tuple[ExecutedCommand, ...]
    graph: NavigationGraph
    playbooks: tuple[str, ...] = ()                # skill texts chosen by the SkillLoader
    placeholders: frozenset[Placeholder] = frozenset()    # names only, never values
    screenshot: bytes | None = None                # ADR-0016 fallback

@dataclass(frozen=True)
class NavigationDecision:
    commands: tuple[ActionCommand, ...]            # empty means "nothing useful to do here"
    rationale: str | None = None

class NavigatorPort(ABC):                          # M5
    async def decide(self, request: NavigationRequest) -> NavigationDecision: ...
```

Growing the port set during the slices:

| Capability | Milestone |
|---|---|
| `DeviceDriver.screenshot(device) -> bytes` | M5 (reused by M6) |
| `DeviceDriver` snapshot and restore of rotation, network and permissions | M4 |
| start of a virtual device when none is connected | M2 |
| foreground pinning, battery temperature | M7 |

Not covered here, as they belong to M6 or to the application layer: stack deobfuscation, source mapping and report writing.

---

## 6. Class diagram

Main types and relationships. `*--` is composition, `..>` is "uses".

```mermaid
classDiagram
    direction LR

    class SessionContext {
        +SessionId id
        +SessionConfig config
        +DeviceInfo device
    }
    class SessionConfig {
        +IntensityProfile intensity
        +NavigationMode navigation
        +Seed seed
    }
    class AppMetadata {
        +PackageName package
    }
    class EntryPoint {
        +ComponentName component
        +bool exported
    }
    class ScreenState {
        +StateHash state_hash
    }
    class UINode {
        +NodeRole role
        +Bounds bounds
    }
    class NavigationGraph
    class ActionCommand {
        <<abstract>>
    }
    class InputTextCommand {
        +TextTemplate text
    }
    class SendIntentCommand {
        +IntentSpec intent
    }
    class CommandRingBuffer {
        +int capacity
        +int dropped
    }
    class ExecutedCommand {
        +int sequence
    }
    class CrashEvent {
        +CrashKind kind
        +datetime occurred_at
    }
    class StackTrace
    class CrashOccurrence {
        +CrashFacts facts
    }
    class CrashGroup {
        +Severity severity
    }
    class CrashSignature {
        +str digest
    }

    SessionContext *-- SessionConfig
    SessionContext *-- CommandRingBuffer
    SessionContext *-- NavigationGraph
    SessionContext o-- AppMetadata
    SessionContext o-- ScreenState
    SessionContext *-- CrashGroup
    AppMetadata *-- EntryPoint
    ScreenState *-- UINode
    UINode *-- UINode
    NavigationGraph ..> ActionCommand
    CommandRingBuffer *-- ExecutedCommand
    ExecutedCommand *-- ActionCommand
    ActionCommand <|-- InputTextCommand
    ActionCommand <|-- SendIntentCommand
    ActionCommand <|-- TapCommand
    ActionCommand <|-- BackCommand
    CrashEvent o-- StackTrace
    CrashOccurrence *-- CrashEvent
    CrashOccurrence o-- ExecutedCommand
    CrashGroup *-- CrashOccurrence
    CrashGroup *-- CrashSignature

    class DeviceDriver {
        <<interface>>
        +execute(device, app, command, secrets)
    }
    class StaticAnalyzer {
        <<interface>>
        +analyze(artifact)
    }
    class CrashSentinel {
        <<interface>>
        +open(device, app)
    }
    class CrashWatch {
        <<interface>>
        +events()
        +close()
    }
    class UIAdapter {
        <<interface>>
        +capture(device)
    }
    class NavigatorPort {
        <<interface>>
        +decide(request)
    }
    class PlatformFactory {
        <<interface>>
    }

    PlatformFactory ..> DeviceDriver
    PlatformFactory ..> StaticAnalyzer
    PlatformFactory ..> CrashSentinel
    PlatformFactory ..> UIAdapter
    DeviceDriver ..> ActionCommand
    StaticAnalyzer ..> AppMetadata
    CrashSentinel ..> CrashWatch
    CrashWatch ..> CrashEvent
    UIAdapter ..> ScreenState
    NavigatorPort ..> ActionCommand
```

---

## 7. Mapping the crash catalog

### 7.1 "Expected" column to `CrashKind` and `Severity`

| Catalog "Expected" | `CrashKind` | Facts that decide | `Severity` (rule) | Entries |
|---|---|---|---|---|
| Java exception, reached by Intent or deep link | `JAVA` | external intent | MEDIUM (5) | INT-01…04, DL-01, DL-02, R8-01 |
| Java exception, reached by interaction or environment | `JAVA` | user flow | HIGH (6) | FORM-01, FORM-02, RACE-01, RACE-02, WIN-01, LIFE-01, LIFE-02, PERM-01, NET-01, SER-01, COMP-01, AUTH-01, WEB-01 (see I-10), OPQ-01 |
| Crash loop | `JAVA` | in crash loop | CRITICAL (4) | BOOT-01 |
| `SIGSEGV`, tombstone | `NATIVE` | none | CRITICAL (2) | NAT-01 |
| ANR | `ANR` | none | MEDIUM (3) | ANR-01, FORM-03 |
| Non-fatal logged exception | `NON_FATAL` | none | LOW (1) | LOW-01 |
| StrictMode violation | `STRICT_MODE` | none | LOW (1) | LOW-02 |

"Crash loop" is not a kind: it is a fact about how often the app crashes. The precision controls CTRL-01…04 must produce no `CrashEvent` at all.

### 7.2 Worked examples

**INT-01: missing String extra**

1. `SendIntentCommand(IntentSpec(component=<exported activity>))`, no extras.
2. The sentinel yields `CrashEvent(kind=JAVA)` whose stack is a `RuntimeException` wrapping a `NullPointerException`.
3. Signature: `(JAVA, java.lang.NullPointerException, <frames of the activity>)`, taken from the root cause.
4. Facts: external intent, not a startup (even if the Intent started the process). Rule 5: **MEDIUM**, as in the catalog.

**NAT-01: native null dereference**

1. `TapCommand` on the button.
2. `CrashEvent(kind=NATIVE, error_type="SIGSEGV")`; the stack, if available, holds library frames.
3. Signature: `(NATIVE, SIGSEGV, <library and symbol>)`.
4. Rule 2: **CRITICAL**, whatever the trigger.

**ANR-01: main thread blocked for 10 s**

1. `TapCommand` on the button, then further input. Android reports an input-dispatch ANR only while an event is waiting, so a single tap may produce nothing.
2. `CrashEvent(kind=ANR)`, `occurred_at` several seconds after the first tap.
3. Signature from the application frames of the main thread, or `MINIMAL` without a trace.
4. Rule 3: **MEDIUM**.

**LOW-02: disk read on the main thread**

1. `LaunchAppCommand`.
2. `CrashEvent(kind=STRICT_MODE)`; the process survives. This is observable only if the app itself enables StrictMode with a logging penalty, so the dummy app must do so.
3. Signature: violation type plus application frames. Every restart adds an occurrence to the same group.
4. Rule 1 comes before the startup rule: **LOW**, not CRITICAL.

---

## 8. Pending spike outcomes

None of these spikes has an outcome yet ([05-spikes.md](05-spikes.md)). Each row states what this draft assumes.

| Element | Spike | Assumption | If it fails |
|---|---|---|---|
| `CrashWatch` / `CrashSentinel` | S-01 | A log stream loses no crash over 50 provoked crashes and survives process restarts | New ADR ([ADR-0008](adr/0008-async-core-thread-bridged-adapters.md) condition). The port keeps its shape; the adapter merges periodic system reports, events arrive late, and "no busy-waiting" needs a documented exception |
| `CrashSentinel.open` returning once capture is active | S-01 | The adapter can tell when the stream is live | The application needs a readiness event or accepts a blind window after launch |
| `CrashEvent.occurred_at` | S-01 | Device timestamps can be converted to host time accurately enough to order crashes against commands | History is cut by command sequence at detection time; attribution of trigger and severity becomes less reliable |
| `CrashEvent.stack`, `process`, `pid` | S-03 | A non-root device exposes the Java stack, the native signal and an ANR report with process identity | Fields become optional for more kinds; the report documents the limit (R-01) |
| `NATIVE` detection | S-03 | Native crashes are visible without reading tombstone files | NAT-01 and the CRITICAL rule cover only some Android versions; `CrashEvent` gains a record of what could not be observed |
| Expected process deaths | S-03 | Exit information distinguishes a requested kill from a crash | The application filters events by correlating them with its own kill commands |
| One event per crash | S-03 | Reports from different sources can be merged by process and time | Merging moves to `CrashGroup`, keyed also by time, and occurrence counts become approximate |
| `CrashSignature` | S-01, S-03 | Application frames are available and stable for Java, native and ANR | Coarser signatures (`PARTIAL`, `MINIMAL`); native and ANR crashes may be over-merged |
| `UINode` fields and roles | S-07 | Views and Compose dumps expose class, id or description, text, bounds and traits | Fewer mandatory fields; `NodeSelector` falls back to coordinates, which weakens replay |
| `StateHash` | S-07 | Ids and roles identify a screen even in Compose | The recipe adds coarse bounds buckets or text of non-list nodes |
| `UiStack` | S-07 | Stacks are detected per app, with `ScreenState.stacks` refining per screen | The enum changes; the ADR-0016 "uninformative tree" threshold replaces stack-based decisions |
| `NavigationDecision` | S-09 | A small local model can emit typed commands as structured output and pass a login screen | The request carries numbered candidate actions built by the application and the model only picks one; `NavigationDecision` becomes an index |

---

## 9. Inconsistencies and open questions

### 9.1 Inconsistencies

| # | Source | Inconsistency | How this draft treats it |
|---|---|---|---|
| I-1 | [ADR-0003](adr/0003-no-ios-placeholders.md) vs specification §4 | ADR-0003 forbids Intents in port signatures, yet §4 requires `SendIntentCommand` and validated intent value objects. `PackageName` rules, `ANR` and `STRICT_MODE` are Android vocabulary too | `IntentSpec` uses only primitive data and reaches ports only inside an `ActionCommand`. Revisit in the Phase 2 ADR |
| I-2 | Specification §4.C | The navigator "accepts normalized JSON trees"; the diagram in §4 omits `NavigatorPort` from the ports | The port takes `ScreenState`; JSON and Pydantic stay in the adapter ([ADR-0005](adr/0005-pure-domain-pydantic-in-adapters.md)) |
| I-3 | Specification §4.B | "`CrashSentinel` publishes crash events on a bus" | The port yields a stream; the application publishes `CrashDetected` |
| I-4 | [ADR-0015](adr/0015-crash-severity-levels.md) vs catalog | The HIGH user flow is "tap, text, rotation, network", but WIN-01 (back), LIFE-02 (process kill) and PERM-01 (revocation) are also HIGH | Every non-Intent command counts as user flow (Q-2) |
| I-5 | [ADR-0015](adr/0015-crash-severity-levels.md) | "Crash during app startup" is undefined: LOW-01 and LOW-02 happen at start yet are LOW; LIFE-02 restarts the process yet is HIGH; Intent fuzzing may start the process | Definition and rule order in §3.5 (Q-1) |
| I-6 | [ADR-0014](adr/0014-test-credential-handling.md) vs [ADR-0013](adr/0013-redaction-for-cloud-llms.md) | A typed username can appear in the next UI tree, screenshot or log. Redaction is off for local models and would not match a plain username | `mask_secrets` on captured text; screenshots remain unsolved (Q-4) |
| I-7 | Specification §3.A vs [ADR-0004](adr/0004-intensity-and-navigation-axes.md) and the M3 exit criterion | ADR-0004 lets intensity choose the vectors, but the specification lists Intent fuzzing under `--maxima` and `--blind`, not `light`. If `light` excludes it, a `light --blind` run in M3 has nothing to do | Proposed vector sets in §2.1 (Q-5) |
| I-8 | [ADR-0011](adr/0011-replay-and-rerun.md) | A bounded buffer is presented as the reproduction steps, but it can drop the login and navigation that led to the crash | `dropped` and `history_truncated` make this visible (Q-7) |
| I-9 | Catalog INT-03 | As far as the options of `adb shell am` go, there is no way to attach a Parcelable extra, so a malformed one cannot be sent from the host. To be verified | No `PARCELABLE` extra type (Q-6) |
| I-10 | Catalog WEB-01 | The WebView bridge is expected to catch exceptions thrown by a `@JavascriptInterface` method and hand them to JavaScript, in which case WEB-01 is not fatal. To be verified | Listed as HIGH, as in the catalog (Q-6) |
| I-11 | Specification §5 | The static mapper builds an initial `NavigationGraph`, but observed screens are identified by a hash that does not exist before launch | Two node types (`DeclaredDestination`, `StateHash`) |
| I-12 | Specification §4.B | The forensic chain starts with deduplication and ends with severity; discarding duplicates would lose the occurrence that raises severity | Deduplication groups occurrences |
| I-13 | Specification §7 | `state_hasher` is placed in the Android `ui_adapter`, although it works on the platform-neutral `UINode` | Proposed as a domain function (Q-9) |

### 9.2 Open questions for the maintainer

- **Q-1** Is the definition of "startup" in §3.5 accepted? Is an ANR during startup MEDIUM (as drafted) or CRITICAL?
- **Q-2** Should ADR-0015 be amended so that back, background, process kill and permission revocation count as user flow?
- **Q-3** `--ci` fails on "any crash or ANR". Confirm that `NON_FATAL` and `STRICT_MODE` do not change the exit code.
- **Q-4** Should known secrets be masked in all captured text, for local models too (a new ADR)? Should screenshots be skipped on screens where a secret was typed?
- **Q-5** Which vectors does `light` enable? Proposed: input fuzzing, rotation and non-destructive Intent fuzzing.
- **Q-6** For INT-03 and WEB-01: change the catalog entries, or keep them and add what is needed to trigger a fatal crash (a helper app for Parcelables, a rethrow on the main thread for the bridge)?
- **Q-7** What is the default ring buffer size, and what does a report promise when the history is truncated? Proposed: 100 commands, marked as partial.
- **Q-8** Is a mutable `SessionContext` acceptable as the single exception to immutability?
- **Q-9** Should the structural state hash live in the domain, with only pruning in the platform adapter?
- **Q-10** Is "two consecutive launch-only crashes" the right threshold for a crash loop?
- **Q-11** Should the hash-guided random exploration of M4 implement `NavigatorPort`? One port with two implementations would move its definition from M5 to M4.
- **Q-12** Should the signature include line numbers? Without them, two bugs with the same error type in one method are merged.
