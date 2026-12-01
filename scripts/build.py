"""Generate the profile SVGs (hero + project tiles) from data.json.

Fonts come from the portfolio (Instrument Sans, JetBrains Mono), are subset to
the characters each SVG uses and embedded as base64, because GitHub serves
README images through a proxy that blocks external requests.

Usage: python -I scripts/build.py
"""
from __future__ import annotations

import base64
import io
import json
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "scripts" / "fonts"
ASSETS = ROOT / "assets"

SANS = FONTS / "InstrumentSans-latin.woff2"
MONO = FONTS / "JetBrainsMono500-latin.woff2"

BG, CARD, FG, DIM, FAINT, LINE, ACCENT = "#000", "#0a0a0a", "#ededed", "#8a8a8a", "#6e6e6e", "#1e1e1e", "#ff3b2f"

TILE_W, TILE_H = 423, 178
SHOT_W, SHOT_H = TILE_W - 14, 186  # screenshot band on top of each tile
HERO_W = 846


# ---------- fonts ----------

@lru_cache(maxsize=None)
def _static(path: Path, wght: int) -> TTFont:
    font = TTFont(path)
    return instancer.instantiateVariableFont(font, {"wght": wght})


def text_width(text: str, path: Path, size: float, wght: int = 400, spacing: float = 0) -> float:
    """Advance width of `text` in px, so layout and tests can check overflow."""
    font = _static(path, wght)
    cmap, hmtx = font.getBestCmap(), font["hmtx"]
    upm = font["head"].unitsPerEm
    total = 0
    for ch in text:
        glyph = cmap.get(ord(ch))
        if glyph is None:
            raise ValueError(f"glyph {ch!r} missing in {path.name}")
        total += hmtx[glyph][0]
    return total * size / upm + spacing * len(text)


def missing_chars(text: str, path: Path) -> set[str]:
    cmap = TTFont(path).getBestCmap()
    return {c for c in set(text) if ord(c) not in cmap and not c.isspace()}


def font_face(family: str, path: Path, chars: str) -> str:
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = ["kern", "liga"]
    font = TTFont(path)
    sub = subset.Subsetter(opts)
    sub.populate(text=chars + " ")
    sub.subset(font)
    buf = io.BytesIO()
    font.flavor = "woff2"
    font.save(buf)
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"@font-face{{font-family:{family};font-weight:100 900;src:url(data:font/woff2;base64,{b64}) format('woff2')}}"


def fonts_css(sans_chars: str, mono_chars: str) -> str:
    return font_face("S", SANS, sans_chars) + font_face("M", MONO, mono_chars)


def t(x, y, text, cls, extra=""):
    return f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}"{extra}>{escape(text)}</text>'


def svg_doc(w, h, label, css, body) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-label="{escape(label, {chr(34): "&quot;"})}"><title>{escape(label)}</title>'
        f"<style>{css}</style>{body}</svg>"
    )


# ---------- tiles ----------

def arrow(x, y):
    return (f'<path d="M{x} {y + 10}L{x + 10} {y}M{x + 3} {y}H{x + 10}V{y + 7}" '
            f'stroke="{FAINT}" stroke-width="1.5" fill="none" stroke-linecap="round"/>')


def offline_pill(right, top):
    """Same 'offline' pill as the portfolio: red dot + muted uppercase label."""
    w = text_width("OFFLINE", MONO, 10, 500, 0.8) + 30
    x = right - w
    return (f'<rect x="{x:.1f}" y="{top}" width="{w:.1f}" height="20" rx="10" fill="none" stroke="{LINE}"/>'
            f'<circle cx="{x + 12:.1f}" cy="{top + 10}" r="2.5" fill="{ACCENT}"/>'
            + t(x + 20, top + 14, "OFFLINE", "k", ' style="font-size:10px;letter-spacing:.8px"'))


def shot_data_uri(rel: str, dim: bool = False) -> str:
    """Crop the screenshot's top to the band ratio, 2x for retina, as a WebP data URI."""
    img = Image.open(ROOT / "scripts" / rel).convert("RGB")
    img = ImageOps.fit(img, (SHOT_W * 2, SHOT_H * 2), Image.LANCZOS, centering=(0.5, 0.0))
    if dim:
        img = ImageOps.grayscale(img).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=72, method=6)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def shot(tile: dict) -> str:
    offline = tile.get("status") == "offline"
    return (
        f'<clipPath id="c"><path d="M7 21a14 14 0 0 1 14-14h{SHOT_W - 28}a14 14 0 0 1 14 14V{7 + SHOT_H}H7z"/></clipPath>'
        f'<image href="{shot_data_uri(tile["shot"], offline)}" x="7" y="7" width="{SHOT_W}" height="{SHOT_H}" '
        f'clip-path="url(#c)" preserveAspectRatio="xMidYMin slice"{' opacity=".45"' if offline else ''}/>'
        f'<path d="M7 {7.5 + SHOT_H}H{7 + SHOT_W}" stroke="{LINE}"/>'
    )


def tile_svg(tile: dict) -> str:
    x0 = 28
    kicker = tile["kicker"].upper()
    parts = [
        t(x0, 40, kicker, "k"),
        offline_pill(TILE_W - 28, 26) if tile.get("status") == "offline" else arrow(TILE_W - 42, 30),
        t(x0, 76, tile["title"], "h"),
        t(x0, 100, tile["desc"], "d"),
    ]
    x = x0
    for value, label in tile["metrics"]:
        parts.append(t(x, 140, value, "v"))
        parts.append(t(x, 157, label, "l"))
        x += max(text_width(value, MONO, 22, 500), text_width(label, MONO, 11, 500)) + 30

    mono_text = kicker + "".join(v + l for v, l in tile["metrics"]) + "OFFLINE"
    sans_text = tile["title"] + tile["desc"]
    css = fonts_css(sans_text, mono_text) + (
        f".k{{font:500 11px M;letter-spacing:1.2px;fill:{DIM}}}"
        f".h{{font:600 26px S;fill:{FG};letter-spacing:-.4px}}"
        f".d{{font:400 14px S;fill:{DIM}}}"
        f".v{{font:500 22px M;fill:{FG}}}"
        f".l{{font:500 11px M;fill:{DIM}}}"
        f".s{{font:500 11px M;fill:{FAINT}}}"
    )
    label = f"{tile['title']}: {tile['desc']}"
    oy = SHOT_H if tile.get("shot") else 0
    body = (
        f'<rect x="6.5" y="6.5" width="{TILE_W - 13}" height="{TILE_H + oy - 13}" rx="14" fill="{CARD}" stroke="{LINE}"/>'
        + (shot(tile) if oy else "")
        + f'<g transform="translate(0 {oy})">' + "".join(parts) + "</g>"
    )
    return svg_doc(TILE_W, TILE_H + oy, label, css, body)


def tile_lines(tile: dict):
    """(text, font, size, wght, spacing, x, max_x) per line, for overflow tests."""
    right = TILE_W - 28
    yield tile["kicker"].upper(), MONO, 11, 500, 1.2, 28, TILE_W - 56
    yield tile["title"], SANS, 26, 600, -0.4, 28, right
    yield tile["desc"], SANS, 14, 400, 0, 28, right


# ---------- hero ----------

G = [".###.", "#....", "#....", "#..##", "#...#", "#...#", ".###."]
E = ["#####", "#....", "#....", "####.", "#....", "#....", "#####"]


def monogram(x, y, step=15, r=4.6):
    dots = []
    for row in range(7):
        line = G[row] + "." + E[row]
        for col, ch in enumerate(line):
            if ch == "#":
                dots.append(
                    f'<circle cx="{x + col * step}" cy="{y + row * step}" r="{r}" class="dot" '
                    f'style="animation-delay:{(col + row) * 0.09:.2f}s"/>'
                )
    return "".join(dots)


def hero_svg(hero: dict) -> tuple[str, list]:
    pad, top, lh = 40, 96, 25
    cps = 0.045  # seconds per typed char
    parts, anim, lines_for_test = [], [], []
    y, clock, n = top, 0.4, 0
    mono_text, sans_text = hero["prompt"], hero["name"]

    def typed(x, y, cmd):
        nonlocal clock, n
        w = text_width(cmd, MONO, 15, 500)
        dur = max(len(cmd) * cps, 0.2)
        n += 1
        parts.append(t(x, y, "$", "p"))
        parts.append(t(x + 20, y, cmd, "c"))
        parts.append(f'<rect class="cov ty{n}" x="{x + 19}" y="{y - 16}" width="{w + 3}" height="22" fill="{CARD}"/>')
        anim.append(f".ty{n}{{animation:wipe {dur:.2f}s steps({len(cmd)}) {clock:.2f}s both}}")
        lines_for_test.append(("$ " + cmd, MONO, 15, 500, 0, x))
        clock += dur + 0.3

    def reveal(el):
        nonlocal n
        n += 1
        anim.append(f".rv{n}{{animation:show .35s ease-out {clock:.2f}s both}}")
        return f'<g class="rv{n}">{el}</g>'

    for block in hero["blocks"]:
        if "cmd" in block:
            mono_text += block["cmd"]
            typed(pad, y, block["cmd"])
            y += lh
            if block.get("name"):
                y += 22
                parts.append(reveal(t(pad, y, hero["name"], "n")))
                lines_for_test.append((hero["name"], SANS, 44, 600, -1, pad))
                clock += 0.25
                y += 34
        else:
            group = []
            for line in block["lines"]:
                mono_text += line
                group.append(t(pad, y, line, "o"))
                lines_for_test.append((line, MONO, 15, 500, 0, pad))
                y += lh
            parts.append(reveal("".join(group)))
            clock += 0.5
            y += 16

    # final prompt with blinking cursor
    parts.append(reveal(t(pad, y, "$", "p") + f'<rect class="cur" x="{pad + 20}" y="{y - 15}" width="9" height="19" fill="{FG}"/>'))
    height = y + 40

    mx = HERO_W - 40 - 10 * 15 - 6
    body = (
        f'<rect x="6.5" y="6.5" width="{HERO_W - 13}" height="{height - 13}" rx="16" fill="{CARD}" stroke="{LINE}"/>'
        f'<path d="M7 50H{HERO_W - 7}" stroke="{LINE}"/>'
        + "".join(f'<circle cx="{32 + i * 18}" cy="29" r="5.5" fill="#262626"/>' for i in range(3))
        + t(HERO_W / 2, 33, hero["prompt"], "tb", ' text-anchor="middle"')
        + "".join(parts)
        + monogram(mx, 108)
    )
    css = fonts_css(sans_text, mono_text + "$") + (
        f".tb{{font:500 12px M;fill:{FAINT}}}"
        f".p{{font:500 15px M;fill:{ACCENT}}}"
        f".c{{font:500 15px M;fill:{FG}}}"
        f".o{{font:500 15px M;fill:{DIM}}}"
        f".n{{font:600 44px S;fill:{FG};letter-spacing:-1px}}"
        f".dot{{fill:{FG};animation:pulse 2.6s ease-in-out infinite}}"
        f".cov{{transform-box:fill-box;transform-origin:right center}}"
        f".cur{{animation:blink 1s steps(1) {clock:.2f}s infinite}}"
        "@keyframes wipe{from{transform:scaleX(1)}to{transform:scaleX(0)}}"
        "@keyframes show{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}"
        "@keyframes pulse{0%,100%{opacity:.18}50%{opacity:1}}"
        "@keyframes blink{50%{opacity:0}}"
        + "".join(anim)
        + "@media (prefers-reduced-motion:reduce){*{animation:none!important}.cov{display:none}.dot{opacity:.8}}"
    )
    label = (f"Terminal introducing {hero['name']}: Full-Stack Developer who builds products end to end, "
             f"from idea to paying users. Full-Stack Developer at Dayco Gaming. Favorite stack: milanesa with fideos; Laravel and Vue, close second.")
    return svg_doc(HERO_W, height, label, css, body), [(*l, HERO_W - 40 - 10 * 15 - 30) for l in lines_for_test]


# ---------- fun: Clawd doing things ----------

CLAWD = [  # 18x10, E = eye. Proportions follow the Claude Code mascot.
    "..##############..",
    "..##############..",
    "..###E######E###..",
    "..###E######E###..",
    "##################",
    "##################",
    "..##############..",
    "..##############..",
    "...#.#......#.#...",
    "...#.#......#.#...",
]
BUBBLE = [
    "...#########...",
    ".#############.",
    "###############",
    "#####oo########",
    "#####oo##o#####",
    "#########oo####",
    "###############",
    ".#############.",
    "...#########...",
]
LAPTOP = [
    ".##############.",
    ".#ssssssssssss#.",
    ".#ssssssssssss#.",
    ".#ssssssssssss#.",
    ".#ssssssssssss#.",
    ".#ssssssssssss#.",
    ".#ssssssssssss#.",
    ".##############.",
    "bbbbbbbbbbbbbbbb",
    ".bbbbbbbbbbbbbb.",
]
PLATE = [
    "..##################..",
    "######################",
    "..##################..",
]
MILANESA = [
    ".mmmcmmm.",
    "mmcmmmmcm",
    "mmmmmcmmm",
    ".mmmmmmm.",
]
FIDEOS = [
    "..frfrf..",
    ".ffrrrff.",
    "frfffrfrf",
    "fffffffff",
]
FORK = [
    "#.#.#",
    "#####",
    "..#..",
    "..#..",
    "..#..",
    "..#..",
]
CLAWD_COLOR = "#d97757"
PALETTE = {
    "E": CARD, "o": CLAWD_COLOR, "s": "#111", "b": "#2b2b2b",
    "m": "#c8843a", "c": "#a5652a", "f": "#f2cf63", "r": "#c9412f",
}
FUN_W, FUN_H = 846, 180
JUMP = 6        # px Clawd rises to head the ball
SCENE_S = 3     # seconds per activity
ACTIVITIES = ["heading the ball", "thinking...", "shipping code", "lunch: milanesa + fideos"]


def sprite(rows, x, y, u, base, cls=""):
    """Pixel-art sprite: '#' uses `base`, other codes use PALETTE, '.' is empty.

    With `cls`, non-base pixels get class `<cls><code>` so they can be animated.
    """
    out = []
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch == ".":
                continue
            color = base if ch == "#" else PALETTE[ch]
            klass = f' class="{cls}{ch}"' if cls and ch != "#" else ""
            out.append(f'<rect x="{x + c * u}" y="{y + r * u}" width="{u}" height="{u}" fill="{color}"{klass}/>')
    return "".join(out)


def fun_lines(fun: dict):
    x = 250
    yield fun["title"].upper(), MONO, 11, 500, 1.2, x, FUN_W - 56
    for line in fun["lines"]:
        yield line, MONO, 15, 500, 0, x, FUN_W - 28


def ball(cx, cy, r=11):
    return (f'<g class="ball"><g class="spin">'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{FG}"/>'
            f'<path d="M{cx} {cy - 4}l3.8 2.8-1.5 4.5h-4.6l-1.5-4.5z" fill="{CARD}"/>'
            f'<path d="M{cx} {cy - 4}V{cy - r}M{cx + 3.8} {cy - 1.2}l5.5-2M{cx - 3.8} {cy - 1.2}l-5.5-2'
            f'M{cx + 2.3} {cy + 3.3}l3 4.5M{cx - 2.3} {cy + 3.3}l-3 4.5" stroke="{CARD}" stroke-width="1.2"/>'
            f'</g></g>')


def scenes(x0, ground):
    """One SVG group per activity, all around the same Clawd position."""
    u = 6
    top = ground - len(CLAWD) * u
    mid = x0 + len(CLAWD[0]) * u / 2
    me = '<use href="#cl"/>'
    heading = f'<g class="hop-me">{me}</g>' + ball(mid, top - 11 - JUMP)
    thinking = (
        me
        + f'<rect x="{mid + 34}" y="{top - 10}" width="6" height="6" fill="{FG}" class="t1"/>'
        + f'<rect x="{mid + 44}" y="{top - 24}" width="8" height="8" fill="{FG}" class="t2"/>'
        + f'<g class="t3">{sprite(BUBBLE, mid + 46, top - 64, 4, FG, "b")}</g>'
    )
    lx, ly = mid + 6, ground - len(LAPTOP) * 4
    code = "".join(
        f'<rect x="{lx + 12 + (i % 2) * 4}" y="{ly + 10 + i * 5}" width="{w}" height="3" fill="{col}" class="code c{i}"/>'
        for i, (w, col) in enumerate([(20, CLAWD_COLOR), (28, DIM), (16, "#6fbf73"), (24, DIM)])
    )
    coding = f'<g class="type-me">{me}</g>' + sprite(LAPTOP, lx, ly, 4, "#3a3a3a") + code
    pu = 4
    plate_x = mid - len(PLATE[0]) * pu / 2
    eating = (
        f'<g class="chew">{me}</g>'
        + sprite(PLATE, plate_x, ground - 10, pu, "#e6e6e6")
        + sprite(MILANESA, plate_x + 10, ground - 26, pu, "#c8843a")
        + sprite(FIDEOS, plate_x + 50, ground - 26, pu, "#f2cf63")
        + f'<g class="fork">{sprite(FORK, mid + 40, top + 22, 3, "#b5b5b5")}</g>'
    )
    return [heading, thinking, coding, eating], mid


def fun_svg(fun: dict) -> str:
    ground, x0 = 150, 56
    acts, mid = scenes(x0, ground)
    n, cycle = len(acts), len(acts) * SCENE_S
    top = ground - len(CLAWD) * 6
    groups = []
    for i, (scene, caption) in enumerate(zip(acts, ACTIVITIES)):
        delay = -((cycle - i * SCENE_S) % cycle)
        groups.append(
            f'<g class="scene s{i}" style="animation-delay:{delay}s">{scene}'
            + t(mid, 168, caption, "cap", ' text-anchor="middle"') + "</g>"
        )
    lines = list(fun_lines(fun))
    texts = [t(lines[0][5], 44, lines[0][0], "k")]
    for i, (text, *_rest) in enumerate(lines[1:]):
        texts.append(t(250, 84 + i * 28, text, "o"))
    body = (
        f'<defs><g id="cl">{sprite(CLAWD, x0, top, 6, CLAWD_COLOR)}</g></defs>'
        f'<rect x="6.5" y="6.5" width="{FUN_W - 13}" height="{FUN_H - 13}" rx="14" fill="{CARD}" stroke="{LINE}"/>'
        f'<path d="M30 {ground + 0.5}H{mid + 96}" stroke="#2a2a2a" stroke-dasharray="4 6"/>'
        f'<g shape-rendering="crispEdges">{"".join(groups)}</g>'
        + "".join(texts)
    )
    vis = 100 / n
    mono_text = fun["title"].upper() + "".join(fun["lines"]) + "".join(ACTIVITIES)
    css = fonts_css("", mono_text) + (
        f".k{{font:500 11px M;letter-spacing:1.2px;fill:{DIM}}}"
        f".o{{font:500 15px M;fill:{DIM}}}"
        f".cap{{font:500 10px M;fill:{FAINT};letter-spacing:.6px}}"
        f".scene{{opacity:0;animation:scene {cycle}s infinite}}"
        f"@keyframes scene{{0%,{vis - 0.5:.1f}%{{opacity:1}}{vis:.1f}%,100%{{opacity:0}}}}"
        # heading
        ".ball{animation:hop 1.1s infinite}"
        ".spin{transform-box:fill-box;transform-origin:center;animation:spin 2.2s linear infinite}"
        ".hop-me{animation:head 1.1s infinite}"
        "@keyframes hop{0%,100%{transform:translateY(0);animation-timing-function:cubic-bezier(.25,.6,.45,1)}"
        "50%{transform:translateY(-46px);animation-timing-function:cubic-bezier(.55,0,.75,.4)}}"
        "@keyframes spin{to{transform:rotate(360deg)}}"
        f"@keyframes head{{0%,100%{{transform:translateY(-{JUMP}px)}}18%,82%{{transform:none}}}}"
        # thinking: bubble trail pops in, idea pixels blink
        ".t1,.t2,.t3{animation:pop 3s infinite both}.t2{animation-delay:.3s}.t3{animation-delay:.6s}"
        "@keyframes pop{0%{opacity:0}15%,100%{opacity:1}}"
        ".bo{animation:idea .9s steps(1) infinite}"
        "@keyframes idea{50%{opacity:.2}}"
        # coding: lines type in, Clawd bobs
        ".code{transform-box:fill-box;transform-origin:left;animation:typeln 1.6s steps(6) infinite both}"
        ".c1{animation-delay:.2s}.c2{animation-delay:.4s}.c3{animation-delay:.6s}"
        "@keyframes typeln{0%{transform:scaleX(0)}60%,100%{transform:scaleX(1)}}"
        ".type-me{animation:bob .35s steps(2) infinite}"
        "@keyframes bob{50%{transform:translateY(2px)}}"
        # eating: fork goes up to the face, Clawd chews
        ".fork{animation:fork 1s ease-in-out infinite}"
        "@keyframes fork{0%,100%{transform:translateY(14px)}50%{transform:translateY(-6px)}}"
        ".chew{animation:bob .5s steps(2) infinite}"
        "@media (prefers-reduced-motion:reduce){*{animation:none!important}.scene{opacity:0}.s0{opacity:1}}"
    )
    label = ("Pixel Clawd cycling through activities: heading a football, thinking, coding on a laptop, "
             f"and eating milanesa with fideos. {' '.join(l.lstrip('› ') for l in fun['lines'])}")
    return svg_doc(FUN_W, FUN_H, label, css, body)


# ---------- build ----------

def load() -> dict:
    return json.loads((ROOT / "scripts" / "data.json").read_text(encoding="utf8"))


def build() -> list[Path]:
    data = load()
    ASSETS.mkdir(exist_ok=True)
    out = []
    hero, _ = hero_svg(data["hero"])
    (ASSETS / "hero.svg").write_text(hero, encoding="utf8")
    out.append(ASSETS / "hero.svg")
    for tile in data["tiles"]:
        p = ASSETS / f"tile-{tile['slug']}.svg"
        p.write_text(tile_svg(tile), encoding="utf8")
        out.append(p)
    (ASSETS / "fun.svg").write_text(fun_svg(data["fun"]), encoding="utf8")
    out.append(ASSETS / "fun.svg")
    return out


if __name__ == "__main__":
    for p in build():
        print(f"{p.relative_to(ROOT)}  {p.stat().st_size / 1024:.1f} KB")
