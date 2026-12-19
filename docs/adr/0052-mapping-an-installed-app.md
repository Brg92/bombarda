# ADR-0052 — Mapping an installed app

- **Status:** Accepted
- **Date:** 2026-12-19
- **Originating open decision:** D-50

## Context
In `-p` mode the app is already on the device. The specification (§2.A, launch mode 2) says Bombarda "temporarily extracts the package/metadata from the device for static analysis", and the pre-flight of §3 runs the static mapper on it. [ADR-0040](0040-apk-install-launch-rules.md) built the extraction: `DeviceDriver.fetch_artifact` copies every file of `pm path` into a directory, the base and each split. What is left (backlog M3-3) is giving that set to the `StaticAnalyzer` and getting the `AppMetadata` back.

The set must be given whole. A device holds one base and several splits (one ABI, one density, its languages, features), and the native libraries are in the ABI split, never in the base ([S-02](05-spikes.md#s-02--split-apks)); the manifest components of a feature split are in the feature split. Passing `artifact.base` alone would lose both.

The files are an app of the user's phone, so they are private; they can be hundreds of MiB (S-02 sets reached 510 MiB of DEX across four apps); and the call can be cancelled by SIGINT at any moment (ADR-0008).

Neither the session loop nor the CLI exists yet (M3-8), so this task builds the use case only.

## Options considered
1. **Shape and lifetime of the files:** (a) a plain async function that returns the metadata, the files gone when it returns; (b) an async context manager like `session_device` that yields the metadata and the artifact and keeps the files until the session ends. (b) lets M6-2 read `classes.dex` later, at the cost of holding the app for a whole run.
2. **Where the files go:** (a) a private directory under `TMPDIR`, removed afterwards; (b) a cache under `~/.cache/bombarda`. Nothing reuses the files, and a cache of other people's apps is a privacy liability.
3. **Checks on the result:** (a) the package of the metadata must be the requested one; (b) trust `pm path`.
4. **Disk space:** (a) no limit in the use case; the analyzer already bounds what it reads ([ADR-0047](0047-static-mapper-reading-an-apk.md)); (b) a size check before the copy. `fetch_artifact` exposes no sizes before copying, and M3-18 owns the free-space helper.
5. **Cancellation:** (a) remove the directory and accept what a worker thread may still do; (b) wait for the threads. Waiting makes SIGINT slow, which M3-17 works to avoid.
6. **Events:** (a) none, only a log line; (b) a new domain event. The session loop decides what the bus reports ([ADR-0028](0028-event-bus-semantics.md)).

## Decision
A plain function that pulls, analyzes and removes the files (options 1a, 2a, 3a, 4a, 5a and 6a).

**a. Shape.** `map_installed_app(driver, analyzer, device, app, *, scratch_root=None) -> AppMetadata`, in `application/map_target.py`. It pulls with `fetch_artifact`, passes the **whole** `AppArtifact` (base and every split) to `StaticAnalyzer.analyze`, and returns the metadata. The files exist only for the duration of the call.

**b. Where.** `tempfile.mkdtemp(prefix="bombarda-pull-")`: it honours `TMPDIR` and has mode 0700, so no other local user reads the pulled app. `scratch_root` points tests elsewhere. The directory is removed with `shutil.rmtree`, in a thread, in a `finally` that also runs when the task is cancelled. A removal error is logged and never hides the exception being raised.

**c. Checks.** `metadata.package` must equal the requested package, or `AnalysisFailed` names both: a `pm path` answer for another app must not drive a session. An empty set is already `CaptureFailed` from the driver. Errors keep their types (`CaptureFailed`, `DeviceUnavailable`, `AnalysisFailed`) and are not wrapped. One info line logs the number of files and their total size, naming no path but the scratch directory.

**d. Size and disk space.** The use case sets no limit. A full disk while copying already ends as `CaptureFailed`: the transport maps `OSError` (it is in `_PROTOCOL_ERRORS`) to it and `fetch_artifact` removes the partial copies. The use case recognizes it by the cause chain (`error.__cause__` is an `OSError` whose `errno` is `ENOSPC`), never by the text of the message, logs one line that names the scratch directory and suggests `TMPDIR`, and re-raises the same `CaptureFailed` unchanged.

**e. Cancellation.** The directory is gone after a cancellation during the pull and during the analysis. Two residuals are accepted (see Consequences).

**f. Events.** No new domain event. The log line of c is all.

**Readings of the project documents**, where they disagree or leave a gap:
- [ADR-0040](0040-apk-install-launch-rules.md) says `fetch_artifact` is the extraction and that "M3-3 keeps the wiring into the static mapper". This task is that wiring at the application level; the CLI and session part waits for M3-8.
- [ADR-0047](0047-static-mapper-reading-an-apk.md) lists as a follow-up to "analyze the pulled set of an app installed from `.apks` (M3-8, with M3-3)". This task supplies the function. After `install` of an `.apks` returns the package name, M3-8 calls the same function with it; nothing here is specific to `-p`.
- M6-2 needs the `classes.dex` of the target to compare the R8 marker of the build with `--mapping` (S-10). Because the files are removed here, M6-2 has to pull again, or the marker has to be read before the files go.

## Consequences
- M3-8 calls `map_installed_app` in the pre-flight of `-p`, and after `install` for `-a`. It decides what the bus reports.
- Two residuals of cancellation. First, `pull_file` of `adbutils` runs in a worker thread, not in a subprocess, so the helper of [M3-17](../02-backlog.md) does not cover it: after a cancellation the thread may finish writing one file into the directory already removed. That file is an unlinked inode freed when the copy ends, and no new copy starts. Second, `StaticAnalyzer.analyze` also runs in a thread: after a cancellation it may keep reading files that are gone. Open files stay readable on Linux; a file not yet opened fails inside a result nobody awaits. Both are for M3-17's review.
- Tests cancel during the analysis with an analyzer that waits on an `asyncio.Event`, not with a real worker thread, so they stay deterministic. The two residuals are therefore documented, not tested.
- A free-space check before the pull is a follow-up once the helper of M3-18 has merged. Until then a full disk is reported after the fact, with the hint of d.
- The pulled files exist only while the analysis runs. A task that needs them later (M6-2) pulls again, which costs one more copy of the app per run; the alternative is a context manager, rejected here as holding hundreds of MiB for a whole run for a single later reader.
- Behaviour on a device is not confirmed here: a split set pulled from a phone and mapped, and a cancelled pull leaving nothing under `TMPDIR`, are verified by M3-10.
