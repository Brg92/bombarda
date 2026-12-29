# Domain Model

> Status: **reconciled with the Milestone 0 spike outcomes** (backlog tasks M0-4 and M0-7). Design only: the code blocks are pseudocode with Python syntax, not product code.
> The spikes S-01, S-03, S-07 and S-09 have an outcome; [§8](#8-spike-outcomes) states what each one changed. Names, fields and signatures can still change when vertical slices arrive ([ADR-0001](adr/0001-clean-architecture-vertical-slices.md)).
> The decisions taken on the open questions of the first draft are listed in [§9.2](#92-decisions-on-the-open-questions).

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
| M1 | value objects, `mask_secrets`, `AppMetadata`, `UINode`, `CrashEvent`, `ActionCommand`, events (including `SessionPhase` and `PhaseChanged`; all but `CommandExecuted` and `StateChanged`), `SessionContext` (without `history`, `crashes`, `graph` and `screen`), `DeviceDriver`, `CrashSentinel`, `StaticAnalyzer` |
| M2 | `PlatformFactory`, `EmulatorLauncher`, `RunningEmulator` |
| M3 | `CrashSignature`, `CrashGroup`, `CommandRingBuffer`, `ExecutedCommand` (without `state_before`) and its record, `CommandExecuted`, `SessionContext.history` and `SessionContext.crashes` |
| M4 | `UIAdapter`, `ScreenState`, `StateHash`, `NavigationGraph`, `NavigatorPort` with random exploration, `StateChanged`, `ExecutedCommand.state_before`, `SessionContext.graph` and `SessionContext.screen` |
| M5 | LLM implementation of `NavigatorPort`, secret placeholders in text input |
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
    value: str                     # opaque to the domain; non-empty, printable, no whitespace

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
    # center() -> Coordinates raises InvariantViolation if the area is zero or the center has a negative coordinate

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
    INTENT_FUZZING_SAFE = "intent_fuzzing_safe"    # non-destructive
    INTENT_FUZZING_FULL = "intent_fuzzing_full"
    NETWORK = "network"
    PERMISSIONS = "permissions"
    PROCESS_KILL = "process_kill"
    CONCURRENCY = "concurrency"

@dataclass(frozen=True)
class SessionConfig:
    intensity: IntensityProfile
    navigation: NavigationMode
    active_duration: timedelta     # > 0; setup and teardown excluded (ADR-0010)
    seed: Seed
    history_size: int = 100        # >= 1; capacity of the command ring buffer (ADR-0011)
    model: str | None = None       # required (non-empty) when navigation is LLM (ADR-0018)
```

Vector sets ([ADR-0022](adr/0022-chaos-vectors-per-intensity.md)):

- `LIGHT`: `INPUT_FUZZING`, `ROTATION`, `INTENT_FUZZING_SAFE`;
- `MAXIMA`: those of `LIGHT` plus `NETWORK`, `PERMISSIONS`, `PROCESS_KILL`, `CONCURRENCY`, `INTENT_FUZZING_FULL`.

Where the non-destructive set ends is defined with `intent_fuzzer` (M3-6), in [ADR-0051](adr/0051-intent-fuzzer-rules.md).

### 2.2 Secrets and text input

[ADR-0014](adr/0014-test-credential-handling.md): real values never reach logs, the ring buffer, reports or the LLM.

```python
@final
class Secret:                      # NOT a dataclass: asdict() and fields() would expose the value
    __slots__ = ("_value",)
    def __init__(self, value: str) -> None: ...     # non-empty
    def reveal(self) -> str: ...                    # only for typing (DeviceDriver) and mask_secrets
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

The same rule holds on the model side (S-09): the navigator's text output names a secret in a field of its own (`secret`, one of `NavigationRequest.placeholders`) or gives a literal `value`, and the adapter builds the `TextTemplate` from it. The model never writes the `{{...}}` string, so a malformed one (`{{password}}}`, seen in 4 of 15 text commands of `qwen2.5:7b`) cannot reach the device ([§5.2](#52-arriving-later)).

Typed values can reappear in the UI tree, screenshots and logs ([ADR-0021](adr/0021-masking-known-secrets.md)):

```python
def mask_secrets(text: str, secrets: Mapping[Placeholder, Secret]) -> str: ...
    # replaces every exact occurrence of a configured value with its placeholder, longest value first
```

- Every captured text is masked with this function, for every model, before it leaves the adapter that captured it. This is why `UIAdapter.capture` and `CrashSentinel.open` take `secrets`.
- A screen that shows a secret value or contains a password field is marked `sensitive` ([§3.2](#32-screen-uinode-and-screenstate)). No screenshot of it is sent to a model or stored in a report.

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
    # the stack does not decide whether a screen is opaque: the pruned tree does (ADR-0025)
    # from the tree alone only COMPOSE (ComposeView) and WEBVIEW can be recognized (S-07);
    # FLUTTER comes from static analysis, and the tree cannot tell a canvas from Flutter
    # without semantics

class CrashKind(Enum):
    JAVA = "java"                  # fatal Java or Kotlin exception
    NATIVE = "native"              # fatal signal
    ANR = "anr"
    NON_FATAL = "non_fatal"        # logged exception, process survives
    STRICT_MODE = "strict_mode"
    # is_failure: True for JAVA, NATIVE, ANR; only these change the --ci exit code (ADR-0020)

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
4. Drop file names, line numbers, addresses and lambda or synthetic-class counters. Without line numbers, two bugs with the same error type in one method are merged.
5. Native: signal plus (library, symbol). When a symbol is missing, keep the library offset, the only discriminator left.
6. ANR: main-thread frames of the application. Without a trace, the error type alone (`MINIMAL`).
7. StrictMode: violation type plus application frames.

A crash with no stack, known only from a system record ([§3.5](#35-commandringbuffer-crashevent-and-crashgroup)), is signed with the event's `error_type` and no frames (`MINIMAL`).

Two occurrences are the same crash when their digests are equal. One exception keeps a single bug from appearing twice: a group made only of stackless occurrences is merged into a traced group of the same kind and error type when, and only when, their occurrences match in time. The time window and the exact rules are set by [ADR-0048](adr/0048-crash-signature-rules.md) (M3-5), which refines rules 1 and 5 and this merge (I-19).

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
    kind: DeviceKind               # how Android decides it: ADR-0033
    link: DeviceLink               # how Android decides it: ADR-0033
    model: str
    os_api_level: int              # >= 1
    rooted: bool                   # what it means on Android: ADR-0033
    abis: tuple[str, ...]          # for split selection (ADR-0009)

@dataclass(frozen=True)
class InstalledApp:                # what the device reports, not a static analysis (ADR-0037)
    package: PackageName
    version_name: str | None
    version_code: int | None       # >= 0 when known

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
    role: NodeRole                 # from traits and children, not from class_name alone (see below)
    bounds: Bounds
    traits: frozenset[NodeTrait]
    class_name: str | None = None
    resource_id: str | None = None
    text: str | None = None        # must be None for PASSWORD nodes; the adapter drops it, the entity rejects it
    description: str | None = None
    hint: str | None = None        # placeholder text of an input (S-07)
    children: tuple[UINode, ...] = ()
    # label -> str | None : text, description or hint, whichever the stack fills
```

Why the model changed after S-07:

- **`hint`.** The label of a control is `text` (Views), `description` (Flutter) or `hint`, depending on the stack. An empty Views `EditText` repeats its hint in `text`.
- **Role.** The class name alone does not give the role in Compose: the clickable node is often a plain `View`, the label and even the `Button` class sit on non-clickable children, and a `Switch` is a `View` recognizable only as checkable. The adapter derives `NodeRole` from the traits and from the children's classes.
- **Passwords.** The dump cannot be relied on to mask: some password nodes expose their value in clear, and a revealed field can lose the `PASSWORD` attribute (Views, Flutter). The adapter drops the `text` of every password node and masks configured values in all other text; raw hierarchy XML is captured text and gets the same treatment before it is logged or stored ([ADR-0025](adr/0025-ui-tree-rules.md), [ADR-0021](adr/0021-masking-known-secrets.md)).

```python
@dataclass(frozen=True)
class NodeSelector:                # how a command remembers its target, for replay and reports
    resource_id: str | None = None
    description: str | None = None
    text: str | None = None
    index: int = 0                 # >= 0; at least one of the three fields above is set
```

A selector is **optional** everywhere it appears (`target: NodeSelector | None`). Some controls have neither label nor id (3 of 19 in Compose without test tags, 4 of 17 in Flutter; S-07), so the adapter builds a selector only when the node has at least one of the three fields. Otherwise the command carries coordinates alone: a tap has its `point`, and text is typed after a tap that focused the field. Such commands replay by position only, which is weaker ([ADR-0011](adr/0011-replay-and-rerun.md)). Whether the selector should also match on `hint` is left open (§9.3).

```python
@dataclass(frozen=True)
class StateHash:
    value: str                     # 64 hexadecimal characters

@dataclass(frozen=True)
class ScreenState:
    root: UINode                   # already masked and pruned by the adapter
    screen_label: str | None       # activity or window name, informational
    stacks: frozenset[UiStack]
    captured_at: datetime
    sensitive: bool                # a secret value or a PASSWORD node was found in the full tree
                                   # the match on configured values matters as much as the attribute:
                                   # a revealed field loses it, and a secret can land in the wrong field (S-09)
    # is_opaque -> bool            : the pruned tree is uninformative (ADR-0025, below)
    # state_hash -> StateHash | None : None when is_opaque
```

**Opaque screens** ([ADR-0025](adr/0025-ui-tree-rules.md); pure function over the pruned tree, replacing the stack-based trigger of [ADR-0016](adr/0016-llm-input-text-first.md)). A screen is opaque when either:

1. its tree has no actionable node (clickable, long-clickable, checkable or text input; scroll containers do not count) **and** no label (`UINode.label`; the WebView document title does not count); or
2. one visible leaf with no label, other than a text input, covers 50% or more of the app window (`root.bounds`).

The thresholds were fitted on the S-07 screens: revisit them with other apps and devices.

**State hash** (pure domain function over `ScreenState`; only pruning stays in the platform adapter):

- includes role, resource id, `CLICKABLE`, `LONG_CLICKABLE`, `SCROLLABLE`, `PASSWORD` and the tree shape;
- excludes text, descriptions, hints, bounds, `CHECKED`, `ENABLED` and focus;
- collapses consecutive siblings with identical subtree hashes, so a list of 3 rows equals a list of 30;
- includes `screen_label` when present;
- is **not defined for an opaque screen** (`None`). All empty trees would otherwise share one hash, and in a single-activity app `screen_label` does not tell them apart. An opaque screen is therefore not a visited state: it is not a `NavigationGraph` node, it publishes no `StateChanged`, and the commands run on it keep `state_before = None`;
- is never computed from the first dump of a `WebView` after a launch, which holds only the empty `WebView` node (S-07). A `WebView` node without children is dumped again before the tree is judged, so the empty dump is neither hashed nor sent to a model ([§5.2](#52-arriving-later));
- is computed from one dump source for the whole session: the same Views screen hashes differently with `uiautomator dump` and with uiautomator2, so a session never mixes them and golden tests are kept per source.

S-07 also showed that the recipe as written does not fully hold: a list of 3 rows hashed differently from one of 30 (a short list is not scrollable; for Views, row clickability also changed), and revealing a password changed the hash in Views and Flutter because the attribute disappears. Ignoring scroll containers made Compose equal, Views also needed row clickability ignored. The adjustment is not decided here: it is settled against golden samples of each dump source with the hasher (M4-3, §9.3). Two screens of the same shape and different texts collide when they have no ids (by construction; not measured).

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
    # opaque screens (ADR-0025) are not nodes: they have no StateHash and are not counted as visited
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
class LaunchAppCommand(ActionCommand): ...      # always issued right after a StopAppCommand (state machine §2.2)
@dataclass(frozen=True)
class StopAppCommand(ActionCommand): ...        # force stop: after repeated crashes the system keeps the dead
                                                # process behind its error dialog and swallows a plain start (S-01)
@dataclass(frozen=True)
class BackgroundAppCommand(ActionCommand): ...
@dataclass(frozen=True)
class ForegroundAppCommand(ActionCommand): ...
@dataclass(frozen=True)
class KillProcessCommand(ActionCommand): ...    # as the system would, keeping the task
@dataclass(frozen=True)
class ClearAppDataCommand(ActionCommand): ...   # --wipe
```

Serialization: a pure pair `to_record(command) -> Mapping[str, object]` and `from_record(record) -> ActionCommand` using only primitive values, the `kind` tag and a schema version. Encoding to JSON and writing files belong to the reporting adapter. `from_record(to_record(c)) == c` is a property-based test ([ADR-0019](adr/0019-testing-strategy.md)). An executed command ([§3.5](#35-commandringbuffer-crashevent-and-crashgroup)) has a record of its own built on this one.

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
    result: CommandResult          # a FAILED command stays in the history
    state_before: StateHash | None = None       # added in M4, with StateHash (ADR-0049)

@dataclass(frozen=True)
class CommandRingBuffer:
    capacity: int                  # >= 1; SessionConfig.history_size, 100 by default
    entries: tuple[ExecutedCommand, ...] = ()   # len <= capacity, strictly increasing sequence, gaps allowed
    dropped: int = 0               # >= 0, and 0 when entries is empty
    # empty(capacity) -> CommandRingBuffer        : classmethod, the history of a new session
    # truncated -> bool                           : dropped > 0, the history may be partial
    # append(entry) -> CommandRingBuffer          : drops the oldest when full; rejects a sequence
    #                                               that does not increase
    # until(instant) -> tuple[ExecutedCommand, ...]  : entries started at or before instant (UTC)
```

Crashes are detected asynchronously, sometimes seconds late (ANR, system reports), so more commands may have run in between. The history attached to a crash is `until(crash.occurred_at)`, not the whole buffer. Chaos vectors send commands through a single executor, one at a time, so the history has one order.

That order is the **sequence**, not the time ([ADR-0049](adr/0049-command-history-rules.md)): the host clock can step back during a session, so times are not ordered between entries and `until` scans every entry. A `CrashOccurrence` takes `history_truncated` from `truncated` when it takes its history. The record of an executed command (`executed_to_record` / `executed_from_record`, next to the record of a command) is the step of a replay: the record of the command, the sequence, both times in one exact UTC form with microseconds, and the result. Its `entry_version` moves independently of the `schema_version` of the command it holds.

```python
class CrashSource(Enum):
    LOG_STREAM = "log_stream"      # the report of the crash itself was read in the log stream: evidence
    SYSTEM_EVENT = "system_event"  # known only from what the system registered (S-01, S-03): the count

@dataclass(frozen=True)
class CrashEvent:                  # what the sentinel observed, with no interpretation
    id: str                        # non-empty, unique within a session
    kind: CrashKind
    package: PackageName
    process: str                   # may differ from the package (secondary processes)
    pid: int | None                # > 0; None when the source gives only the PID of the system server
                                   # (the system record of a native crash)
    occurred_at: datetime
    error_type: str                # exception class, signal, ANR reason category or violation name;
                                   # never carries dynamic values
    source: CrashSource
    stack: StackTrace | None       # required for JAVA from the log stream, optional when source is
                                   # SYSTEM_EVENT and for ANR (the log line carries no stack)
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
    history_truncated: bool        # stated in the report
    blamed: int | None             # sequence of the command of `history` it is attributed to

@dataclass(frozen=True)
class CrashGroup:                  # one finding in the report
    signature: CrashSignature
    occurrences: tuple[CrashOccurrence, ...]    # non-empty
    # severity -> Severity : max(classify(o.event.kind, o.facts) for o in occurrences)
    # add(occurrence) -> CrashGroup
```

Deduplication **groups** occurrences instead of discarding them, because a later occurrence can raise the severity. In M3-5 `CrashOccurrence` holds only `event` and the `signature` computed for it, and `CrashGroup` has no `severity`; `facts`, `history`, `history_truncated` and `severity` arrive with M3-8a ([ADR-0048](adr/0048-crash-signature-rules.md), [ADR-0056](adr/0056-session-orchestrator-rules.md)).

**Two crash signals** (S-01, S-03). The log stream carries the evidence: the full Java stack, the native crash dump, the ANR report. It is not a reliable count: an app that floods the log loses its own crash report before the log daemon (14 of 20 Java crashes seen on Android 16, 4 of 20 on Android 10), while the system still registers every crash in its own `events` records (`am_crash`, `am_anr`), which carry no stack. The `events` records are therefore the count and the log stream is the evidence. A crash known only from the system record is reported with source `SYSTEM_EVENT` and may have no stack.

**Enrichment.** Material read after the event, such as dropbox entries (stack of an ANR, truncated tombstone text), tombstone files when the device allows it, `exit-info` (Android 11 and later) and `adb bugreport`, is enrichment: it can add to `stack` and `raw_report` of an existing event, and it can reconcile a gap, but it never creates or counts a crash by itself. None of these sources can be assumed present: dropbox is rate-limited on Android 16 (6 entries per tag in a burst), and tombstone files are readable by the shell on the Android 16 emulator but not on Android 10. How enrichment reaches the report is fixed with the sentinel (M3-4) and the forensics chain (M6).

**Severity rules** ([ADR-0020](adr/0020-crash-classification-rules.md); pure function `classify(kind, facts) -> Severity`, first match wins):

| # | Condition | Severity |
|---|---|---|
| 1 | kind is `NON_FATAL` or `STRICT_MODE` | LOW |
| 2 | kind is `NATIVE` | CRITICAL |
| 3 | kind is `ANR` | MEDIUM |
| 4 | `in_crash_loop` or `during_startup` | CRITICAL |
| 5 | `trigger` is `EXTERNAL_INTENT` | MEDIUM |
| 6 | otherwise (`USER_FLOW` or `UNKNOWN`) | HIGH |

How the facts are established:

- A crash is attributed to one command of its history, the **blamed** one ([ADR-0062](adr/0062-crash-attribution-and-reissue.md)): the most recent Intent whose component the stack names, else the last command that could cause it. `history` keeps every command up to the crash.
- `trigger` is `EXTERNAL_INTENT` when the blamed command is `SendIntentCommand`. "Reachable **only** through a malformed Intent" cannot be proven from one occurrence: taking the maximum over the group implements it.
- `trigger` is `USER_FLOW` when it is any other command, including tap, text input, rotation, network change, back, background, process kill and permission revocation, and `UNKNOWN` when no command could be blamed.
- `during_startup`: the blamed command is `LaunchAppCommand` and the app crashed before showing a stable screen. A process started by an Intent, or restored after a kill, is **not** a startup.
- `in_crash_loop`: the app crashed on two consecutive launches with no other input.

An ANR during startup is MEDIUM, because rule 3 comes before rule 4. This is revisited after the first end-to-end runs.

### 3.6 `SessionContext`

All session state lives here and is injected ([ADR-0012](adr/0012-single-device-per-session.md)); there are no global singletons. It is the one **mutable** aggregate: it holds immutable values and is changed only from the event loop (Q-8).

It grows with the slices ([ADR-0029](adr/0029-session-context-grows-with-the-slices.md)): a field is added with the type it holds, and no placeholder type stands in for it. From M1:

```python
@dataclass
class SessionContext:
    id: SessionId
    config: SessionConfig
    device: DeviceInfo
    secrets: Mapping[Placeholder, Secret]
    app: AppMetadata | None = None             # known after BOOTSTRAP
    active_elapsed: timedelta = timedelta()    # >= 0; never exceeds the budget by more than one command
```

Added later:

| Field | Declaration | Milestone |
|---|---|---|
| `history` | `history: CommandRingBuffer`, no default, so it goes before `app`; its capacity is `config.history_size`, replaced on each append | M3 |
| `occurrences`, `crashes`, `gaps` | `occurrences: tuple[CrashOccurrence, ...] = ()`, append-only; `crashes: tuple[CrashGroup, ...] = ()`, in the order of `group_crashes` and filled once in `TEARDOWN`, not keyed by digest because the digest does not include the package; `gaps: tuple[CrashStreamGap, ...] = ()` ([ADR-0056](adr/0056-session-orchestrator-rules.md)) | M3 |
| `graph` | `graph: NavigationGraph = field(default_factory=NavigationGraph)` | M4 |
| `screen` | `screen: ScreenState \| None = None` | M4 |

The state machine phase is deliberately absent: the orchestrator owns it ([07-state-machine.md](07-state-machine.md#1-scope-and-vocabulary), SM-9) and announces every change with `PhaseChanged` ([§4](#4-domain-events)).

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
    PLANNED = "planned"            # requested by a chaos vector, or the final cold start before a session ends

class SessionPhase(Enum):          # the states of the session state machine (07-state-machine.md)
    BOOTSTRAP = "bootstrap"
    INFILTRATING = "infiltrating"
    EXPLORING = "exploring"
    STRESSING = "stressing"
    RECOVERING = "recovering"
    TEARDOWN = "teardown"

class EndReason(Enum):
    TIMEOUT = "timeout"
    EXHAUSTED = "exhausted"        # nothing left to try
    CRASH_LOOP = "crash_loop"      # the app can no longer be restarted
    INTERRUPTED = "interrupted"    # Ctrl-C, SIGTERM or SIGHUP; the application keeps the signal number for the exit code
    ERROR = "error"

@dataclass(frozen=True)
class SessionStarted(DomainEvent):
    config: SessionConfig
    device: DeviceInfo
    app: AppMetadata

@dataclass(frozen=True)
class PhaseChanged(DomainEvent):   # a state of the session state machine, not a screen
    previous: SessionPhase | None  # None for the first phase
    current: SessionPhase

@dataclass(frozen=True)
class StateChanged(DomainEvent):   # a screen change; never published for an opaque screen (ADR-0025)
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
class CrashStreamGap(DomainEvent): # the crash capture was interrupted and has resumed
    start: datetime                # last data read before the interruption
    end: datetime                  # >= start; first data read after it
    reconciled: int                # >= 0; fatal crashes of the interval recovered after the restart

@dataclass(frozen=True)
class AppRestarted(DomainEvent):
    reason: RestartReason
    attempt: int                   # >= 1, consecutive restarts

@dataclass(frozen=True)
class SessionTimeout(DomainEvent):
    active_elapsed: timedelta      # >= 0; the active budget is spent

@dataclass(frozen=True)
class SessionEnded(DomainEvent):
    reason: EndReason
    setup_time: timedelta          # >= 0; ADR-0010: the summary shows all three
    active_time: timedelta         # >= 0
    total_time: timedelta          # >= 0 and >= setup_time + active_time
```

---

## 5. Ports

Ports are stateless ([ADR-0012](adr/0012-single-device-per-session.md)): the device is a parameter, and a running capture lives in a handle. They are abstract base classes; each one gets a reusable contract test suite run against the fake platform and the Android adapter ([ADR-0003](adr/0003-no-ios-placeholders.md), [ADR-0019](adr/0019-testing-strategy.md)).

### 5.1 Needed in M1

```python
class DeviceDriver(ABC):
    async def list_devices(self) -> Sequence[DeviceInfo]: ...
    async def list_apps(self, device: DeviceId) -> Sequence[InstalledApp]: ...   # ADR-0037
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
    ) -> CommandResult: ...                        # detail is masked
    async def is_running(self, device: DeviceId, app: PackageName) -> bool: ...
    async def device_time(self, device: DeviceId) -> datetime: ...   # the device clock, aware UTC (ADR-0056)

class StaticAnalyzer(ABC):
    async def analyze(self, artifact: AppArtifact) -> AppMetadata: ...

class CrashWatch(ABC):                             # one running capture
    def events(self) -> AsyncIterator[CrashEvent | CaptureGap]: ...
    async def close(self) -> None: ...             # ends the iterator; safe to call twice

class CrashSentinel(ABC):
    async def open(
        self, device: DeviceId, app: PackageName, secrets: Mapping[Placeholder, Secret]
    ) -> CrashWatch: ...
    # returns once both streams run from the device clock's instant (`-T`), so no crash caused
    # afterwards can be missed (ADR-0050)
```

Contract of `CrashWatch.events()`: each crash is yielded **once**, even when several data sources report it; it keeps working across app restarts; process deaths requested by a command are not yielded; no yielded event contains a configured secret value; `DeviceUnavailable` is raised if the capture is lost and cannot be resumed.

The end of the underlying log stream is not a loss (S-01): the watch resumes from the last data read, de-duplicates, and reconciles the interval with the system records. It hands each such gap over as a `CaptureGap(start, end, reconciled)` in the same iteration, after the crashes it recovered, and the application publishes `CrashStreamGap` from it ([ADR-0050](adr/0050-crash-sentinel-rules.md), M3-8a). `reconciled` counts the crashes of the interval recovered after the restart, from the replayed logs, from system records or from `exit-info`. A crash known only from a system record is yielded with source `SYSTEM_EVENT`, also outside a gap.

What S-01 and S-03 fix for the Android sentinel (M3-4), without changing the port:

- **Two signals, always.** It reads the log stream (evidence) and the `events` records `am_crash` and `am_anr` (count) together, and merges them into one event per crash, by kind, process name and time (1 s of device time; the PID too where both sides have a real one, and the error type for a Java crash): the PID of a native `am_crash` belongs to the system server. The rules of the merge, the grace, the attribution and the gaps are those of [ADR-0050](adr/0050-crash-sentinel-rules.md). The `events` records carry no stack, and Android 16 appends one more field than Android 10. `WindowManager` can log a second `ANR in` line for one hang, which must not be counted twice.
- **No PID filter.** `--pid` keeps only the process instance it started with and `--uid` drops the ANR report, so the stream is read unfiltered and each event is attributed to the package inside the parser.
- **Restart with a timestamp.** When `logcat` exits (status 255, nothing on stderr after a connection drop), the stream is restarted with `-T <timestamp of the last line read>`, which recovered a crash provoked while no reader was attached.
- **Force stop before every relaunch.** See `StopAppCommand` ([§3.4](#34-actioncommand-hierarchy)).
- **Evidence is probed, not assumed.** Dropbox, `exit-info` and tombstone files are read after the event, soon after it, from sources found at run time ([§3.5](#35-commandringbuffer-crashevent-and-crashgroup)).

M1 declares these ports; the Android implementations arrive in M2 (driver) and M3 (analyzer, sentinel).

M2 adds the start of a virtual device, used when none is connected ([ADR-0035](adr/0035-emulator-autostart.md)):

```python
class RunningEmulator(ABC):                           # one virtual device Bombarda started
    @property
    def device(self) -> DeviceId: ...
    async def stop(self) -> None: ...              # safe to call twice; touches no other device

class EmulatorLauncher(ABC):
    async def start(self) -> RunningEmulator: ...  # returns once booted; leaves nothing on failure
```

#### Added in M2: `PlatformFactory`

```python
class PlatformFactory(ABC):                        # used by the Composition Root
    def device_driver(self) -> DeviceDriver: ...   # the same driver at every call
```

The factory makes the adapters of one platform and grows with the slices: it exposes only the adapters that exist, and each of the others adds its method with the change that introduces it ([ADR-0036](adr/0036-composition-root-and-platform-factory.md)): `static_analyzer()` and `crash_sentinel()` in M3, `ui_adapter()` in M4. Building a factory or an adapter contacts no device and starts no process.

### 5.2 Arriving later

```python
class UIAdapter(ABC):                              # M4
    async def capture(
        self, device: DeviceId, secrets: Mapping[Placeholder, Secret]
    ) -> ScreenState: ...
    async def wait_until_idle(self, device: DeviceId, timeout: timedelta) -> bool: ...
    # contract of capture (ADR-0025, S-07):
    #   - the text of every password node is dropped and configured values are masked in all other text,
    #     also in any raw hierarchy XML the adapter keeps;
    #   - a WebView node without children is dumped again before the tree is returned;
    #   - one dump source for the whole session: the adapter never switches between tools.
    # the dump source is chosen in M4 (S-07 measured uiautomator2 as faster and able to dump busy screens);
    # it leaves things on the device (an agent file, and an input method after some text commands),
    # which must be removed at the end of the session (state machine §5.7)

@dataclass(frozen=True)
class NavigationRequest:
    screen: ScreenState
    app: AppMetadata
    recent: tuple[ExecutedCommand, ...]            # always sent: with the password text discarded, the
                                                   # screen looks the same before and after typing it (S-09)
    graph: NavigationGraph
    seed: Seed                                     # derived per step: random exploration repeats
    playbooks: tuple[str, ...] = ()                # skill texts chosen by the SkillLoader
    placeholders: frozenset[Placeholder] = frozenset()    # names only, never values
    screenshot: bytes | None = None                # ADR-0016 fallback for an opaque screen (ADR-0025);
                                                   # None if screen.sensitive

@dataclass(frozen=True)
class NavigationDecision:
    commands: tuple[ActionCommand, ...]            # empty means "nothing useful to do here"
    rationale: str | None = None

class NavigatorPort(ABC):                          # M4: random exploration; M5: LLM adapter
    async def decide(self, request: NavigationRequest) -> NavigationDecision: ...
```

**What S-09 fixes for the LLM adapter (M5).** The port signature holds; the model-facing format is:

- **Structured output.** A text command names a secret in a field of its own, `secret` (taken from `NavigationRequest.placeholders`), or gives a literal `value`; the adapter builds the `TextTemplate` from it ([§2.2](#22-secrets-and-text-input)). With the placeholder written inside a string, `qwen2.5:7b` produced `{{password}}}` in 4 of 15 text commands, which is valid JSON and matches the schema; with the `secret` field it never did (0 of 10).
- **Schema-constrained decoding** where the provider offers it, and every reply validated anyway. An invalid reply never becomes an empty `commands`, which means "nothing useful to do here": the adapter retries or raises `NavigationFailed`. Constrained decoding removed the invalid replies of the structured format (4 of 19 without it, 0 of 15 with it) and made every run take the minimum of 3 steps.
- **Targets by coordinates.** The model gives a point and the adapter derives the `NodeSelector` from the node at that point, when there is one ([§3.2](#32-screen-uinode-and-screenstate)). Vision models: convert coordinates according to the model's convention (a 0 to 1000 scale hit more often than pixels).
- **One command or a list.** `commands` stays a tuple. Without constraint, 4 runs answered the first step with a whole plan instead of one command; the adapter either constrains the reply to one command or accepts a list.
- **Per-model settings.** Time limit, reply limit and context size are configurable per model, and `think: false` cannot be assumed to work (a vision model returned empty replies at a 200-token limit and with a 4,096-token context).
- **Wrong field.** A secret can land in the wrong field and be shown in clear (variant B). `ScreenState.sensitive` therefore keeps relying on the configured values as well as on password nodes.

Growing the port set during the slices:

| Capability | Milestone |
|---|---|
| `DeviceDriver.screenshot(device) -> bytes`, never requested for a sensitive screen | M5 (reused by M6) |
| `DeviceDriver` snapshot and restore of rotation, network and permissions | M4 |
| `DeviceDriver` proxy setting, save and restore for `--polite` ([ADR-0023](adr/0023-polite-best-effort.md)) | M7 |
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
        +CrashSource source
        +datetime occurred_at
    }
    class StackTrace
    class CrashOccurrence {
        +CrashFacts facts
        +int blamed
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
        +open(device, app, secrets)
    }
    class CrashWatch {
        <<interface>>
        +events()
        +close()
    }
    class EmulatorLauncher {
        <<interface>>
        +start()
    }
    class RunningEmulator {
        <<interface>>
        +stop()
    }
    class UIAdapter {
        <<interface>>
        +capture(device, secrets)
    }
    class NavigatorPort {
        <<interface>>
        +decide(request)
    }
    class PlatformFactory {
        <<interface>>
        +device_driver()
    }

    PlatformFactory ..> DeviceDriver
    PlatformFactory ..> StaticAnalyzer
    PlatformFactory ..> CrashSentinel
    PlatformFactory ..> UIAdapter
    DeviceDriver ..> ActionCommand
    StaticAnalyzer ..> AppMetadata
    CrashSentinel ..> CrashWatch
    EmulatorLauncher ..> RunningEmulator
    CrashWatch ..> CrashEvent
    UIAdapter ..> ScreenState
    NavigatorPort ..> ActionCommand
```

---

## 7. Mapping the crash catalog

### 7.1 "Expected" column to `CrashKind` and `Severity`

| Catalog "Expected" | `CrashKind` | Facts that decide | `Severity` (rule) | Entries |
|---|---|---|---|---|
| Java exception, reached by Intent or deep link | `JAVA` | external intent | MEDIUM (5) | INT-01, INT-02, INT-04, INT-05, DL-01, DL-02, R8-01 |
| Java exception, reached by interaction or environment | `JAVA` | user flow | HIGH (6) | FLOOD-01, FORM-01, FORM-02, RACE-01, RACE-02, WIN-01, LIFE-01, LIFE-02, PERM-01, NET-01, SER-01, COMP-01, AUTH-01, WEB-01, OPQ-01 |
| Crash loop | `JAVA` | in crash loop | CRITICAL (4) | BOOT-01 |
| `SIGSEGV`, tombstone | `NATIVE` | none | CRITICAL (2) | NAT-01 |
| ANR | `ANR` | none | MEDIUM (3) | ANR-01, FORM-03 |
| Non-fatal logged exception | `NON_FATAL` | none | LOW (1) | LOW-01 |
| StrictMode violation | `STRICT_MODE` | none | LOW (1) | LOW-02 |

INT-03 is removed from the catalog. INT-05 leaves its exception to the app; it is assumed to be a fatal Java exception. "Crash loop" is not a kind: it is a fact about how often the app crashes. The precision controls CTRL-01…04 must produce no `CrashEvent` at all.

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

## 8. Spike outcomes

The first draft assumed an answer for every element below. The spikes S-01, S-03, S-07 and S-09 are done ([05-spikes.md](05-spikes.md)); S-06 is listed because it changes the restore of device settings. "Held" means the assumption stands, "changed" that the model above was updated, "open" that no spike measured it.

| Element | Spike | Assumption of the first draft | Outcome | Effect |
|---|---|---|---|---|
| `CrashWatch` / `CrashSentinel` | S-01 | A log stream loses no crash over 50 provoked crashes and survives process restarts | **Held at normal log volume** (50 of 50 Java crashes on Android 16 and 10, with a restart between each). **Changed under load**: an app that floods the log loses its own report, while the `events` records keep every crash | Two signals: the log stream is the evidence, `am_crash` and `am_anr` are the count ([§3.5](#35-commandringbuffer-crashevent-and-crashgroup), [§5.1](#51-needed-in-m1)). [ADR-0008](adr/0008-async-core-thread-bridged-adapters.md): its condition is met |
| Stream restart and gaps | S-01 | The end of the stream is a normal event | **Held**: `logcat` exits with status 255 and nothing on stderr; restarting with `-T <last timestamp>` recovered a crash caused with no reader attached | `CrashStreamGap` and the restart in the `CrashWatch` contract ([§5.1](#51-needed-in-m1), [state machine §5.3](07-state-machine.md#53-crash-stream-end-or-gap)). A gap long enough to overwrite the device buffer, physical USB disconnection and reboot were not tested |
| Relaunch after a crash | S-01 | A plain start relaunches the app | **Changed**: after repeated crashes the system keeps the dead process behind its error dialog and a plain start is swallowed | Force stop before every launch ([§3.4](#34-actioncommand-hierarchy), [state machine §2.2](07-state-machine.md#22-the-launch-procedure)) |
| `CrashSentinel.open` returning once capture is active | S-01 | The adapter can tell when the stream is live | **Decided**, not measured: `open` reads the clock of the device and starts both streams with `-T` from that instant, so the replay by `logcat` itself closes the window | [ADR-0050](adr/0050-crash-sentinel-rules.md) d: it returns once both processes run |
| `CrashEvent.occurred_at` | S-01 | Device timestamps convert to host time accurately enough | **Open**: not measured. The sentinel reports the clock of the device (`-v epoch`) as an aware UTC time, and converting it to host time is not its job | Clock offset measured in `BOOTSTRAP` and checked early in M3 (SM-12); [ADR-0050](adr/0050-crash-sentinel-rules.md) d |
| `CrashEvent.stack`, `process`, `pid` | S-03 | A non-root device exposes the Java stack, the native signal and an ANR report with process identity | **Held, with limits**: Java, native and ANR are detectable and described without root on both versions, but no single source is complete. The ANR line in the log has no stack; the PID of a native `am_crash` is the system server's | `stack` is optional for ANR and for `SYSTEM_EVENT`, `pid` is optional ([§3.5](#35-commandringbuffer-crashevent-and-crashgroup)); the report documents the limit (R-01) |
| `NATIVE` detection | S-03 | Native crashes are visible without reading tombstone files | **Held**: the `crash` log buffer carries the signal and the dump of the crashing thread, and `am_crash` names the native crash. Tombstone files are readable by the shell on the Android 16 emulator, not on Android 10 | NAT-01 and the CRITICAL rule apply on both versions. Physical devices and vendor builds were not checked |
| Expected process deaths | S-03 | Exit information distinguishes a requested kill from a crash | **Partly held**: from Android 11, `exit-info` records a force stop as reason 10 (user requested), distinct from a crash; Android 10 has no `exit-info`. That a requested stop leaves no crash record in the log or `events` was not checked on its own | The watch yields no event for a death the application requested ([§5.1](#51-needed-in-m1)); reconciliation with `exit-info` ignores the stops Bombarda made |
| One event per crash | S-03 | Reports from different sources merge by process and time | **Held**, matching by process name and time, not by PID | Merge in the sentinel ([§5.1](#51-needed-in-m1)); stackless groups merge as in [§2.5](#25-stack-traces-and-crash-signature) |
| `CrashSignature` | S-01, S-03 | Application frames are available and stable for Java, native and ANR | **Held for Java and native** (log stream, dropbox); **ANR** has frames only from dropbox, which is rate-limited on Android 16 (6 entries per tag in a burst) and truncates tombstones. R8-minified builds were not tested | `PARTIAL` and `MINIMAL` signatures stay needed; dropbox is enrichment only ([§3.5](#35-commandringbuffer-crashevent-and-crashgroup)) |
| `UINode` fields and roles | S-07 | Views and Compose dumps expose class, id or description, text, bounds and traits | **Held for Views. Changed for Compose and Flutter**: Compose has no ids unless the app sets test tags as resource ids, and its clickable node is often a plain `View`; Flutter puts labels in the description | `hint` added, `NodeRole` from traits and children ([§3.2](#32-screen-uinode-and-screenstate)) |
| `NodeSelector` | S-07 | A target can always be described by id, description or text | **Changed**: 3 of 19 controls in Compose without test tags and 4 of 17 in Flutter have neither label nor id | Optional everywhere; coordinates as the fallback ([§3.2](#32-screen-uinode-and-screenstate)) |
| Text of `PASSWORD` nodes | S-07 | `text` is `None` for password nodes | **Changed**: the dump can expose the value (Views `textPassword` right after typing, Compose `SecureTextField`, WebView), and a revealed field can lose the attribute | The adapter enforces the invariant and masks configured values everywhere, including raw XML ([ADR-0025](adr/0025-ui-tree-rules.md), [§3.2](#32-screen-uinode-and-screenstate)) |
| `StateHash` | S-07 | Ids and roles identify a screen even in Compose | **Changed**: all empty trees share one hash; the first WebView dump after a launch is empty; the two dump tools give different hashes for one screen; list length and a revealed password change the hash | Rules for opaque screens, the first WebView dump and one dump source ([§3.2](#32-screen-uinode-and-screenstate)). Scroll and row traits: open (§9.3) |
| `UiStack` | S-07 | Stacks are detected per app, with `ScreenState.stacks` refining per screen | **Changed**: only Compose and WebView show in the tree; Flutter with semantics gives a usable tree; a canvas is not told from Flutter without semantics | The ADR-0016 "uninformative tree" test replaces the stack as the screenshot trigger ([ADR-0025](adr/0025-ui-tree-rules.md), [§3.2](#32-screen-uinode-and-screenstate)). The enum stays |
| `NavigationDecision` | S-09 | A small local model can emit typed commands as structured output and pass a login screen | **Held on one simple login screen**: `qwen2.5:7b` passed 5 of 5 runs in each decoding mode, about 2 s per step. It invented credentials until the goal repeated the placeholders, and typed `{{password}}}` in 4 of 15 text commands | Output carries a `secret` or a `value` field, with schema-constrained decoding ([§5.2](#52-arriving-later)); see the fallback below |
| Numbered candidate actions (fallback of the first draft) | S-09 | If the model cannot emit commands, the application builds numbered candidate actions and the model picks one | **Not supported by the evidence, not ruled out**: the one numbered variant tried (numbered target nodes with the structured field, S-09 variant B) failed 5 of 5 runs, because the model typed the password into the email node every time. It was not tried with other wording or with prebuilt commands | The fallback stays a fallback. Order: the coordinate format with the `secret` field and constrained decoding (variant A, 5 of 5 passed, minimum steps) first; numbered candidates only if a model fails with it, and then re-measured, not assumed. `NavigationDecision` would become an index only then |
| Screenshot fallback | S-09 | A local vision model can find controls on an opaque screen | **Usable but weak**: `qwen3-vl:4b` hit a tap inside the canvas in 12 of 12 replies on the 0 to 1000 scale and a painted button in 1 to 3 of 3, taking a median of 22 s or more per call. The OPQ-01 crash itself was not reproduced | `NavigationRequest.screenshot` is kept; coordinate convention is converted by the adapter ([§5.2](#52-arriving-later)) |
| Restore of device settings | S-06 | Rotation, network and permissions are all that is restored | **Changed**: a proxy set for `--polite` survives reboots and the death of Bombarda, and `settings delete global http_proxy` alone does not remove it | Proxy added to the settings restored in `TEARDOWN`, with a host record written first ([§5.2](#52-arriving-later), [state machine §5.7](07-state-machine.md#57-teardown), [ADR-0023](adr/0023-polite-best-effort.md)) |

---

## 9. Inconsistencies and decisions

### 9.1 Inconsistencies

| # | Source | Inconsistency | Resolution |
|---|---|---|---|
| I-1 | [ADR-0003](adr/0003-no-ios-placeholders.md) vs specification §4 | ADR-0003 forbids Intents in port signatures, yet §4 requires `SendIntentCommand` and validated intent value objects. `PackageName` rules, `ANR` and `STRICT_MODE` are Android vocabulary too | `IntentSpec` uses only primitive data and reaches ports only inside an `ActionCommand`. Revisit in the Phase 2 ADR |
| I-2 | Specification §4.C | The navigator "accepts normalized JSON trees"; the diagram in §4 omits `NavigatorPort` from the ports | The port takes `ScreenState`; JSON and Pydantic stay in the adapter ([ADR-0005](adr/0005-pure-domain-pydantic-in-adapters.md)) |
| I-3 | Specification §4.B | "`CrashSentinel` publishes crash events on a bus" | The port yields a stream; the application publishes `CrashDetected` |
| I-4 | [ADR-0015](adr/0015-crash-severity-levels.md) vs catalog | The HIGH user flow is "tap, text, rotation, network", but WIN-01 (back), LIFE-02 (process kill) and PERM-01 (revocation) are also HIGH | [ADR-0020](adr/0020-crash-classification-rules.md): every command except sending an Intent is user flow |
| I-5 | [ADR-0015](adr/0015-crash-severity-levels.md) | "Crash during app startup" is undefined: LOW-01 and LOW-02 happen at start yet are LOW; LIFE-02 restarts the process yet is HIGH; Intent fuzzing may start the process | [ADR-0020](adr/0020-crash-classification-rules.md): definition of startup and rule order (§3.5) |
| I-6 | [ADR-0014](adr/0014-test-credential-handling.md) vs [ADR-0013](adr/0013-redaction-for-cloud-llms.md) | A typed username can appear in the next UI tree, screenshot or log. Redaction is off for local models and would not match a plain username | [ADR-0021](adr/0021-masking-known-secrets.md): exact values masked in all captured text; no screenshots of sensitive screens |
| I-7 | Specification §3.A vs [ADR-0004](adr/0004-intensity-and-navigation-axes.md) and the M3 exit criterion | ADR-0004 lets intensity choose the vectors, but the specification lists Intent fuzzing under `--maxima` and `--blind`, not `light`. If `light` excludes it, a `light --blind` run in M3 has nothing to do | [ADR-0022](adr/0022-chaos-vectors-per-intensity.md): `light` includes non-destructive Intent fuzzing |
| I-8 | [ADR-0011](adr/0011-replay-and-rerun.md) | A bounded buffer is presented as the reproduction steps, but it can drop the login and navigation that led to the crash | 100 commands by default, configurable; the report states when the history is truncated |
| I-9 | Catalog INT-03 | As far as the options of `adb shell am` go, there is no way to attach a Parcelable extra, so a malformed one cannot be sent from the host. To be verified | INT-03 removed from the catalog and replaced by INT-05; no `PARCELABLE` extra type |
| I-10 | Catalog WEB-01 | The WebView bridge is expected to catch exceptions thrown by a `@JavascriptInterface` method and hand them to JavaScript, in which case WEB-01 is not fatal. To be verified | WEB-01 stays: the bridge method rethrows on the main thread |
| I-11 | Specification §5 | The static mapper builds an initial `NavigationGraph`, but observed screens are identified by a hash that does not exist before launch | Two node types (`DeclaredDestination`, `StateHash`) |
| I-12 | Specification §4.B | The forensic chain starts with deduplication and ends with severity; discarding duplicates would lose the occurrence that raises severity | Deduplication groups occurrences |
| I-13 | Specification §7 | `state_hasher` is placed in the Android `ui_adapter`, although it works on the platform-neutral `UINode` | A domain function (Q-9) |
| I-14 | S-01 vs §3.5 | A Java crash required a stack, but under log flood it is known only from the system record | `CrashEvent.source`; the stack is optional for `SYSTEM_EVENT`; stackless groups merge as in §2.5 |
| I-15 | S-01 vs §4 and §5.1 | A gap in the crash stream must be recorded, but no event or contract could express it | `CrashStreamGap` event and the `CrashWatch` contract in §5.1 |
| I-16 | S-07 vs §3.2 | The state hash recipe assumed that a list of 3 rows equals one of 30 and that ids and roles identify a screen. All empty trees share one hash, the first WebView dump is empty, the two dump tools disagree, and list length and a revealed password change the hash | Opaque screens have no hash, the first WebView dump is never hashed, one dump source per session ([ADR-0025](adr/0025-ui-tree-rules.md), §3.2). Scroll and row traits stay open (§9.3) |
| I-17 | S-07 vs [ADR-0016](adr/0016-llm-input-text-first.md) and §2.4 | The screenshot fallback was triggered by the UI stack, but Flutter with semantics gives a usable tree and the tree cannot tell a canvas from Flutter without semantics | The tree decides ([ADR-0025](adr/0025-ui-tree-rules.md)); `UiStack` stays informational |
| I-18 | S-09 vs §2.2 and §5.2 | The model was left to write a `{{password}}` placeholder inside the text it types, which a valid but malformed reply can corrupt | The model output has a `secret` or a `value` field and the adapter builds the `TextTemplate` (§5.2) |
| I-19 | `CrashInfo` in AOSP and the golden samples vs §2.5 and §3.5 of this document | Rule 1 takes the root cause, but the system record names the deepest cause that has frames; rule 5 owns native frames by library, but the application frames of a native dump are managed methods; §3.5 gives the occurrence no signature; §2.5 merges a whole group of stackless occurrences | [ADR-0048](adr/0048-crash-signature-rules.md): the deepest trace with frames signs the crash; managed frames in an application namespace are the application's, whatever their library; `CrashOccurrence` carries its signature; each stackless occurrence is merged on its own |

### 9.2 Decisions on the open questions

| # | Decision | Recorded in |
|---|---|---|
| Q-1 | The definition of startup is accepted; an ANR at startup is MEDIUM, to be revisited after the first end-to-end runs | [ADR-0020](adr/0020-crash-classification-rules.md) |
| Q-2 | Back, background, process kill and permission revocation count as user flow | [ADR-0020](adr/0020-crash-classification-rules.md) |
| Q-3 | `NON_FATAL` and `STRICT_MODE` do not change the `--ci` exit code | [ADR-0020](adr/0020-crash-classification-rules.md) |
| Q-4 | Configured secret values are masked in all captured text for every model; screenshots of sensitive screens (with a secret value or a password field) are neither sent to any model nor saved in reports, and the report notes "screenshot withheld: sensitive screen" (detail for M6-5) | [ADR-0021](adr/0021-masking-known-secrets.md) |
| Q-5 | `light`: input fuzzing, rotation, non-destructive Intent fuzzing. `maxima` adds network cuts, permission revocation, process kill, concurrency hammer and full Intent fuzzing | [ADR-0022](adr/0022-chaos-vectors-per-intensity.md) |
| Q-6 | INT-03 is removed and replaced by INT-05; WEB-01 stays, with the bridge rethrowing on the main thread | [crash catalog](../fixtures/dummy-app/CRASH-CATALOG.md) |
| Q-7 | The history keeps 100 commands by default, configurable; truncation is stated in the report | this document |
| Q-8 | `SessionContext` is mutable | this document |
| Q-9 | The structural state hash lives in the domain | this document |
| Q-10 | A crash loop is two consecutive launches that crash with no other input | [ADR-0020](adr/0020-crash-classification-rules.md) |
| Q-11 | `NavigatorPort` is introduced in M4, with random exploration as its first implementation | this document; backlog M4-9 (formerly M5-1) |
| Q-12 | The crash signature has no line numbers | this document |

### 9.3 Open questions left by the spike outcomes

These need a measurement or a decision that this reconciliation does not take; none of them changes an accepted ADR.

| # | Question | Where it is settled |
|---|---|---|
| O-1 | Which traits leave the state hash so that list length, scrolling and a revealed password do not change it (scroll containers, row clickability, the `PASSWORD` attribute) | M4-3, against golden samples of each dump source |
| O-2 | Whether `NodeSelector` should also match on `hint`, for inputs that have no id, text or description | M4-1 |
| O-3 | How an opaque screen is remembered by the exploration (it is not a graph node), for example by a region of the screen | M4-4 |
| O-4 | How enrichment (dropbox, tombstone, `exit-info`) reaches the report: a later record or a delayed event. **Answered for M3-4 by [ADR-0050](adr/0050-crash-sentinel-rules.md) g**: the ANR stack from dropbox is part of the event, which waits up to 5 s for it, and `exit-info` is read after a gap; tombstones and `bugreport` stay with M6 | M6 |
| O-5 | The dump source of a session (uiautomator2 was faster and handled busy screens) and how its leftovers are removed | M4-1 and M4-7 |
| O-6 | Whether the LLM adapter constrains a reply to one command or accepts a list | M5-2 |
