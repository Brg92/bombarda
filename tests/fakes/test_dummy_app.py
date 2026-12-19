# SPDX-License-Identifier: Apache-2.0
"""The hand-built metadata of the dummy app agrees with what the static mapper reads from it.

`tests/fakes/dummy_app.py` is written by hand; the recorded `aapt2` output (2.20, build-tools
36.1.0) of `fixtures/dummy-app/dist/dummy.apk` is read by the real static mapper. No `aapt2` and no
device are needed.
"""

from pathlib import Path

import pytest

from bombarda.domain.app_metadata import AppMetadata, EntryPoint
from bombarda.domain.artifact import AppArtifact
from bombarda.infrastructure.platforms.android.static_mapper import AndroidStaticAnalyzer
from tests.fakes.dummy_app import DUMMY_APP

ROOT = Path(__file__).parents[2]
OUTPUTS = ROOT / "tests" / "infrastructure" / "platforms" / "android" / "aapt2_outputs"
APK = ROOT / "fixtures" / "dummy-app" / "dist" / "dummy.apk"

pytestmark = pytest.mark.asyncio


class RecordedDumper:
    """`aapt2` for the dummy app: the two recorded outputs, whatever the path."""

    def dump_manifest(self, aapt2: str, apk: Path) -> str:
        return (OUTPUTS / "dummy-app.txt").read_text(encoding="utf-8")

    def dump_resources(self, aapt2: str, apk: Path) -> str:
        return (OUTPUTS / "dummy-app-resources.txt").read_text(encoding="utf-8")


def by_component(metadata: AppMetadata) -> dict[str, EntryPoint]:
    return {entry.component.class_name: entry for entry in metadata.entry_points}


async def test_the_hand_built_metadata_matches_the_recorded_aapt2_output() -> None:
    analyzer = AndroidStaticAnalyzer(RecordedDumper(), lambda: "/sdk/aapt2")

    mapped = await analyzer.analyze(AppArtifact(APK))

    assert mapped.package == DUMMY_APP.package
    assert by_component(mapped) == by_component(DUMMY_APP)
