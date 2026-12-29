#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# The device tests of the nightly emulator job (ADR-0063). The emulator action runs it once the
# emulator has booted, with its serial in ANDROID_SERIAL. RESULTS names the directory for the
# output of the tests and the device log.
set -euo pipefail

: "${ANDROID_SERIAL:?no emulator serial}" "${RESULTS:?no results directory}"
mkdir -p "${RESULTS}"
# From here on a failure is one of the tests, and the emulator is not started a second time.
touch "${RESULTS}/tests-started"

adb devices
adb -s "${ANDROID_SERIAL}" logcat -v threadtime -b all > "${RESULTS}/logcat.txt" 2>&1 &
logcat=$!
trap 'kill "${logcat}" 2> /dev/null || true' EXIT

export BOMBARDA_TEST_DEVICE="${ANDROID_SERIAL}"
uv run --no-sync pytest \
  tests/e2e \
  tests/contracts/test_android_device_driver.py \
  tests/contracts/test_android_apks_install.py \
  tests/contracts/test_android_crash_sentinel.py \
  --no-cov -rA --durations=0 2>&1 | tee "${RESULTS}/pytest.txt"
