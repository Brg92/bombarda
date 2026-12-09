# ADR-0028 — Event bus semantics

- **Status:** Accepted
- **Date:** 2026-12-09
- **Originating open decision:** — (specification §4.B, backlog task M1-7)

## Context
Specification §4.B asks for an asynchronous event bus on which crash events are published, and to which the state machine, the `ForensicCollector` and the terminal UI react in parallel. In the [domain model](../06-domain-model.md#4-domain-events) the application layer is the publisher, and the events are the record of a session: a lost `CrashDetected` is a crash missing from the report, and `SessionEnded` is published exactly once ([state machine](../07-state-machine.md#71-invariants), V-2). The subscribers differ in speed (redrawing a terminal against collecting evidence from the device), and a defect in one of them must not stop a session. The core is asynchronous ([ADR-0008](0008-async-core-thread-bridged-adapters.md)).

## Options considered
1. **Sequential awaiting** — `publish` awaits each handler in turn. No queues, no tasks, and the effects of an event are visible when `publish` returns; but one slow handler blocks the publisher and every other subscriber, so a slow screen or evidence collection delays the session, and subscribers do not react in parallel.
2. **One unbounded queue and one task per subscriber** — `publish` only enqueues; each subscriber consumes at its own pace, in order, isolated from the others. Memory grows while a subscriber lags behind, and the publisher cannot know when an event has been handled.
3. **Bounded queues with drops** — memory is capped; but a full queue loses events, which may be crash events. Making `publish` wait on a full queue instead brings back the coupling of option 1.

## Decision
The application layer has an in-process event bus with one unbounded queue and one task per subscriber (option 2), built on `asyncio` alone and generic over the event type, with these semantics:

- **Subscription** is by event type and includes subclasses; it returns a handle that unsubscribes. Handlers are coroutine functions.
- **Publishing** is a plain, non-asynchronous call: it never waits for a subscriber and never drops an event.
- **Order:** each subscription receives events in publish order; different subscriptions run concurrently. There is no order between subscriptions, not even between two of the same component: one that needs a single order over several event types subscribes once to a common base type.
- **Unsubscribing** stops new events from being queued for that subscription; the ones already queued are still delivered.
- **Errors:** a handler that raises affects neither the publisher nor other subscribers, and keeps receiving. The error goes to an injected error handler, which logs it by default; the log names the event type but not its content.
- **Closing:** `aclose()` refuses new publications and subscriptions, delivers everything already queued and ends the tasks. Publishing after that raises. The bus is an asynchronous context manager. A handler cannot close the bus, since it would wait for itself.
- **Cancellation:** cancelling the task that awaits `aclose()` abandons the drain: the subscriber tasks are cancelled and awaited, so none is left behind, and the number of undelivered events is logged for each subscriber. This is the only way an accepted event goes undelivered.

## Consequences
- The sentinel, the state machine and the other publishers are never slowed down by a subscriber.
- Handlers run after `publish` returns: code that needs the effect of an event must not assume it has happened. Reliable state belongs to the publisher, not to a subscriber's side effect.
- A handler that publishes in reaction to an event gets an error if the bus is already closing. The owner publishes everything it needs before closing.
- A handler that never returns makes `aclose()` wait for ever; the owner bounds it with a timeout (`TEARDOWN` gives every step one) and accepts losing what was not delivered.
- Memory is not bounded. This is acceptable for the volume of a time-limited session on one device ([ADR-0012](0012-single-device-per-session.md)); it is revisited if a high-rate event type is added.
- The bus is used from the event loop thread only; code running in a worker thread hands events to the loop first.
- M1-5 binds the bus to `DomainEvent`.
