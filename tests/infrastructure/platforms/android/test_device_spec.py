# SPDX-License-Identifier: Apache-2.0
import pytest

from bombarda.domain.errors import InstallFailed
from bombarda.infrastructure.platforms.android.device_spec import (
    DeviceSpec,
    parse_device_spec,
    property_density,
)

PROPERTIES = {
    "ro.build.version.sdk": "36",
    "ro.build.version.codename": "REL",
    "ro.product.cpu.abilist": "x86_64,arm64-v8a",
    "ro.sf.lcd_density": "420",
}


def config(qualifiers: str, abi: str = "x86_64,arm64-v8a") -> str:
    return f"config: {qualifiers}\nabi: {abi}\n"


def spec(configuration: str, wm_density: str = "", **changed: str) -> DeviceSpec:
    properties = PROPERTIES | {name.replace("__", "."): value for name, value in changed.items()}
    return parse_device_spec(properties, configuration, wm_density)


def test_puts_the_spec_together() -> None:
    read = spec(config("mcc310-mnc260-en-rUS-ldltr-sw411dp-w411dp-v36"))

    assert read == DeviceSpec(36, ("x86_64", "arm64-v8a"), 420, frozenset({"en"}))


@pytest.mark.parametrize(
    ("sdk", "configuration", "abis"),
    [
        (  # `am get-config` of an Android 16 emulator
            36,
            "config: mcc310-mnc260-en-rUS-ldltr-sw411dp-w411dp-h914dp-normal-long-notround-"
            "nowidecg-lowdr-port-notnight-420dpi-finger-keysexposed-qwerty-navhidden-nonav-"
            "2400x1080-v36\nabi: x86_64,arm64-v8a\n",
            ("x86_64", "arm64-v8a"),
        ),
        (  # and of an Android 10 one
            29,
            "config: mcc310-mnc260-en-rUS-ldltr-sw411dp-w411dp-h707dp-normal-long-notround-"
            "nowidecg-lowdr-port-notnight-420dpi-finger-keysexposed-qwerty-navexposed-dpad-"
            "1920x1080-v29\nabi: x86_64,x86\n",
            ("x86_64", "x86"),
        ),
    ],
)
def test_reads_what_devices_printed(sdk: int, configuration: str, abis: tuple[str, ...]) -> None:
    read = spec(configuration, ro__build__version__sdk=str(sdk))

    assert read == DeviceSpec(sdk, abis, 420, frozenset({"en"}))


@pytest.mark.parametrize(
    ("qualifiers", "languages"),
    [
        ("it-rIT,en-rUS-ldltr-sw411dp", {"it", "en"}),
        ("mcc222-mnc10-iw-rIL,in-rID-ldrtl", {"he", "id"}),
        ("b+sr+Latn+RS,es-r419-ldltr", {"sr", "es"}),
        ("fil-sw320dp", {"fil"}),
        ("de", {"de"}),
    ],
)
def test_reads_the_languages_of_the_configuration(qualifiers: str, languages: set[str]) -> None:
    assert spec(config(qualifiers)).languages == languages


@pytest.mark.parametrize("qualifiers", ["", "ldltr-sw411dp", "car-sw411dp", "mcc222-car"])
def test_takes_the_language_of_the_properties_without_one(qualifiers: str) -> None:
    read = spec(config(qualifiers), persist__sys__locale="it-IT-u-fw-mon")

    assert read.languages == {"it"}


@pytest.mark.parametrize(
    ("properties", "language"), [({"ro__product__locale": "fr-FR"}, "fr"), ({}, "en")]
)
def test_falls_back_to_the_locale_of_the_build_then_english(
    properties: dict[str, str], language: str
) -> None:
    assert spec("", **properties).languages == {language}


def test_without_an_abi_line_the_property_names_them() -> None:
    assert spec("config: en-rUS\n").abis == ("x86_64", "arm64-v8a")


def test_a_preview_counts_as_the_next_version() -> None:
    assert spec(config("en-rUS"), ro__build__version__codename="Baklava").sdk == 37


def test_the_density_can_come_from_the_window_manager() -> None:
    read = spec(
        config("en-rUS"),
        "Physical density: 440\nOverride density: 480\n",
        ro__sf__lcd_density="",
    )

    assert read.density == 440


@pytest.mark.parametrize(
    ("properties", "density"),
    [
        ({"ro.sf.lcd_density": "420"}, 420),
        ({"ro.sf.lcd_density": "", "qemu.sf.lcd_density": "160"}, 160),
        ({"ro.sf.lcd_density": "0"}, None),
        ({}, None),
    ],
)
def test_reads_the_density_of_the_properties(
    properties: dict[str, str], density: int | None
) -> None:
    assert property_density(properties) == density


@pytest.mark.parametrize(
    ("changed", "reason"),
    [
        ({"ro__build__version__sdk": ""}, "SDK version"),
        ({"ro__sf__lcd_density": ""}, "screen density"),
        ({"ro__product__cpu__abilist": ""}, "ABIs"),
    ],
)
def test_refuses_a_device_that_says_too_little(changed: dict[str, str], reason: str) -> None:
    with pytest.raises(InstallFailed, match=reason):
        spec("config: en-rUS\n", "", **changed)
