# SPDX-License-Identifier: Apache-2.0
"""The static analyzer of Android, with a fake `aapt2` (ADR-0047)."""

import logging
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from bombarda.domain.app_metadata import AppMetadata, EntryPoint
from bombarda.domain.artifact import AppArtifact
from bombarda.domain.errors import AnalysisFailed, PortError
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import ComponentKind, ComponentName
from bombarda.domain.ui_stack import UiStack
from bombarda.infrastructure.platforms.android import static_mapper
from bombarda.infrastructure.platforms.android.stacks import StackSignals
from bombarda.infrastructure.platforms.android.static_mapper import (
    AnalysisLimits,
    AndroidStaticAnalyzer,
)
from tests.fakes.apk import FakeAapt2Dumper, write_app
from tests.infrastructure.platforms.android.dex_writer import write_dex

OUTPUTS = Path(__file__).parent / "aapt2_outputs"
INSTALL_APP = Path(__file__).parents[4] / "fixtures" / "install-app" / "dist" / "app.apk"
WEBVIEW = write_dex([b"Landroid/webkit/WebView;", b"V"])
REACT = write_dex([b"Lcom/facebook/react/ReactActivity;"])

pytestmark = pytest.mark.asyncio


def output(name: str) -> str:
    return (OUTPUTS / f"{name}.txt").read_text(encoding="utf-8")


def analyzer(
    dumper: FakeAapt2Dumper | None = None, limits: AnalysisLimits | None = None
) -> AndroidStaticAnalyzer:
    return AndroidStaticAnalyzer(dumper or FakeAapt2Dumper(), lambda: "/sdk/aapt2", limits)


def minimal(
    package: str = "com.example.app", split: str | None = None, body: str | None = None
) -> str:
    """A manifest as `aapt2` prints it, with one activity unless `body` says otherwise."""
    android = "http://schemas.android.com/apk/res/android"
    lines = [
        f"N: android={android} (line=1)",
        "  E: manifest (line=1)",
        f"    A: {android}:versionCode(0x0101021b)=1",
        f'    A: package="{package}" (Raw: "{package}")',
    ]
    if split is not None:
        lines.append(f'    A: split="{split}" (Raw: "{split}")')
    lines.append("      E: application (line=2)")
    activity = f'          E: activity (line=3)\n            A: {android}:name(0x01010003)=".Main"'
    if body != "":
        lines.append(activity if body is None else body)
    return "\n".join(lines) + "\n"


async def test_describes_the_install_test_app() -> None:
    dumper = FakeAapt2Dumper({INSTALL_APP: output("universal")})

    metadata = await analyzer(dumper).analyze(AppArtifact(INSTALL_APP))

    app = PackageName("dev.bombarda.testapp")
    assert metadata == AppMetadata(
        package=app,
        version_name="1.0",
        version_code=1,
        target_api_level=36,
        debuggable=False,
        entry_points=(
            EntryPoint(
                ComponentName(app, "dev.bombarda.testapp.MainActivity", ComponentKind.ACTIVITY),
                exported=True,
                actions=("android.intent.action.MAIN",),
            ),
        ),
        permissions=(),
        ui_stacks=frozenset({UiStack.VIEWS}),
        native_libraries=("libbase.so", "libfeature.so"),
        namespaces=("dev.bombarda.testapp",),
    )
    assert dumper.calls == [("xmltree", "app.apk")]  # no reference to resolve


async def test_joins_the_components_of_a_feature_split(tmp_path: Path) -> None:
    base = write_app(
        tmp_path / "base.apk",
        output("mapper-components"),
        output("mapper-components-resources"),
        {"classes.dex": WEBVIEW, "lib/arm64-v8a/libmapper.so": b""},
    )
    feature = write_app(tmp_path / "feature.apk", output("mapper-feature"))
    abi = write_app(
        tmp_path / "abi.apk",
        minimal("com.example.mapper", "config.x86_64", body=""),
        files={"lib/x86_64/libmapper.so": b"", "lib/x86_64/libextra.so": b""},
    )
    dumper = FakeAapt2Dumper()

    metadata = await analyzer(dumper).analyze(AppArtifact(base, (feature, abi)))

    assert metadata.package == PackageName("com.example.mapper")
    assert metadata.version_name == "2.1"
    assert metadata.version_code == 42
    assert metadata.target_api_level == 30
    assert metadata.debuggable is True
    names = [e.component.class_name for e in metadata.entry_points]
    assert names == sorted(names)
    assert "com.example.feature.FeatureActivity" in names
    assert len(names) == 11
    assert metadata.permissions == (
        "android.permission.CAMERA",
        "android.permission.INTERNET",
        "android.permission.READ_CONTACTS",
        "android.permission.VIBRATE",
    )
    assert metadata.native_libraries == ("libextra.so", "libmapper.so")
    assert metadata.namespaces == ("com.example.code", "com.example.mapper")
    assert metadata.ui_stacks == {UiStack.VIEWS, UiStack.WEBVIEW}
    assert metadata.declared_destinations == ()
    assert ("resources", "base.apk") in dumper.calls
    assert ("resources", "feature.apk") not in dumper.calls


async def test_reads_every_dex_of_every_file(tmp_path: Path) -> None:
    base = write_app(
        tmp_path / "base.apk",
        minimal(),
        files={
            "classes.dex": WEBVIEW,
            "classes2.dex": REACT,
            "lib/arm64-v8a/libflutter.so": b"",
            "assets/classes3.dex": b"not read",
        },
    )

    metadata = await analyzer().analyze(AppArtifact(base))

    assert metadata.ui_stacks == {UiStack.FLUTTER, UiStack.REACT_NATIVE, UiStack.WEBVIEW}


async def test_logs_the_values_it_could_not_resolve(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    base = write_app(tmp_path / "base.apk", output("mapper-components"), "Binary APK\n")

    with caplog.at_level(logging.WARNING):
        metadata = await analyzer().analyze(AppArtifact(base))

    assert metadata.version_name is None
    assert "versionName=@0x7f020001" in caplog.text


@pytest.mark.parametrize(
    ("limits", "message"),
    [
        (AnalysisLimits(dex_bytes=100), "larger than 100 bytes"),
        (AnalysisLimits(dex_strings=1), "more than 1"),
        (AnalysisLimits(read_bytes=100), "the artifact read limit is reached"),
    ],
)
async def test_skips_the_dex_signals_beyond_the_limits(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, limits: AnalysisLimits, message: str
) -> None:
    base = write_app(tmp_path / "base.apk", minimal(), files={"classes.dex": WEBVIEW})

    with caplog.at_level(logging.WARNING):
        metadata = await analyzer(limits=limits).analyze(AppArtifact(base))

    assert metadata.ui_stacks == {UiStack.VIEWS}
    assert message in caplog.text


async def test_the_read_limit_counts_the_bytes_read(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    files = {"classes.dex": WEBVIEW, "classes2.dex": REACT, "classes3.dex": REACT}
    base = write_app(tmp_path / "base.apk", minimal(), files=files)
    limits = AnalysisLimits(read_bytes=len(WEBVIEW) + 10)

    with caplog.at_level(logging.WARNING):
        metadata = await analyzer(limits=limits).analyze(AppArtifact(base))

    assert metadata.ui_stacks == {UiStack.VIEWS, UiStack.WEBVIEW}
    assert caplog.text.count("read limit") == 2


def _corrupted_dex(directory: Path) -> Path:
    path = directory / "c.apk"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("AndroidManifest.xml", minimal())
        archive.writestr("classes.dex", WEBVIEW)
    data = path.read_bytes()
    marker = data.index(b"Landroid/webkit")
    path.write_bytes(data[:marker] + b"X" + data[marker + 1 :])
    return path


_BROKEN: list[tuple[Callable[[Path], Path], str]] = [
    (lambda d: d / "missing.apk", "missing.apk: no such file"),
    (lambda d: _bytes(d / "junk.apk", b"\x00\xff"), "junk.apk is not an APK"),
    (lambda d: _zip(d / "empty.apk", {"classes.dex": b""}), "it has no AndroidManifest.xml"),
    (lambda d: _zip(d / "app.apks", {"toc.pb": b""}), "set of APKs (.apks)"),
    (lambda d: write_app(d / "bad.apk", "nonsense"), "the manifest of bad.apk cannot be read"),
    (lambda d: write_app(d / "bad.apk", minimal(package="x")), "bad.apk cannot be read"),
    (
        lambda d: write_app(d / "s.apk", minimal(split="config.it")),
        "s.apk is the split 'config.it'",
    ),
    (
        lambda d: write_app(d / "d.apk", minimal(), files={"classes.dex": b"dex\n035\0"}),
        "classes.dex of d.apk is not a valid DEX file",
    ),
    (_corrupted_dex, "c.apk cannot be analyzed: classes.dex cannot be read"),
]


@pytest.mark.parametrize(("make", "message"), _BROKEN)
async def test_fails_on_files_it_cannot_analyze(
    tmp_path: Path, make: Callable[[Path], Path], message: str
) -> None:
    path = make(tmp_path)

    with pytest.raises(AnalysisFailed, match=_escaped(message)):
        await analyzer().analyze(AppArtifact(path))


def _escaped(text: str) -> str:
    return "".join("\\" + c if c in ".()[]*+?" else c for c in text)


def _bytes(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


def _zip(path: Path, files: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return path


@pytest.mark.parametrize(
    ("split", "message"),
    [
        (minimal("com.example.other", "feature"), "belongs to com.example.other"),
        (minimal(), "a second base APK"),
    ],
)
async def test_refuses_a_set_that_is_not_one_app(tmp_path: Path, split: str, message: str) -> None:
    base = write_app(tmp_path / "base.apk", minimal())
    other = write_app(tmp_path / "s.apk", split)

    with pytest.raises(AnalysisFailed, match=message):
        await analyzer().analyze(AppArtifact(base, (other,)))


def _activities(*exported: str | None) -> str:
    android = "http://schemas.android.com/apk/res/android"
    lines: list[str] = []
    for value in exported:
        lines.append("          E: activity (line=3)")
        lines.append(f'            A: {android}:name(0x01010003)=".Main"')
        if value is not None:
            lines.append(f"            A: {android}:exported(0x01010010)={value}")
    return "\n".join(lines)


async def test_keeps_one_component_declared_again_by_a_feature_split(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    base = write_app(tmp_path / "base.apk", minimal())
    feature = write_app(tmp_path / "feature.apk", minimal(split="feature"))

    with caplog.at_level(logging.WARNING):
        metadata = await analyzer().analyze(AppArtifact(base, (feature,)))

    assert len(metadata.entry_points) == 1
    assert caplog.text == ""


async def test_keeps_the_first_of_two_declarations_that_differ(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    base = write_app(tmp_path / "base.apk", minimal(body=_activities("true", "false")))
    feature = write_app(tmp_path / "feature.apk", minimal(split="f", body=_activities(None)))

    with caplog.at_level(logging.WARNING):
        metadata = await analyzer().analyze(AppArtifact(base, (feature,)))

    (main,) = metadata.entry_points
    assert main.exported is True
    assert "com.example.app.Main is declared differently in base.apk and base.apk" in caplog.text
    assert "in base.apk and feature.apk: the first is kept" in caplog.text


async def test_refuses_more_entries_than_the_limit(tmp_path: Path) -> None:
    base = write_app(tmp_path / "base.apk", minimal(), files={"a": b"", "b": b""})

    with pytest.raises(AnalysisFailed, match="3 entries, more than 2"):
        await analyzer(limits=AnalysisLimits(entries=2)).analyze(AppArtifact(base))


async def test_names_the_build_tools_when_aapt2_is_missing(tmp_path: Path) -> None:
    base = write_app(tmp_path / "base.apk", minimal())

    with pytest.raises(AnalysisFailed, match=r"build-tools.*bombarda doctor"):
        await AndroidStaticAnalyzer(FakeAapt2Dumper(), lambda: None).analyze(AppArtifact(base))


async def test_fails_when_aapt2_fails(tmp_path: Path) -> None:
    base = write_app(tmp_path / "base.apk", minimal())
    dumper = FakeAapt2Dumper(failure=PortError("aapt2 could not read base.apk:\nbroken"))

    with pytest.raises(AnalysisFailed, match=r"base\.apk:\\nbroken"):
        await analyzer(dumper).analyze(AppArtifact(base))


async def test_fails_when_the_resources_cannot_be_dumped(tmp_path: Path) -> None:
    base = write_app(tmp_path / "base.apk", output("mapper-components"))  # no resource table

    with pytest.raises(AnalysisFailed, match="no resource table"):
        await analyzer().analyze(AppArtifact(base))


async def test_escapes_a_file_name_over_several_lines(tmp_path: Path) -> None:
    with pytest.raises(AnalysisFailed, match=r"bad\\nname\.apk: no such file"):
        await analyzer().analyze(AppArtifact(tmp_path / "bad\nname.apk"))


def _no_stack(signals: StackSignals) -> frozenset[UiStack]:
    return frozenset()


async def test_a_broken_invariant_fails_the_analysis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = write_app(tmp_path / "base.apk", minimal())
    monkeypatch.setattr(static_mapper, "detect_stacks", _no_stack)

    with pytest.raises(AnalysisFailed, match=r"base\.apk cannot be analyzed: an app has at least"):
        await analyzer().analyze(AppArtifact(base))
