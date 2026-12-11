# SPDX-License-Identifier: Apache-2.0
"""Domain exceptions.

A crash of the target app is data, never an exception.
"""


class BombardaError(Exception):
    """Base class of every Bombarda error."""


class InvariantViolation(BombardaError, ValueError):
    """A domain object was asked to hold an invalid value."""


class PortError(BombardaError):
    """Base class of the errors adapters raise through ports."""


class DeviceUnavailable(PortError):
    """The device cannot be reached."""


class CommandFailed(PortError):
    """A command could not be carried out on the device."""


class UnsupportedCommand(PortError):
    """The adapter cannot carry out this kind of command."""


class AnalysisFailed(PortError):
    """The static analysis of the app did not succeed."""


class InstallFailed(PortError):
    """An app could not be installed on the device."""


class CaptureFailed(PortError):
    """Data could not be captured from the device."""


class NavigationFailed(PortError):
    """The navigator could not decide what to do next."""
