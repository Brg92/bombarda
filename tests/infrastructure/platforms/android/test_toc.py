# SPDX-License-Identifier: Apache-2.0
"""Reading `toc.pb`: hand-made messages, and the ones bundletool wrote for the test app."""

from pathlib import Path

import pytest

from bombarda.domain.errors import InstallFailed
from bombarda.infrastructure.platforms.android.toc import (
    ApkKind,
    Dimension,
    decode_toc,
    language_code,
)
from tests.fakes import toc as pb

FIXTURES = Path(__file__).parent / "apks_fixtures"


def one_module(*apks: bytes) -> bytes:
    return pb.toc(pb.variant(pb.module("base", *apks)))


def aimed(targeting: bytes) -> bytes:
    return one_module(pb.split("splits/base-x.apk", aimed=targeting))


def test_reads_a_variant_with_its_targeting() -> None:
    apk = pb.split(
        "splits/base-xxhdpi.apk",
        aimed=pb.targeting(density=pb.density(480, alternatives=[160, 280])),
    )
    data = pb.toc(
        pb.variant(pb.module("base", apk), number=2, aimed={1: pb.sdk(31, alternatives=[24])})
    )

    (variant,) = decode_toc(data).variants

    assert variant.number == 2
    assert variant.targeting.sdk == Dimension(frozenset({31}), frozenset({24}))
    (read,) = variant.modules[0].apks
    assert (read.path, read.kind, read.master) == ("splits/base-xxhdpi.apk", ApkKind.SPLIT, False)
    assert read.targeting.density == Dimension(frozenset({480}), frozenset({160, 280}))
    assert not read.targeting.abi


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (aimed(pb.field(6, pb.field(1, pb.field(1, 9)))), "texture compression format"),
        (aimed(pb.field(7, pb.field(1, b"x"))), "multiple ABIs"),
        (aimed(pb.field(8, pb.field(1, b"x"))), "sanitizer"),
        (aimed(pb.field(9, pb.field(3, b""))), "device tier"),
        (aimed(pb.field(10, pb.field(1, "latam"))), "country set"),
        (aimed(pb.field(11, pb.field(1, "high"))), "device group"),
        (aimed(pb.field(12, 1)), "unknown dimension .field 12 of ApkTargeting"),
        (aimed(pb.targeting(abi=pb.field(3, b"x"))), "field 3 of AbiTargeting"),
        (aimed(pb.targeting(abi=pb.field(1, pb.field(2, 1)))), "field 2 of Abi"),
        (aimed(pb.targeting(sdk=pb.field(1, pb.field(2, "r")))), "field 2 of SdkVersion"),
        (aimed(pb.targeting(abi=pb.field(1, pb.field(1, 99)))), "unknown ABI"),
        (aimed(pb.targeting(density=pb.field(1, pb.field(1, 1)))), "screen density"),
        (pb.toc(pb.variant(aimed={4: pb.field(1, b"x")})), "multiple ABIs"),
        (pb.toc(pb.variant(aimed={5: pb.field(1, b"x")})), "texture compression format"),
        (pb.toc(pb.variant(aimed={6: pb.field(1, 1)})), "SDK runtime"),
        (pb.toc(pb.variant(aimed={7: pb.field(1, 1)})), "field 7 of VariantTargeting"),
        (
            pb.toc(pb.variant(pb.module("maps", condition=pb.field(2, pb.field(1, "nfc"))))),
            "delivered on a condition",
        ),
        (pb.toc(pb.variant(pb.module("maps", delivery=None))), "how maps is delivered"),
        (
            pb.toc(asset_packs=[pb.asset_pack("art", aimed=pb.field(1, pb.field(1, "it")))]),
            "asset pack art is targeted",
        ),
        (
            pb.toc(asset_packs=[pb.asset_pack("art", pb.asset_slice("a.apk", master=False))]),
            "asset pack art is targeted",
        ),
        (
            pb.toc(
                asset_packs=[
                    pb.asset_pack(
                        "art",
                        pb.asset_slice("a.apk", aimed=pb.targeting(language=pb.language("it"))),
                    )
                ]
            ),
            "asset pack art is targeted",
        ),
        (one_module(pb.field(2, "system.apk") + pb.field(6, b"")), "system image"),
        (one_module(pb.field(2, "new.apk") + pb.field(11, b"")), "unknown kind"),
        (b"\x0a\x05abc", "damaged"),
        (pb.field(1, 7), "damaged"),
        (pb.toc(pb.field(3, b"x")), "damaged"),
        (one_module(pb.field(2, b"\xff.apk")), "damaged"),
    ],
)
def test_refuses_what_it_cannot_select_from(data: bytes, reason: str) -> None:
    with pytest.raises(InstallFailed, match=reason):
        decode_toc(data)


def test_an_empty_targeting_says_nothing() -> None:
    data = aimed(pb.message(pb.field(6, b""), pb.field(12, b"")))

    assert decode_toc(data).variants[0].modules[0].apks[0].path == "splits/base-x.apk"


def test_ignores_what_does_not_narrow_the_choice() -> None:
    data = pb.message(
        pb.field(1, pb.variant(pb.module("base"))), pb.field(4, "dev.bombarda.testapp"),
        pb.field(40, "new"),
    )  # fmt: skip

    assert decode_toc(data).variants[0].modules[0].name == "base"


def test_instant_apks_are_marked() -> None:
    apk = pb.message(pb.field(2, "instant/base.apk"), pb.field(5, b""))

    assert decode_toc(one_module(apk)).variants[0].modules[0].apks[0].kind is ApkKind.INSTANT


@pytest.mark.parametrize(
    ("tag", "code"),
    [("it-IT", "it"), ("iw", "he"), ("in-ID", "id"), ("ji", "yi"), ("pt_BR", "pt"), ("FIL", "fil")],
)
def test_languages_are_written_in_one_way(tag: str, code: str) -> None:
    assert language_code(tag) == code


@pytest.mark.parametrize(
    ("name", "reason"),
    [("textures", "texture compression format"), ("conditional", "camera is delivered on a")],
)
def test_refuses_the_archives_of_the_test_app_that_target_more(name: str, reason: str) -> None:
    with pytest.raises(InstallFailed, match=reason):
        decode_toc((FIXTURES / f"{name}.toc.pb").read_bytes())
