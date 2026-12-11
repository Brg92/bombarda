# SPDX-License-Identifier: Apache-2.0
"""The selection of splits, compared with what `bundletool extract-apks` took from the archives of
the test app (`scripts/build_install_app.py`), and on hand-made ones."""

import json
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from bombarda.domain.errors import InstallFailed
from bombarda.infrastructure.platforms.android.device_spec import DeviceSpec
from bombarda.infrastructure.platforms.android.selection import best_density, select_apks
from bombarda.infrastructure.platforms.android.toc import decode_toc, language_code
from tests.fakes import toc as pb

FIXTURES = Path(__file__).parent / "apks_fixtures"


def device(
    sdk: int = 34,
    abis: tuple[str, ...] = ("arm64-v8a",),
    dpi: int = 420,
    languages: tuple[str, ...] = ("it",),
) -> DeviceSpec:
    return DeviceSpec(sdk, abis, dpi, frozenset(languages))


def select(data: bytes, spec: DeviceSpec) -> list[str]:
    return sorted(select_apks(decode_toc(data), spec))


@pytest.mark.parametrize("name", ["default", "universal", "onedevice", "packs", "lowsdk"])
def test_takes_what_bundletool_takes(name: str) -> None:
    toc = decode_toc((FIXTURES / f"{name}.toc.pb").read_bytes())
    recorded: list[dict[str, Any]] = json.loads((FIXTURES / f"{name}.json").read_text("utf-8"))
    differences: list[object] = []
    for row in recorded:
        spec = row["spec"]
        asked = DeviceSpec(
            spec["sdkVersion"],
            tuple(spec["supportedAbis"]),
            spec["screenDensity"],
            frozenset(language_code(tag) for tag in spec["supportedLocales"]),
        )
        try:
            taken = sorted(PurePosixPath(path).name for path in select_apks(toc, asked))
        except InstallFailed:
            taken = None
        if taken != row["files"]:
            differences.append((spec, taken, row["files"]))

    assert len(recorded) == 360
    assert differences == []


def base(*apks: bytes) -> bytes:
    return pb.toc(pb.variant(pb.module("base", pb.split("m.apk", master=True), *apks)))


def by_abi(path: str, *values: str, alternatives: tuple[str, ...] = ()) -> bytes:
    return pb.split(path, aimed=pb.targeting(abi=pb.abi(*values, alternatives=alternatives)))


def test_takes_the_abi_the_device_prefers() -> None:
    data = base(
        by_abi("arm64.apk", "arm64-v8a", alternatives=("armeabi-v7a",)),
        by_abi("arm.apk", "armeabi-v7a", alternatives=("arm64-v8a",)),
    )

    assert select(data, device(abis=("arm64-v8a", "armeabi-v7a"))) == ["arm64.apk", "m.apk"]
    assert select(data, device(abis=("armeabi-v7a",))) == ["arm.apk", "m.apk"]


def test_refuses_a_device_no_abi_split_is_for() -> None:
    with pytest.raises(InstallFailed, match="no APK for its ABIs"):
        select(base(by_abi("arm.apk", "armeabi-v7a")), device(abis=("x86_64",)))


def test_takes_the_fallback_abi_when_no_other_fits() -> None:
    data = base(by_abi("other.apk", alternatives=("arm64-v8a",)))

    assert select(data, device(abis=("x86_64",))) == ["m.apk", "other.apk"]


def test_refuses_a_device_no_density_split_is_for() -> None:
    apk = pb.split("hdpi.apk", aimed=pb.targeting(density=pb.density(240, alternatives=[480])))

    with pytest.raises(InstallFailed, match="screen density"):
        select(base(apk), device(dpi=480))


def test_takes_every_language_split_that_fits() -> None:
    def tongue(path: str, aim: bytes) -> bytes:
        return pb.split(path, aimed=pb.targeting(language=aim))

    data = base(
        tongue("it.apk", pb.language("it", alternatives=["de"])),
        tongue("de.apk", pb.language("de", alternatives=["it"])),
        tongue("rest.apk", pb.language(alternatives=["it", "de"])),
    )

    assert select(data, device(languages=("it",))) == ["it.apk", "m.apk"]
    assert select(data, device(languages=("it", "de", "fr"))) == [
        "de.apk",
        "it.apk",
        "m.apk",
        "rest.apk",
    ]


def test_refuses_a_module_with_nothing_for_the_device() -> None:
    apk = pb.split("new.apk", aimed=pb.targeting(sdk=pb.sdk(35)))

    with pytest.raises(InstallFailed, match="the module base has no APK for it"):
        select(pb.toc(pb.variant(pb.module("base", apk))), device(sdk=34))


def test_installs_what_an_install_time_module_depends_on() -> None:
    def only(name: str) -> bytes:
        return pb.split(f"{name}.apk", master=True)

    data = pb.toc(
        pb.variant(
            pb.module("base", only("base")),
            pb.module("maps", only("maps"), dependencies=["geo"]),
            pb.module("geo", only("geo"), delivery=pb.ON_DEMAND, dependencies=["base"]),
            pb.module("later", only("later"), delivery=pb.ON_DEMAND),
            pb.module("soon", only("soon"), delivery=pb.FAST_FOLLOW),
        )
    )

    assert select(data, device()) == ["base.apk", "geo.apk", "maps.apk"]


def test_refuses_a_dependency_that_is_not_there() -> None:
    apk = pb.split("m.apk", master=True)
    data = pb.toc(pb.variant(pb.module("base", apk, dependencies=["geo"])))

    with pytest.raises(InstallFailed, match="lacks the module geo"):
        select(data, device())


def test_refuses_two_standalone_apks_for_one_device() -> None:
    data = pb.toc(pb.variant(pb.module("base", pb.standalone("a.apk"), pb.standalone("b.apk"))))

    with pytest.raises(InstallFailed, match="2 standalone APKs"):
        select(data, device())


def test_passes_over_a_variant_of_instant_apks() -> None:
    instant = pb.message(pb.field(2, "instant.apk"), pb.field(5, b""))
    data = pb.toc(
        pb.variant(pb.module("base", pb.split("m.apk", master=True)), number=0),
        pb.variant(pb.module("base", instant), number=1),
    )

    assert select(data, device()) == ["m.apk"]


def test_says_what_the_device_is_when_no_variant_fits() -> None:
    data = pb.toc(pb.variant(pb.module("base"), aimed={1: pb.sdk(35)}))

    with pytest.raises(InstallFailed, match=r"SDK 34, arm64-v8a, 420 dpi\): no variant"):
        select(data, device())


@pytest.mark.parametrize(
    ("dpi", "available", "best"),
    [
        (420, [160, 320, 480], 480),
        (440, [320, 480, 640], 480),
        (160, [320, 480], 320),
        (640, [320, 480], 480),
        (200, [160, 480], 160),
        (320, [160, 320], 320),
    ],
)
def test_picks_the_density_android_would(dpi: int, available: list[int], best: int) -> None:
    assert best_density(dpi, available) == best
