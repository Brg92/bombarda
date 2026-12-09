# SPDX-License-Identifier: Apache-2.0
"""A `StaticAnalyzer` that knows its apps in advance."""

from collections.abc import Mapping

from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.artifact import AppArtifact
from bombarda.domain.errors import AnalysisFailed
from bombarda.domain.ports import StaticAnalyzer


class FakeStaticAnalyzer(StaticAnalyzer):
    """Returns the metadata given for an artifact and fails on any other."""

    def __init__(self, known: Mapping[AppArtifact, AppMetadata]) -> None:
        self._known = dict(known)

    async def analyze(self, artifact: AppArtifact) -> AppMetadata:
        try:
            return self._known[artifact]
        except KeyError:
            raise AnalysisFailed(f"{artifact.base.name} cannot be analyzed") from None
