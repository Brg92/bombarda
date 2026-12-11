# ADR-0044 — Android devices without USB access

- **Status:** Accepted
- **Date:** 2026-12-11
- **Originating open decision:** D-42

## Context
§3.C of the specification asks `doctor` to check the USB permissions (`udev`). [ADR-0039](0039-doctor-checks-and-exit-code.md) relies on `adb` for it: a device the user may not open is expected in the state `no permissions`, which [ADR-0042](0042-milestone-2-hardening.md) names in `list` too.

Observed on 2026-12-11 on one Linux host, with `adb` 37.0.3: with its server already running, the device node of a phone was made readable by `root` alone and the cable was replugged. `adb devices` did not list the phone at all, in no state. `doctor` said "no device connected" and `list` "No device is ready". A server started after the change was not tried.

The host still tells what is there. Linux describes every USB device under `/sys/bus/usb/devices`, readable by any user, and the interface that `adb` talks to has the class `ff`, the subclass `42` and the protocol `01`.

## Options considered
1. **How to find such a device:** (a) the ADB interface in sysfs, then the access to its node; (b) a list of vendor ids, which is never complete; (c) a test that the `udev` rules exist, which says nothing about what they grant.
2. **Where it lives:** (a) a method of its own in `HostDiagnostics`; (b) inside `adb_devices()`, which would no longer be what the server says.
3. **Severity:** (a) a warning; (b) an error, although an emulator can still be used.

## Decision
`HostDiagnostics` also returns the devices of the USB of this host that the user may not open, found in sysfs, and `doctor` and `list` show them (options 1a, 2a and 3a).

**a. Detection.** A USB device with an interface `ff`/`42`/`01` whose node `/dev/bus/usb/BBB/DDD` exists and cannot be both read and written by the user. Its serial is the one of sysfs, which `adb` uses too, or `????????????` without one. Only files are read and the access is only asked about: nothing is opened for writing, and no root is needed. **This is a heuristic of Linux**, on its sysfs and its device nodes.

**b. Layout.** The new method of `HostDiagnostics` gives each device in the state `no USB access`. The reading of the files is in `transport/`, the rule beside the other Android modules.

**c. One line for a device.** What `adb` says wins for the same serial. A `no permissions` line of `adb` without a serial (`????????????`) is taken to be one of the devices found here, and gives way to it, one for one.

**d. `doctor`.** A `device` line, a warning: "`<serial>`: no USB access", with the advice of `no permissions`. It is made even when no adb server answers.

**e. `list`.** The device is one of those that are not ready, with the state `no USB access` and the same hint.

## Consequences
- **Amends ADR-0039:** decision a, since `HostDiagnostics` returns one fact more, and decision c, since a `device` line can now come from the host and not from the server.
- **Amends ADR-0042:** decision a, since `list` also shows a device that the server does not know.
- Nothing is checked without `/sys` or the nodes of `/dev/bus/usb`, as in some containers, nor over network adb: a device connected over the network is not on USB, and with a server on another host the USB of this one is not the one in use. Nothing is said in those cases.
- A server that runs as another user can hide the problem: it lists the device, its line wins, and a server that this user starts later could not open it.
- How a server started after the change words such a device (`????????????`) was not tried: Bombarda and its checks never restart the adb server. Rule c is covered by tests with scripted answers.
- Fastboot (`ff`/`42`/`03`) and a phone with USB debugging off have no ADB interface and are not reported.
- `run` says nothing about such a device: with no ready one it starts an emulator.
