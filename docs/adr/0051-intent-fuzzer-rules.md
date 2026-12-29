# ADR-0051 — Intent fuzzer rules

- **Status:** Accepted
- **Amended by:** ADR-0061
- **Date:** 2026-12-19
- **Originating open decision:** D-49

## Context
Backlog task M3-6 delivers the `intent_fuzzer` of the specification (§4, "Deterministic Attack Scripts"): from what the static mapper knows about the app ([ADR-0047](0047-static-mapper-reading-an-apk.md)) and a `Seed`, a repeatable sequence of `SendIntentCommand`s for the exported components of the target, and the Android execution of that command. [ADR-0022](0022-chaos-vectors-per-intensity.md) left open where "non-destructive" Intent fuzzing ends. The dummy app ([ADR-0046](0046-dummy-app-build-and-triggers.md)) holds six entries that only this vector can reach: INT-01, INT-02, INT-04, INT-05, DL-01 and DL-02, and the precision control CTRL-01.

Facts that shape the rules:

- `IntentSpec` holds an action, a component, a data URI, extras, categories and flags. Its values are hostile by design, so the adapter owns the quoting ([ADR-0031](0031-runtime-dependency-licenses.md) allows only the system adb, and every existing call quotes with `shlex.quote`).
- `AppMetadata` has no extra keys: the manifest does not declare them, and the static mapper reads none. INT-02 crashes only when the extra `label` is not a String.
- ADR-0047 writes the deep links of the dummy app as `dummy://item` and `dummy://import`, without a path or a placeholder: a filter has no `{id}`. DL-02 is therefore the link as written, and DL-01 and INT-05 need a path segment appended.
- ADR-0047 drops categories and MIME types and says the fuzzer sends explicit intents.
- `start -W` never answers on Android 10 when the activity crashes while it starts, so no start waits for the activity ([ADR-0040](0040-apk-install-launch-rules.md)). `am startservice` of an app in the background is refused, and on Android 16 a crashed service is restarted by the system ([ADR-0046](0046-dummy-app-build-and-triggers.md)).
- The state machine runs deterministic vectors "seeded from `Seed.derive(vector)`" and keeps "each vector's position, so it resumes where it stopped" (§STRESSING).

## Options considered
**a. Where the generator lives**
1. The pure generator in the domain, `domain/intent_fuzzing.py`; the adb part is the driver's `execute`.
2. The generator in `infrastructure/platforms/android/scripts/`, as the specification's tree has it, behind a new factory method.

**b. Determinism, order and resumption** — an RNG object with a stream per vector, or positions derived from `Seed.derive`; a systematic pass first, or random draws only.

**c. The mutation catalogue and the boundary of ADR-0022** — a closed list of named mutations, or a free-form fuzzer.

**d. Extra keys** — a dictionary given to the generator, or harvesting candidate keys from the DEX string table now.

**e. Sizes and characters** — bounds on generated values and on what the driver sends.

**f. How the driver sends an intent** — a pure builder plus one quoting point in the transport, or a command string built by the driver.

**g. MIME types and the command record** — a mutation on the type of the data, which needs a field in `IntentSpec` and a new record version, or none.

## Decision
**1 of a**, a SHA-256 stream indexed by position with a systematic pass first (b), a closed catalogue (c), a key dictionary (d), bounds and refusals (e), a pure builder with one quoting point (f), and no MIME mutation (g), as below.

### The generator (a, b)
`domain/intent_fuzzing.py` is rules over domain values with no I/O, clock or global random state, like `crash_signature.py`. The specification's tree places `intent_fuzzer.py` under `platforms/android/scripts/`; this is a deviation. The module uses vocabulary the domain already accepts (activity, service, receiver, intent: inconsistency I-1 of the domain model) and stays until the Phase 2 ADR on platform neutrality.

`fuzz_cases(metadata, seed, vectors, start=0, extra_keys=DEFAULT_EXTRA_KEYS)` yields `(position, FuzzCase)` lazily. A `FuzzCase` is the `SendIntentCommand`, its vector (`INTENT_FUZZING_SAFE` or `INTENT_FUZZING_FULL`), its mutation family and its variant. It exists only in the generator: what enters the command history is the plain command, so the record format of [ADR-0049](0049-command-history-rules.md) does not change.

- **Randomness.** Everything comes from `seed.derive("intent_fuzzing")` and its own derivations: SHA-256, the same on every machine and Python version. No `random` method is used, since their algorithms may change between versions.
- **Systematic pass.** One case for each (entry point, family, variant) of the catalogue below, each exactly once, with the canonical values of the table. Its order is fixed by the seed in two tiers: first the cases that need no extra key (actions, deep links, data, flags), then the per-key ones. The dictionary of keys multiplies the extras by about a hundred for each component, and left in one permutation it would bury the structural cases, which are few and where INT-01, INT-04, INT-05, DL-01 and DL-02 are. Inside a tier, a case sorts by the derivation of its own identity, so adding an entry point does not reorder the others. The pass is finite, and `pass_length` tells how long: the dummy app gives 981 safe cases and 1,534 in all, so a short run does not reach the end of it.
- **Random phase.** After the pass, endless: position `n` draws a case of the pass from `seed.derive(f"intent_fuzzing:{n}")` and draws its values again (numbers, lengths, texts, flag masks, segments). It repeats what was tried with other values, which keeps a long `maxima` run busy.
- **Resumption.** The position is the index in this sequence. `start=k` gives exactly the tail from `k` of what `start=0` gives, without replaying the head. A session that keeps the position of the vector resumes where it stopped.
- **Same seed and metadata, same sequence.** The entry points are taken in the order of class name and kind, whatever the order of the metadata. Different seeds give different orders. The sequence depends on the set of enabled vectors: a session reproduced with another intensity is another sequence, and each vector may also be run apart, with its own position, by giving a single vector.
- **Nothing to try.** An app with no eligible entry point gives an empty sequence, which the session can read as "nothing to try" ([ADR-0026](0026-sessions-with-nothing-to-try.md)).
- **Pinned prefix.** A test pins the first commands for a fixed seed on the dummy app. Changing the order or the derivation breaks the reproduction of old runs, so it needs a note in this ADR.

### The catalogue and the boundary (c)
Targets are the exported activities, services and receivers of the target package; content providers have no `am` path and are out of scope. Every intent is explicit: it names the component, so it cannot be answered by another app or a chooser. A case carries one mutation. The base action of a case that does not mutate the action is the first declared action of the component (`VIEW` first for deep links), else none, so an extra reaches code behind an action check.

**The boundary.** A case is **safe** when it comes from an exported entry point without a permission *and* from a family marked safe; every other case is **full**. Safe cases cannot change the state of the device or of the task stack beyond the target app, and a refused one is just a refusal. Full adds what can disturb the task stack, the recents, other users of a permission, or the size of what the device handles. `light` runs the safe cases, `maxima` both, which is what ADR-0022 left open.

| Family | Vector | What it sends | Catalogue |
|---|---|---|---|
| `bare_component` | safe | the component alone, when it declares no action | INT-01 |
| `no_action` | safe | the component alone, when it declares actions | INT-04 (service) |
| `declared_action` | safe | each declared action alone | |
| `unknown_action` | safe | an action no component declares | |
| `extra_null` | safe | each candidate key as a null extra (`--esn`) | |
| `extra_empty_string` | safe | each key as an empty String | |
| `extra_wrong_type` | safe | each key as an int, a long, a boolean, a float and a String list | INT-02 |
| `link_as_written` | safe | each deep link as the manifest gives it, with its action | DL-02 |
| `link_missing_segment` | safe | the link without its last path segment, when that differs | |
| `link_text_segment` | safe | a text segment (`abc`), which is not a number and has no `=` | DL-01, INT-05 |
| `link_negative_number` | safe | the segment `-1` | |
| `link_overflow_number` | safe | the segment `9223372036854775808` (2^63) | |
| `link_empty_segment` | safe | an empty segment (`dummy://item/`) | |
| `link_bad_escape` | safe | broken percent-encoding (`%`, `%zz`, a cut multi-byte sequence) | |
| `link_equals_segment` | safe | segments with a lone `=`, an empty key or an empty value | |
| `link_hostile_segment` | safe | `..`, spaces, `?`, `#`, an encoded slash, quotes, markup | |
| `link_unexpected_scheme` | safe | the link with another scheme | |
| `link_unexpected_host` | safe | the link with another host | |
| `data_malformed` | safe | a malformed data URI, for a component with no deep link | |
| `extra_oversized` | full | each key as a String of 16 KiB | |
| `data_oversized` | full | a data URI of 16 KiB | |
| `action_oversized` | full | an action of 16 KiB | |
| `extra_long_list` | full | each key as a long list of Strings or ints | |
| `extra_control_chars` | full | each key as a String of control and format characters, without NUL | |
| `flags_anomalous` | full | task, document and history flags, and all bits of a 31-bit mask | |

A segment replaces a placeholder (`{id}`) or a wildcard (`*`) of the link; a link with neither gets it appended as a last path segment. A link that is only a scheme gets it after the colon. Receivers and entry points with a permission get the whole catalogue, tagged full: a refusal comes back as a `FAILED` result. The `extra_*` families are applied to each key of `extra_keys`.

**Equivalences with the catalogue** (the oracle test of the dummy app): INT-01 is `bare_component` on `ProfileActivity`; INT-02 is `extra_wrong_type` with the key `label` as an int on `LabelActivity`; INT-04 is `no_action` on `SyncService`; INT-05 is `link_text_segment` on `ImportActivity`; DL-01 is `link_text_segment` on `ItemActivity`; DL-02 is `link_as_written` on `ItemActivity`. DL-01 and INT-05 are one intent and one URI on two entry points: they are not duplicated. The generated intents differ from the commands of the dummy app's README in two ways: they carry no `-S`, and the deep links and INT-05 name the component with `-n`, where the README sends an implicit `-a VIEW -d …` intent that another app could answer.

### Extra keys (d)
Static analysis finds no extra keys. The generator takes `extra_keys: tuple[str, ...]`, with a documented default dictionary of common keys (`id`, `name`, `label`, `title`, `text`, `url`, `uri`, `data`, `type`, `mode`, `query`, `message`, `key`, `value`, `token` and three `android.intent.extra.*` keys). **INT-02 is reached through the dictionary, not through analysis**, and an app whose keys are not in it is only reached by luck. A backlog follow-up, M4-11, proposes to harvest candidate keys from the DEX string table that the static mapper already reads.

### Sizes and characters (e)
- A generated string is at most 16 KiB (`MAX_VALUE_LENGTH`, in characters, ASCII for the oversized ones), a list at most 256 items, an int in the range of its type. A generated value holds no NUL. Oversized values use a character that needs no escaping.
- The driver refuses, as a `FAILED` result with a one-line reason and without contacting the device: a NUL in any value, a string that cannot be encoded in UTF-8, an `INT` outside 32 bits or a `LONG` outside 64, flags of 2^31 or more (`am -f` reads a signed int), a float that is not finite, an empty int list, a string list that `am` cannot read back (an empty list, or a last item that is empty or ends with a backslash), a provider, an intent whose component belongs to another package than the app, and arguments whose quoted length exceeds 64 KiB. The limits of the adb shell protocol and of Binder differ by Android version; they are to be measured by M3-10, and the numbers are a start.

### Sending an intent (f)
- `infrastructure/platforms/android/intents.py` is pure. It turns an `IntentSpec` into the arguments after `cmd activity`: `start` for an activity or no component, `start-service` for a service, `broadcast` for a receiver; then `-n`, `-a`, `-d`, `-c` for each category and `-f`, then the extras: `--es`, `--esn`, `--ei`, `--el`, `--ez`, `--ef`, `--eu`, `--ecn`, `--eia` and `--esa` (a comma inside an item is written `\,`, as `am` reads it). A component is written `package/.Rest` when its class is in the package, as `cmd package` prints it.
- The transport has one new call, `send_intent`, which quotes every argument with `shlex.quote` in one place and runs `timeout -s KILL 10 cmd activity …` on the device: `cmd`, not the `am` script, for the reason of `start_activity`. No `-W` (ADR-0040) and no `-S`: restarting the app is the session's choice (M3-8). A shell never sees an unquoted argument, so a value such as `$(…)` stays text.
- A pure function reads the answer: a line that starts with `Error`, `Exception occurred`, `Security exception` or `java.lang.`, or that holds `app is in background`, `Not found` or `Can't find service`, makes the result `FAILED`, with the first such line as the reason, on one line, masked like the other results. Anything else is `DONE`, including a warning that the activity was brought to the front. No answer in time is `DONE` with a warning, as in `_launch`: the intent was probably delivered and the target did not finish, which is the sentinel's business. A crash is never a result of the driver.
- `start-service` for an app in the background is refused on recent Android; that is a `FAILED` result, so the session brings the app to the foreground first.

### MIME types and the record (g)
No mutation on the MIME type: `IntentSpec` has no such field and ADR-0047 does not keep types. `IntentSpec` and the command record (`SCHEMA_VERSION = 1`) do not change.

## Consequences
- **Deviation from the specification:** the generator is in the domain, not in `platforms/android/scripts/`. The Android code that sends is in the driver and `intents.py`.
- ADR-0022 is amended: its boundary is the one above ("Amended by ADR-0051" in its header).
- **M3-8 owns the session rules.** It brings the app to the foreground before it sends a service intent, and decides whether to restart the app between cases (`-S` is not part of the command). INT-04 is a start of a service with no action. On Android 16 the system restarts the crashed service after 1 s, so **one INT-04 trigger gives two identical crashes** and a third start is scheduled 30 minutes later; the crash deduplication of [ADR-0048](0048-crash-signature-rules.md) groups the two, and `pm clear` or a force stop cancels the later start.
- INT-02 depends on the key dictionary until the follow-up. A service or receiver that ignores intents without the right action, or an app that checks the sender, hides what follows.
- The MIME mutation family is left out. No backlog line is added for it.
- Nothing here has met a device. M3-10 checks: each oracle intent crashes the dummy app as catalogued and CTRL-01 does not; the exact answers of `am` for a success, a refusal, an unknown component and a service started in the background, on Android 10 and 16; the size limits; the behaviour of `cmd activity broadcast` and `start-service` on both; and that no hostile value changes what runs on the device.
- Pending checks aside, the systematic pass is finite and cheap to test, which makes the oracle certain; the random phase gives the same vector a long run without repeating the pass.
