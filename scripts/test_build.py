"""Run: python -I scripts/test_build.py"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build as b  # noqa: E402


def test_outputs_are_valid_xml():
    for p in b.build():
        root = ET.parse(p).getroot()
        assert root.tag.endswith("svg"), p
        assert "http" not in p.read_text(encoding="utf8").replace("http://www.w3.org/2000/svg", ""), f"external ref in {p}"


def test_all_chars_in_subset():
    data = b.load()
    mono = data["hero"]["prompt"] + "$"
    for block in data["hero"]["blocks"]:
        mono += block.get("cmd", "") + "".join(block.get("lines", []))
    sans = data["hero"]["name"]
    for tile in data["tiles"]:
        mono += tile["kicker"].upper() + "".join(v + l for v, l in tile["metrics"])
        sans += tile["title"] + tile["desc"]
    mono += data["fun"]["title"].upper() + "".join(data["fun"]["lines"]) + "OFFLINE" + "".join(b.ACTIVITIES)
    assert not b.missing_chars(mono, b.MONO), b.missing_chars(mono, b.MONO)
    assert not b.missing_chars(sans, b.SANS), b.missing_chars(sans, b.SANS)


def test_lines_fit_width():
    data = b.load()
    for tile in data["tiles"]:
        for text, font, size, wght, sp, x, max_x in b.tile_lines(tile):
            w = b.text_width(text, font, size, wght, sp)
            assert x + w <= max_x, f"{tile['slug']}: {text!r} ends at {x + w:.0f} > {max_x}"
        x = 28
        for value, label in tile["metrics"]:
            x += max(b.text_width(value, b.MONO, 22, 500), b.text_width(label, b.MONO, 11, 500)) + 30
        assert x - 30 <= b.TILE_W - 28, f"{tile['slug']} metrics overflow"
    for text, font, size, wght, sp, x, max_x in b.fun_lines(data["fun"]):
        w = b.text_width(text, font, size, wght, sp)
        assert x + w <= max_x, f"fun: {text!r} ends at {x + w:.0f} > {max_x}"
    _, lines = b.hero_svg(data["hero"])
    for text, font, size, wght, sp, x, max_x in lines:
        w = b.text_width(text, font, size, wght, sp)
        assert x + w <= max_x, f"hero: {text!r} ends at {x + w:.0f} > {max_x}"


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("PASS", name)
            except AssertionError as e:
                fails += 1
                print("FAIL", name, "-", e)
    sys.exit(1 if fails else 0)
