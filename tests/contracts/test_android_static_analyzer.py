# SPDX-License-Identifier: Apache-2.0
"""The Android analyzer honors the contract of `StaticAnalyzer`.

CI has no `aapt2`, so the analyzer reads the recorded output of `aapt2` 2.20 for the install test
app. With `BOMBARDA_TEST_AAPT2=1` the same contract runs once more with the `aapt2` of this host.
"""

import os
from pathlib import Path

import pytest

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.identity import PackageName
from bombarda.infrastructure.platforms.android.sdk import find_aapt2
from bombarda.infrastructure.platforms.android.static_mapper import AndroidStaticAnalyzer
from bombarda.infrastructure.platforms.android.transport.aapt2 import Aapt2Transport
from tests.contracts.static_analyzer import StaticAnalyzerContract, StaticAnalyzerHarness
from tests.fakes.apk import FakeAapt2Dumper

_ROOT = Path(__file__).parents[2]
INSTALL_APP = _ROOT / "fixtures" / "install-app" / "dist" / "app.apk"
RECORDED = _ROOT / "tests" / "infrastructure" / "platforms" / "android" / "aapt2_outputs"


class AndroidStaticAnalyzerHarness(StaticAnalyzerHarness):
    def __init__(self, analyzer: AndroidStaticAnalyzer, directory: Path) -> None:
        self.analyzer = analyzer
        self.app = PackageName("dev.bombarda.testapp")
        self.artifact = AppArtifact(INSTALL_APP)
        broken = directory / "broken.apk"
        broken.write_bytes(b"\x00\xff")
        self.broken_artifact = AppArtifact(broken)


class TestAndroidStaticAnalyzer(StaticAnalyzerContract):
    @pytest.fixture
    def harness(self, tmp_path: Path) -> StaticAnalyzerHarness:
        recorded = (RECORDED / "universal.txt").read_text(encoding="utf-8")
        dumper = FakeAapt2Dumper({INSTALL_APP: recorded})
        return AndroidStaticAnalyzerHarness(
            AndroidStaticAnalyzer(dumper, lambda: "/sdk/aapt2"), tmp_path
        )


@pytest.mark.skipif(
    os.environ.get("BOMBARDA_TEST_AAPT2") != "1", reason="BOMBARDA_TEST_AAPT2 is not 1"
)
class TestAndroidStaticAnalyzerWithAapt2(StaticAnalyzerContract):
    @pytest.fixture
    def harness(self, tmp_path: Path) -> StaticAnalyzerHarness:
        if find_aapt2() is None:
            pytest.fail("BOMBARDA_TEST_AAPT2 is 1 but no aapt2 was found")
        return AndroidStaticAnalyzerHarness(AndroidStaticAnalyzer(Aapt2Transport()), tmp_path)
