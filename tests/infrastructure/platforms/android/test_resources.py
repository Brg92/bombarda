# SPDX-License-Identifier: Apache-2.0
"""The default values of resources, from `aapt2 dump resources` (aapt2 2.20)."""

from pathlib import Path

from bombarda.infrastructure.platforms.android.resources import default_values

OUTPUTS = Path(__file__).parent / "aapt2_outputs"


def test_reads_the_recorded_resources() -> None:
    text = (OUTPUTS / "mapper-components-resources.txt").read_text(encoding="utf-8")

    assert default_values(text) == {
        0x7F010000: "true",
        0x7F020000: "m.example.com",
        0x7F020001: "2.1",
    }


def test_keeps_the_default_configuration_and_values_on_one_line() -> None:
    text = (
        "Binary APK\n"
        "Package name=com.example id=7f\n"
        "  type string id=02 entryCount=3\n"
        "    resource 0x7f020000 string/hint\n"
        '      (de) "Hier"\n'
        '      () "Here"\n'
        "    resource 0x7f020001 string/split\n"
        '      () "two\n'
        'lines"\n'
        "    resource 0x7f030000 xml/splits0\n"
        "      () (file) res/xml/splits0.xml type=XML\n"
        "    resource 0x7f040000 integer/count\n"
        "      () 12\n"
        '      () "again"\n'
    )

    assert default_values(text) == {0x7F020000: "Here", 0x7F040000: "12"}
