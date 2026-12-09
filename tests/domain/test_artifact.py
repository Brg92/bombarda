# SPDX-License-Identifier: Apache-2.0
"""AppArtifact."""

from pathlib import Path

from bombarda.domain.artifact import AppArtifact


def test_an_artifact_is_a_single_package_by_default() -> None:
    assert AppArtifact(Path("app.apk")).splits == ()


def test_an_artifact_names_files_without_opening_them() -> None:
    base = Path("does/not/exist/base.apk")
    splits = (Path("does/not/exist/split_config.x86_64.apk"),)

    artifact = AppArtifact(base, splits)

    assert (artifact.base, artifact.splits) == (base, splits)
