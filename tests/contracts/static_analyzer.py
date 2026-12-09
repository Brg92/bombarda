# SPDX-License-Identifier: Apache-2.0
"""The contract of `StaticAnalyzer`."""

from abc import ABC, abstractmethod
from pathlib import Path

import pytest

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.errors import AnalysisFailed
from bombarda.domain.identity import PackageName
from bombarda.domain.ports import StaticAnalyzer


class StaticAnalyzerHarness(ABC):
    """An analyzer and an artifact it can read."""

    analyzer: StaticAnalyzer
    app: PackageName
    artifact: AppArtifact  # of `app`
    broken_artifact: AppArtifact  # files that are not a package


@pytest.mark.asyncio
class StaticAnalyzerContract(ABC):
    @pytest.fixture
    @abstractmethod
    def harness(self, tmp_path: Path) -> StaticAnalyzerHarness: ...

    async def test_describes_the_app_of_the_artifact(self, harness: StaticAnalyzerHarness) -> None:
        metadata = await harness.analyzer.analyze(harness.artifact)

        assert metadata.package == harness.app

    async def test_gives_the_same_answer_every_time(self, harness: StaticAnalyzerHarness) -> None:
        first = await harness.analyzer.analyze(harness.artifact)

        assert await harness.analyzer.analyze(harness.artifact) == first

    async def test_fails_on_files_that_are_not_a_package(
        self, harness: StaticAnalyzerHarness
    ) -> None:
        with pytest.raises(AnalysisFailed):
            await harness.analyzer.analyze(harness.broken_artifact)

    async def test_fails_on_files_that_do_not_exist(
        self, harness: StaticAnalyzerHarness, tmp_path: Path
    ) -> None:
        with pytest.raises(AnalysisFailed):
            await harness.analyzer.analyze(AppArtifact(tmp_path / "missing.apk"))
