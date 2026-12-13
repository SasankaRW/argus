"""Writes the widgets' drawings and layouts into app/src/main/res. Run it after a change here and commit the result:

    python android/tools/widget_scenes.py

A home screen widget can't run the app's own code, but the launcher does play an animated vector given to a ProgressBar.
So every state of the PC is one animated vector: asleep and waking loop; on, needs you and no connection play once when
they appear and then rest, so an idle home screen costs no battery.
"""

from __future__ import annotations

import math
from pathlib import Path

RES = Path(__file__).resolve().parents[1] / "app/src/main/res"
NS = 'xmlns:android="http://schemas.android.com/apk/res/android"'
PALETTES = {  # card, cookie, accent
    "off": ("#244777", "#34588f", "#a8c8ff"), "wake": ("#244777", "#34588f", "#a8c8ff"),
    "on": ("#1f4d2e", "#2f6a41", "#9bd5a8"), "need": ("#573e5c", "#70517a", "#f8d8fe"),
    "away": ("#26262c", "#34343b", "#8e9099"),
}
STATES = list(PALETTES)
OVERSHOOT, SMOOTH, EVEN, OUT = ("@android:anim/overshoot_interpolator", "@android:anim/accelerate_decelerate_interpolator",
                                "@android:anim/linear_interpolator", "@android:anim/decelerate_interpolator")


def write(rel: str, text: str) -> None:
    p = RES / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('<?xml version="1.0" encoding="utf-8"?>\n<!-- made by android/tools/widget_scenes.py -->\n' + text,
                 encoding="utf-8", newline="\n")


def box(x: float, y: float, w: float, h: float, r: float) -> str:
    return (f"M{x + r},{y}h{w - 2 * r}a{r},{r} 0,0 1,{r},{r}v{h - 2 * r}a{r},{r} 0,0 1,-{r},{r}h-{w - 2 * r}"
            f"a{r},{r} 0,0 1,-{r},-{r}v-{h - 2 * r}a{r},{r} 0,0 1,{r},-{r}Z")


def fill(d: str, colour: str, extra: str = "") -> str:
    return f'<path android:pathData="{d}" android:fillColor="{colour}" {extra}/>'


def line(d: str, colour: str, w: float, extra: str = "") -> str:
    return (f'<path android:pathData="{d}" android:strokeColor="{colour}" android:strokeWidth="{w}" '
            f'android:strokeLineCap="round" android:strokeLineJoin="round" {extra}/>')


def group(name: str, inner: str, extra: str = "") -> str:
    return f'<group android:name="{name}" {extra}>{inner}</group>'


def anim(prop: str, a: float, b: float, ms: int, *, delay: int = 0, how: str = OUT, loop: str = "", n: int = -1) -> str:
    rep = f' android:repeatCount="{"infinite" if n < 0 else n}" android:repeatMode="{loop}"' if loop else ""
    return (f'<objectAnimator android:propertyName="{prop}" android:valueFrom="{a}" android:valueTo="{b}" '
            f'android:valueType="floatType" android:duration="{ms}" android:startOffset="{delay}" '
            f'android:interpolator="{how}"{rep}/>')


def target(name: str, *anims: str) -> str:
    return (f'<target android:name="{name}"><aapt:attr name="android:animation"><set android:ordering="together">'
            f'{"".join(anims)}</set></aapt:attr></target>\n')


def grow(name: str, a: float, b: float, ms: int, **k) -> str:
    return target(name, anim("scaleX", a, b, ms, **k), anim("scaleY", a, b, ms, **k))


def dot(x: float, y: float, r: float) -> str:
    return f"M{x - r},{y}a{r},{r} 0,1 0,{2 * r},0a{r},{r} 0,1 0,{-2 * r},0Z"


def ring(name: str, r: float, colour: str, w: float, extra: str = "") -> str:
    return line(dot(0, 0, r), colour, w, f'android:name="{name}" {extra}')


def blades(n: int = 7, r: float = 7.4) -> str:
    """A fan: curved blades around a hub."""
    d = ""
    for i in range(n):
        p = [(q * math.cos(i / n * 2 * math.pi + o), q * math.sin(i / n * 2 * math.pi + o))
             for q, o in ((2.2, 0), (r * .7, .25), (r, .75), (r * .62, .78), (2.2, .6))]
        d += "M" + "L".join(f"{x:.2f},{y:.2f}" for x, y in p) + "Z"
    return d


def core(acc: str) -> str:
    """Argus's mark: a core with an orbit."""
    orbit = line("M-17,0A17,6.5 0,1 1,17,0A17,6.5 0,1 1,-17,0Z", acc, 1.3, 'android:strokeAlpha="0.9"')
    return (ring("halo", 11.5, acc, 1, 'android:strokeAlpha="0.4"') + group("core", fill(dot(0, 0, 5), acc))
            + group("orbit", orbit + fill(dot(17, 0, 2.2), "#ffffff"), 'android:rotation="-24"'))


DARK, GLASS, RIM, DIM = "#0d0e12", "#15171d", "#34363f", "#2a2d36"


def scene(state: str) -> str:
    """A curved ultrawide and a glass tower. Drawn finished, so it is right with animations switched off too."""
    _, _, acc = PALETTES[state]
    lit = state in ("on", "need")
    motion = ""
    # the desk, the stand and the monitor
    body = line("M-68,47H68", acc, 1.6, 'android:strokeAlpha="0.55"')
    body += fill("M-24,22h10l3,22h-16Z", "#1b1d23") + fill(box(-37, 43, 36, 3.4, 1.7), RIM)
    screen = "M-63,-32Q-19,-27.500 25,-32Q28,-32 28,-29V18Q28,21 25,21Q-19,16.500 -63,21Q-66,21 -66,18V-29Q-66,-32 -63,-32Z"
    body += fill(screen, DARK) + line(screen, RIM, 2.4)
    if state == "off":
        body += fill("M-40,-29.500L-24,-29L-44,18.800L-58,19.800Z", "#ffffff", 'android:fillAlpha="0.05"')
        body += fill("M-17,-29L-12,-29L-32,18.200L-37,18.400Z", "#ffffff", 'android:fillAlpha="0.05"')
        body += fill(dot(-19, 13, 1.5), acc, 'android:name="led"')
        motion += target("led", anim("fillAlpha", 1, .15, 2200, how=SMOOTH, loop="reverse"))
    elif state == "away":
        waves = "M-33,-6a20,20 0,0 1,28 0M-27.500,0a12,12 0,0 1,17 0"
        body += line(waves, acc, 2.6, 'android:strokeAlpha="0.6"') + fill(dot(-19, 7, 2), acc)
        body += line("M-32,-17L-6,11", acc, 2.6, 'android:name="cut"')
        motion += target("cut", anim("trimPathEnd", 0, 1, 600, delay=300, how=SMOOTH))
    elif state == "wake":
        arc = line("M0,-14A14,14 0,0 1,14,0", "#ffffff", 2.4, 'android:name="arc"')
        body += group("boot", ring("halo", 14, acc, 2.2, 'android:strokeAlpha="0.3"') + group("core", fill(dot(0, 0, 4.500), acc))
                      + group("spin", arc), 'android:translateX="-19" android:translateY="-9"')
        body += line("M-39,13H1", acc, 2.6, 'android:strokeAlpha="0.25"') + line("M-39,13H1", acc, 2.6, 'android:name="load"')
        motion += target("spin", anim("rotation", 0, 360, 950, how=EVEN, loop="restart"))
        motion += target("load", anim("trimPathEnd", 0, 1, 2400, how=SMOOTH, loop="restart"))
        motion += grow("core", .75, 1.2, 800, how=SMOOTH, loop="reverse")
    else:
        # the dashboard: Argus on the left, live panels on the right
        body += group("argus", core(acc), 'android:translateX="-42" android:translateY="-6"')
        motion += target("orbit", anim("rotation", -260, -24, 2600, how=OUT))
        motion += grow("core", 0, 1, 600, how=OVERSHOOT) + target("halo", anim("trimPathEnd", 0, 1, 900, delay=200, how=SMOOTH))
        if state == "on":
            body += group("p0", fill(box(-17, -25, 40, 21, 3.5), "#1a2a20"), 'android:pivotX="3" android:pivotY="-14"')
            body += line("M-13,-9l6,-5 5,3 6,-8 6,4 8,-7", acc, 1.8, 'android:name="chart"')
            bars = "".join(group(f"b{i}", fill(box(-13 + i * 5.200, 12 - h, 3.2, h, 1.2), c),
                                 f'android:pivotX="{-11.4 + i * 5.2:.1f}" android:pivotY="12"')
                           for i, (h, c) in enumerate(((5, "#4f8a63"), (8, "#4f8a63"), (11, acc), (7, "#4f8a63"))))
            body += group("p1", fill(box(-17, -1, 23, 15.500, 3.5), "#1a2a20"), 'android:pivotX="-5" android:pivotY="7"') + bars
            body += group("p2", fill(box(9, -1, 14, 15.500, 3.5), "#1a2a20"), 'android:pivotX="16" android:pivotY="7"')
            body += line("M13,7l2.200,2.400 4,-4.800", acc, 1.8, 'android:name="ok"')
            for i in range(3):
                motion += grow(f"p{i}", .6, 1, 420, delay=250 + i * 110, how=OVERSHOOT)
            for i in range(4):
                motion += target(f"b{i}", anim("scaleY", 0, 1, 520, delay=750 + i * 90, how=OVERSHOOT))
            motion += target("chart", anim("trimPathEnd", 0, 1, 1100, delay=600, how=SMOOTH))
            motion += target("ok", anim("trimPathEnd", 0, 1, 350, delay=1200, how=SMOOTH))
        else:
            note = (fill(box(-17, -23, 40, 35, 4.5), "#3a2a40") + line(box(-17, -23, 40, 35, 4.5), acc, 1.2)
                    + fill(dot(-9, -15, 4), acc) + line("M-9,-17.200V-14.800", "#3a2a40", 1.5) + fill(dot(-9, -12.800, .8), "#3a2a40")
                    + line("M-1,-16.500H17M-1,-12.500H10", "#cbb0d2", 1.8) + line("M-11,-5H17", "#7d6287", 1.6)
                    + fill(box(-12, 1, 17, 7, 3.5), acc) + fill(box(8, 1, 10, 7, 3.5), "#70517a"))
            body += group("note", note, 'android:pivotX="3" android:pivotY="-5"')
            motion += grow("note", .5, 1, 520, delay=350, how=OVERSHOOT)
            motion += target("halo", anim("strokeAlpha", .15, 1, 700, delay=1200, how=SMOOTH, loop="reverse", n=9))
    # the tower: glass side, two fans, the graphics card's light
    on = state in ("on", "need", "wake")
    tower = fill(box(35, -40, 33, 86, 6), DARK) + line(box(35, -40, 33, 86, 6), RIM, 2)
    tower += fill(box(38.5, -36.5, 26, 73, 3.5), GLASS) + fill("M47,-36.500h7l-13,73h-2.500V10Z", "#ffffff", 'android:fillAlpha="0.04"')
    tower += line("M47,41.500H56", acc if on else DIM, 1.8)
    for i, y in enumerate((-23, 22)):
        light = ring(f"lit{i}", 10, acc if on else DIM, 1.9)
        fan = fill(blades(), acc if on else "#3a3d47", 'android:fillAlpha="0.55"') + fill(dot(0, 0, 2.4), RIM)
        tower += group(f"at{i}", light + group(f"fan{i}", fan), f'android:translateX="51.5" android:translateY="{y}"')
        if state == "wake":
            motion += target(f"fan{i}", anim("rotation", 0, 360, 650, how=EVEN, loop="restart"))
            motion += target(f"lit{i}", anim("strokeAlpha", .25, 1, 700, delay=i * 350, how=SMOOTH, loop="reverse"))
        elif lit:
            motion += target(f"fan{i}", anim("rotation", 0, 2160, 7000, how=OUT))
            motion += target(f"lit{i}", anim("trimPathEnd", 0, 1, 900, delay=i * 200, how=SMOOTH))
    tower += fill(box(40.5, -5.5, 22, 9, 2), "#22252d") + line("M43,-1H56", acc if on else DIM, 1.8, 'android:name="card"')
    if on:
        motion += target("card", anim("trimPathEnd", 0, 1, 800, delay=400, how=SMOOTH))
    body += tower
    return (f'<animated-vector {NS} xmlns:aapt="http://schemas.android.com/aapt">\n<aapt:attr name="android:drawable">\n'
            f'<vector android:width="176dp" android:height="151dp" android:viewportWidth="144" android:viewportHeight="112">\n'
            f'<group android:translateX="72" android:translateY="54">{body}</group></vector></aapt:attr>\n{motion}'
            f'</animated-vector>\n')


ICONS = {
    "grid": "M4,4h7v7H4zM13,4h7v7h-7zM4,13h7v7H4zM13,13h7v7h-7z",
    "back": "M20,11H7.8l5.6,-5.6L12,4l-8,8 8,8 1.4,-1.4L7.8,13H20z",
    "play": "M8,5v14l11,-7z",
    "page": "M5,5h6V3H5C3.9,3 3,3.9 3,5v14c0,1.1 0.9,2 2,2h14c1.1,0 2,-0.9 2,-2v-6h-2v6H5zM14,3v2h3.6l-9.8,9.8 1.4,1.4L19,6.4V10h2V3z",
    "bell": "M12,22c1.1,0 2,-0.9 2,-2h-4c0,1.1 0.9,2 2,2zM18,16v-5c0,-3.1 -1.6,-5.6 -4.5,-6.3V4c0,-0.8 -0.7,-1.5 -1.5,-1.5s-1.5,0.7 "
            "-1.5,1.5v0.7C7.6,5.4 6,7.9 6,11v5l-2,2v1h16v-1z",
    "power": "M13,3h-2v10h2V3zM17.83,5.17l-1.42,1.42C17.99,7.86 19,9.81 19,12c0,3.87 -3.13,7 -7,7s-7,-3.13 -7,-7c0,-2.19 "
             "1.01,-4.14 2.58,-5.42L6.17,5.17C4.23,6.82 3,9.26 3,12c0,4.97 4.03,9 9,9s9,-4.03 9,-9c0,-2.74 -1.23,-5.18 "
             "-3.17,-6.83z",
    "mic": "M12,14c1.66,0 3,-1.34 3,-3V5c0,-1.66 -1.34,-3 -3,-3S9,3.34 9,5v6c0,1.66 1.34,3 3,3zM17,11c0,2.76 -2.24,5 "
           "-5,5s-5,-2.24 -5,-5H5c0,3.53 2.61,6.43 6,6.92V21h2v-3.08c3.39,-0.49 6,-3.39 6,-6.92h-2z",
    "inbox": "M19,3H5c-1.1,0 -2,0.9 -2,2v14c0,1.1 0.9,2 2,2h14c1.1,0 2,-0.9 2,-2V5c0,-1.1 -0.9,-2 -2,-2zM19,15h-4c0,1.66 "
             "-1.35,3 -3,3s-3,-1.34 -3,-3H5V5h14v10z",
}


def icon(name: str, colour: str) -> str:
    return (f'<vector {NS} android:width="23dp" android:height="23dp" android:viewportWidth="24" '
            f'android:viewportHeight="24">{fill(ICONS[name], colour)}</vector>\n')


def rounded(colour: str, r: int) -> str:
    return f'<shape {NS}><solid android:color="{colour}"/><corners android:radius="{r}dp"/></shape>\n'


def button(colour: str) -> str:
    return (f'<ripple {NS} android:color="#33ffffff"><item><shape><solid android:color="{colour}"/>'
            f'<corners android:radius="29dp"/></shape></item></ripple>\n')


FLIP = 'android:inAnimation="@anim/widget_{0}_in" android:outAnimation="@anim/widget_{0}_out" android:measureAllChildren="true"'
FULL = 'android:layout_width="match_parent" android:layout_height="match_parent"'


def flipper(vid: str, kind: str, where: str, pages: str) -> str:
    return f'<ViewFlipper android:id="@+id/{vid}" {where} {FLIP.format(kind)}>\n{pages}</ViewFlipper>\n'


def backs() -> str:
    return flipper("bg", "fade", FULL, "".join(f'<ImageView {FULL} android:src="@drawable/widget_bg_{s}" android:scaleType="fitXY" '
                                               f'android:contentDescription="@null"/>\n' for s in STATES))


def scenes(where: str) -> str:
    """Widget.ProgressBar (not the Material one) because that one paints the whole picture in the theme's colour."""
    return flipper("scene", "pop", where, "".join(
        f'<ProgressBar style="@android:style/Widget.ProgressBar" {FULL} android:indeterminate="true" '
        f'android:indeterminateOnly="true" android:minWidth="0dp" android:maxWidth="999dp" android:minHeight="0dp" '
        f'android:maxHeight="999dp" android:indeterminateDrawable="@drawable/widget_scene_{s}" '
        f'android:importantForAccessibility="no"/>\n' for s in STATES))


def text(colour: str, size: float, words: str = "", extra: str = "", tag: str = "TextView") -> str:
    return (f'<{tag} android:layout_width="wrap_content" android:layout_height="wrap_content" android:textColor="{colour}" '
            f'android:textSize="{size}sp" android:text="{words}" {extra}/>\n')


INK = {"off": "#d5e3ff", "wake": "#d5e3ff", "on": "#b6f2c3", "need": "#f8d8fe", "away": "#e2e2e9"}
HEAD = {"off": "PC is off", "wake": "Waking your PC", "on": "All good", "need": "Needs you", "away": "No connection"}
PRESS = {"off": ("Wake PC", "#a8c8ff", "#06305f"), "wake": ("Waking", "#34588f", "#d5e3ff"),
         "on": ("Shortcuts", "#9bd5a8", "#1f4d2e"), "need": ("Shortcuts", "#f8d8fe", "#573e5c"),
         "away": ("Open Argus", "#3d3d46", "#e2e2e9")}


ONE = 'android:fontFamily="sans-serif-medium" android:maxLines="1" android:ellipsize="end"'
ROW = 'android:layout_width="match_parent" android:layout_height="0dp" android:layout_weight="1"'
INSET = 'android:layout_marginStart="12dp" android:layout_marginTop="12dp" android:layout_marginEnd="12dp"'


def hero(says: str) -> str:
    side = 'android:layout_width="0dp" android:layout_height="match_parent"'
    return (f'<LinearLayout android:id="@+id/hero" {FULL} android:orientation="horizontal" android:paddingStart="20dp" android:paddingEnd="8dp">\n'
            + flipper("say", "rise", f'{side} android:layout_weight="1" android:layout_marginTop="22dp"', says)
            + scenes(f'{side} android:layout_weight="1.2" android:layout_marginStart="6dp"') + "</LinearLayout>\n")


def ask() -> str:
    """The first thing in the inbox, with its answer buttons."""
    def press(vid: str, words: str, ink: str, back: str, size: str) -> str:
        return (f'<FrameLayout android:id="@+id/{vid}" {size} android:layout_width="0dp" android:layout_height="match_parent" '
                f'android:background="@drawable/{back}">\n'
                + text(ink, 15, words, f'android:id="@+id/{vid}_text" android:layout_gravity="center" {ONE}') + "</FrameLayout>\n")
    side = 'android:layout_weight="1" android:layout_marginStart="8dp"'
    return (f'<LinearLayout {FULL} {INSET} android:background="@drawable/widget_card" android:orientation="vertical" android:padding="10dp">\n'
            f'<LinearLayout {ROW} android:gravity="center_vertical" android:orientation="vertical" android:paddingStart="4dp" android:paddingEnd="4dp">\n'
            + text("#ffffff", 16, "", f'android:id="@+id/ask_title" {ONE}')
            + text("#e2e2e9", 13, "", 'android:id="@+id/ask_text" android:maxLines="1" android:ellipsize="end"') + "</LinearLayout>\n"
            + '<LinearLayout android:id="@+id/ask_buttons" android:layout_width="match_parent" android:layout_height="42dp" android:orientation="horizontal">\n'
            + press("approve", "Approve", "#573e5c", "widget_press_need", 'android:layout_weight="1.7"')
            + press("skip", "Skip", "#ffffff", "widget_dim", side) + press("look", "Open", "#ffffff", "widget_dim", side)
            + "</LinearLayout>\n</LinearLayout>\n")


def shortcuts() -> str:
    def one(i: int) -> str:
        gap = ' android:layout_marginStart="8dp"' if i % 2 else ""
        return (f'<LinearLayout android:id="@+id/cut_{i}" android:layout_width="0dp" android:layout_height="match_parent" '
                f'android:layout_weight="1"{gap} android:background="@drawable/widget_cut" android:gravity="center_vertical" '
                f'android:orientation="horizontal" android:paddingStart="14dp" android:paddingEnd="10dp">\n'
                f'<ImageView android:id="@+id/cut_icon_{i}" android:layout_width="21dp" android:layout_height="21dp" '
                f'android:contentDescription="@null"/>\n'
                + text("#ffffff", 15, "", f'android:id="@+id/cut_text_{i}" android:layout_marginStart="9dp" {ONE}') + "</LinearLayout>\n")
    none = text("#ffffff", 14, "Pick your shortcuts in Argus: Ari, then Island",
                'android:id="@+id/cuts_none" android:layout_gravity="center" android:visibility="gone"')
    return (f'<FrameLayout {FULL} {INSET}>\n<LinearLayout {FULL} android:orientation="vertical">\n'
            f'<LinearLayout android:id="@+id/cuts_0" {ROW} android:orientation="horizontal">\n{one(0)}{one(1)}</LinearLayout>\n'
            f'<LinearLayout android:id="@+id/cuts_1" {ROW} android:layout_marginTop="8dp" android:orientation="horizontal">\n'
            f'{one(2)}{one(3)}</LinearLayout>\n</LinearLayout>\n{none}</FrameLayout>\n')


def wide() -> str:
    says = ""
    for s in STATES:
        sub = text(INK[s], 14, "", f'android:id="@+id/sub_{s}" android:maxLines="2" android:ellipsize="end" android:alpha="0.92" '
                   f'android:layout_marginTop="4dp"', "Chronometer" if s == "wake" else "TextView")
        says += (f'<LinearLayout {FULL} android:orientation="vertical">\n'
                 + text(INK[s], 25, HEAD[s], 'android:fontFamily="sans-serif-medium" android:maxLines="2" '
                        'android:lineSpacingMultiplier="0.92" android:includeFontPadding="false"') + sub + "</LinearLayout>\n")
    presses = ""
    leads = {"off": "power", "on": "grid_on", "need": "grid_need"}
    for s, back in [(s, False) for s in STATES] + [(s, True) for s in STATES]:  # Widgets.kt: state, or 5 + state for Back
        words, _, ink = PRESS[s]
        pic = f"back_{s}" if back else leads.get(s)
        words = "Back" if back else words
        lead = f'android:drawableStart="@drawable/widget_ic_{pic}" android:drawablePadding="8dp" ' if pic else ""
        presses += (f'<FrameLayout {FULL} android:background="@drawable/widget_press_{s}">'
                    + text(ink, 16, words, f'{lead}android:layout_gravity="center" android:gravity="center" android:maxLines="1" '
                           f'android:fontFamily="sans-serif-medium"') + "</FrameLayout>\n")
    return f'''<FrameLayout {NS} android:id="@+id/root" {FULL} android:background="@drawable/widget_bg_off" android:clipToOutline="true">
{backs()}<LinearLayout {FULL} android:orientation="vertical">
{flipper("page", "rise", 'android:layout_width="match_parent" android:layout_height="0dp" android:layout_weight="1"', hero(says) + ask() + shortcuts())}
<LinearLayout android:layout_width="match_parent" android:layout_height="54dp" android:layout_marginStart="12dp" android:layout_marginTop="8dp" android:layout_marginEnd="12dp" android:layout_marginBottom="12dp" android:orientation="horizontal">
{flipper("main_button", "fade", 'android:layout_width="0dp" android:layout_height="match_parent" android:layout_weight="1.35"', presses)}
<FrameLayout android:id="@+id/ari" android:layout_width="0dp" android:layout_height="match_parent" android:layout_weight="1" android:layout_marginStart="8dp" android:background="@drawable/widget_ari" android:contentDescription="Talk to Ari">
{text("#f8d8fe", 16, "Ari", 'android:layout_gravity="center" android:gravity="center" android:drawableStart="@drawable/widget_ic_mic" android:drawablePadding="6dp" android:fontFamily="sans-serif-medium"')}</FrameLayout>
<FrameLayout android:id="@+id/inbox" android:layout_width="54dp" android:layout_height="match_parent" android:layout_marginStart="8dp" android:background="@drawable/widget_dim" android:contentDescription="Inbox">
<ImageView android:layout_width="23dp" android:layout_height="23dp" android:layout_gravity="center" android:src="@drawable/widget_ic_inbox" android:contentDescription="@null"/>
{text("#690005", 12, "1", 'android:id="@+id/needs" android:visibility="gone" android:layout_gravity="top|end" android:gravity="center" android:minWidth="21dp" android:minHeight="21dp" android:background="@drawable/widget_badge" android:fontFamily="sans-serif-medium"')}</FrameLayout>
</LinearLayout></LinearLayout></FrameLayout>
'''


def small() -> str:
    return f'''<FrameLayout {NS} android:id="@+id/root" {FULL} android:background="@drawable/widget_bg_off" android:clipToOutline="true">
{backs()}<LinearLayout {FULL} android:orientation="vertical" android:paddingTop="4dp" android:paddingBottom="12dp">
{scenes('android:layout_width="match_parent" android:layout_height="0dp" android:layout_weight="1"')}
{text("#ffffff", 16, "Wake PC", 'android:id="@+id/label" android:layout_gravity="center_horizontal" android:fontFamily="sans-serif-medium" android:maxLines="1"')}</LinearLayout></FrameLayout>
'''


def provider(name: str, w: int, h: int, cols: int, rows: int, least: int) -> str:
    """least: how small it can be made, in dp. Below w x h Widgets.kt shows the small layout."""
    return (f'<appwidget-provider {NS} android:minWidth="{w}dp" android:minHeight="{h}dp" android:targetCellWidth="{cols}" '
            f'android:targetCellHeight="{rows}" android:minResizeWidth="{least}dp" android:minResizeHeight="{least}dp" '
            f'android:updatePeriodMillis="1800000" android:initialLayout="@layout/widget_{name}" '
            f'android:previewLayout="@layout/widget_{name}" android:description="@string/widget_{name}_about" '
            f'android:resizeMode="horizontal|vertical" android:widgetCategory="home_screen"/>\n')


def main() -> None:
    for s in STATES:
        write(f"drawable/widget_scene_{s}.xml", scene(s))
        write(f"drawable/widget_bg_{s}.xml", rounded(PALETTES[s][0], 28))
        write(f"drawable/widget_press_{s}.xml", button(PRESS[s][1]))
    write("drawable/widget_ari.xml", button("#573e5c").replace('<solid android:color="#573e5c"/>',
                                                               '<solid android:color="#573e5c"/><stroke android:width="1dp" android:color="#7a5c80"/>'))
    write("drawable/widget_dim.xml", button("#59000000"))
    write("drawable/widget_card.xml", rounded("#42000000", 20))
    for n, c in (("cut", "#42000000"), ("cut_go", "#59ffffff")):
        write(f"drawable/widget_{n}.xml", button(c).replace('radius="29dp"', 'radius="18dp"'))
    for n in ("play", "page", "bell"):
        write(f"drawable/widget_ic_{n}.xml", icon(n, "#ffffff"))
    write("drawable/widget_ic_switch.xml", icon("power", "#ffffff"))
    for s in STATES:
        write(f"drawable/widget_ic_back_{s}.xml", icon("back", PRESS[s][2]))
        if s in ("on", "need"):
            write(f"drawable/widget_ic_grid_{s}.xml", icon("grid", PRESS[s][2]))
    write("drawable/widget_badge.xml", rounded("#ffb4ab", 11))
    for n, c in (("power", "#06305f"), ("mic", "#f8d8fe"), ("inbox", "#ffffff")):
        write(f"drawable/widget_ic_{n}.xml", icon(n, c))
    a = '<alpha android:fromAlpha="{}" android:toAlpha="{}" android:duration="{}"/>'
    for kind, came, left in (
            ("fade", "", ""),
            ("pop", '<scale android:fromXScale="0.7" android:toXScale="1" android:fromYScale="0.7" android:toYScale="1" '
                    'android:pivotX="50%" android:pivotY="60%" android:duration="520" android:interpolator="@android:anim/overshoot_interpolator"/>', ""),
            ("rise", '<translate android:fromYDelta="40%" android:toYDelta="0" android:duration="480" android:interpolator="@android:anim/decelerate_interpolator"/>',
             '<translate android:fromYDelta="0" android:toYDelta="-30%" android:duration="240"/>')):
        write(f"anim/widget_{kind}_in.xml", f'<set {NS}>{a.format(0, 1, 420)}{came}</set>\n')
        write(f"anim/widget_{kind}_out.xml", f'<set {NS}>{a.format(1, 0, 260)}{left}</set>\n')
    write("layout/widget_wide.xml", wide())
    write("layout/widget_pc.xml", small())
    write("xml/widget_wide.xml", provider("wide", 250, 140, 4, 2, 110))


if __name__ == "__main__":
    main()
