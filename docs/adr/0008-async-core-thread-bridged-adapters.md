# ADR-0008 — Asynchronous core with thread-bridged adapters

- **Status:** Accepted
- **Amended by:** ADR-0058
- **Date:** 2026-12-08
- **Originating open decision:** D-07

## Context
A session runs several activities concurrently: streaming logcat, sending chaos commands, waiting for LLM responses, tracking session time and device temperature, and shutting down cleanly on Ctrl-C while restoring the device. The specification chooses `asyncio` (§6), but the main Android libraries (`adbutils`, `uiautomator2`, `androguard`) are synchronous and blocking.

## Options considered
1. **asyncio core, thread-bridged adapters** — orchestrator, event bus and ports are asynchronous; adapters wrap blocking calls in `asyncio.to_thread`; logcat is read as a native asynchronous subprocess stream. Consistent with the specification, simple cancellation and shutdown; two concurrency models to understand and asynchronous test setup.
2. **Threads only, no asyncio** — familiar and uses libraries as they are, but coordinating, cancelling and shutting down many threads is fragile, and it departs from §6 and the event-driven principle.

## Decision
Ports and the application layer are asynchronous; infrastructure adapters run blocking library calls through `asyncio.to_thread`, and the crash sentinel consumes `adb logcat` through `asyncio.create_subprocess_exec`.

## Consequences
- **Condition:** the logcat part is confirmed only if spike S-01 meets its success criterion (no crash lost across 50 consecutive provoked crashes, including process restarts). If it fails, the crash capture mechanism is revisited in a new ADR; the concurrency model stays.
- The domain stays synchronous and free of `asyncio`: it holds data and rules, not I/O.
- Tests of the application layer use `pytest-asyncio` with fake adapters.
- Thread pool size and cancellation of in-flight blocking calls must be handled in teardown (M4-7).
