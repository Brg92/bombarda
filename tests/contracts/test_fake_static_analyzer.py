# SPDX-License-Identifier: Apache-2.0
"""The fake analyzer honors the contract of `StaticAnalyzer`."""

from pathlib import Path

import pytest

from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.artifact import AppArtifact
from bombarda.domain.identity import PackageName
from bombarda.domain.ui_stack import UiStack
from tests.contracts.static_analyzer import StaticAnalyzerContract, StaticAnalyzerHarness
from tests.fakes.device import write_package
from tests.fakes.static_analyzer import FakeStaticAnalyzer


class FakeStaticAnalyzerHarness(StaticAnalyzerHarness):
    def __init__(self, directory: Path) -> None:
        self.app = PackageName("com.example.app")
        self.artifact = write_package(directory / "app.apk", self.app)
        broken = directory / "broken.apk"
        broken.write_bytes(b"\x00\xff")
        self.broken_artifact = AppArtifact(broken)
        metadata = AppMetadata(
            package=self.app,
            version_name="1.0",
            version_code=1,
            target_api_level=36,
            debuggable=True,
            entry_points=(),
            permissions=(),
            ui_stacks=frozenset({UiStack.VIEWS}),
            native_libraries=(),
            namespaces=("com.example.app",),
        )
        self.analyzer = FakeStaticAnalyzer({self.artifact: metadata})


class TestFakeStaticAnalyzer(StaticAnalyzerContract):
    @pytest.fixture
    def harness(self, tmp_path: Path) -> StaticAnalyzerHarness:
        return FakeStaticAnalyzerHarness(tmp_path)
