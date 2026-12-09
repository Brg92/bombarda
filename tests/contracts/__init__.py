# SPDX-License-Identifier: Apache-2.0
"""One contract test suite per port (ADR-0003, ADR-0019).

A suite is a class that asks for a `harness` fixture: the implementation under test plus the few
things only its platform can do, such as provoking a crash. To run a suite against an
implementation, subclass it in a `test_*.py` module and provide that fixture.
"""

import pytest

# The suites live outside `test_*.py` modules: without this their failed asserts show no values.
pytest.register_assert_rewrite(
    "tests.contracts.crash_sentinel",
    "tests.contracts.device_driver",
    "tests.contracts.static_analyzer",
)
