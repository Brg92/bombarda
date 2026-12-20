# SPDX-License-Identifier: Apache-2.0
"""The event bus of a session, whose error log holds no secret (ADR-0050 j, ADR-0056)."""

import logging
import traceback
from collections.abc import Callable, Mapping

from bombarda.application.event_bus import DomainEventBus, SubscriberFailure
from bombarda.domain.events import DomainEvent
from bombarda.domain.secret import Placeholder, Secret, mask_secrets

_logger = logging.getLogger(__name__)


def masking_error_handler(
    secrets: Mapping[Placeholder, Secret],
) -> Callable[[SubscriberFailure[DomainEvent]], None]:
    """An error handler that logs the traceback of a failing subscriber with `secrets` masked.

    The message of an exception can carry a value that the app showed. The event itself is not
    logged, only its type, as the default handler does.
    """

    def handle(failure: SubscriberFailure[DomainEvent]) -> None:
        error = failure.error
        text = "".join(traceback.format_exception(type(error), error, error.__traceback__))
        _logger.error(
            "subscriber %s failed on %s\n%s",
            failure.subscriber,
            type(failure.event).__name__,
            mask_secrets(text, secrets),
        )

    return handle


def session_event_bus(secrets: Mapping[Placeholder, Secret]) -> DomainEventBus:
    """The bus of a session, which masks the secrets in the tracebacks it logs."""
    return DomainEventBus(masking_error_handler(secrets))
