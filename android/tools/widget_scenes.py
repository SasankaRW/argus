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


def cookie(r: float, lobes: int = 12, depth: float = .06) -> str:
    pts = []
    for i in range(96):
        a = i / 96 * 2 * math.pi
        q = r * (1 + depth * math.cos(lobes * a))
        pts.append(f"{q * math.cos(a):.1f},{q * math.sin(a):.1f}")
    return "M" + "L".join(pts) + "Z"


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


def zed(x: float, y: float, s: float) -> str:
    return f"M{x},{y}h{s}l-{s},{s * 1.1:.1f}h{s}"


def scene(state: str) -> str:
    _, cook, acc = PALETTES[state]
    lit = state in ("on", "need")
    body, motion = "", ""
    if state == "wake":
        for i in range(3):
            body += group(f"ring{i}", line(cookie(44, 8, .07), acc, 2, f'android:name="ringp{i}" android:strokeAlpha="0"'),
                          'android:translateY="-4"')
            motion += grow(f"ring{i}", .8, 1.7, 2100, delay=i * 700, how=OUT, loop="restart")
            motion += target(f"ringp{i}", anim("strokeAlpha", .85, 0, 2100, delay=i * 700, how=OUT, loop="restart"))
    body += group("cookie", fill(cookie(56), cook))
    body += fill("M-11,20h22v20h-22Z", "#26262c") + fill(box(-26, 38, 52, 7, 3.5), "#26262c")
    pc = fill(box(-44, -36, 88, 64, 12), "#141416") + fill(box(-38, -30, 76, 52, 7), "#d5e3ff" if lit else "#1c1c21",
                                                            'android:name="glass"')
    if state == "off":
        for i, (x, y, s) in enumerate(((-13, 1, 6), (-4, -8, 7.5), (7, -19, 9))):
            pc += group(f"z{i}", line(zed(x, y, s), acc, 2.2, f'android:name="zp{i}" android:strokeAlpha="0"'))
            motion += target(f"z{i}", anim("translateY", 5, -4, 3600, delay=i * 450, how=SMOOTH, loop="restart"))
            motion += target(f"zp{i}", anim("strokeAlpha", 0, 1, 1800, delay=i * 450, how=SMOOTH, loop="reverse"))
        motion += grow("cookie", 1, 1.045, 2400, how=SMOOTH, loop="reverse")
    elif state == "wake":
        pc += group("spin", line("M0,-13A13,13 0,1 1,-13,0", acc, 4, 'android:name="arc"'), 'android:translateY="-4"')
        motion += target("spin", anim("rotation", 0, 360, 900, how=EVEN, loop="restart"))
        motion += target("arc", anim("trimPathEnd", .25, 1, 1300, how=SMOOTH, loop="reverse"))
        motion += target("cookie", anim("rotation", 0, 360, 7000, how=EVEN, loop="restart"))
    elif lit:
        tiles = ((-34, -26, 10, 44, 4, "#244777"), (-20, -26, 32, 19, 5, "#a8c8ff"), (16, -26, 18, 19, 5, "#573e5c"),
                 (-20, -3, 18, 21, 5, "#1f4d2e"), (2, -3, 32, 21, 5, "#244777"))
        for i, (x, y, w, h, r, c) in enumerate(tiles):
            pc += group(f"t{i}", fill(box(x, y, w, h, r), c),
                        f'android:pivotX="{x + w / 2}" android:pivotY="{y + h / 2}"')
            motion += grow(f"t{i}", 0, 1, 520, delay=260 + i * 90, how=OVERSHOOT)
        pc += line("M7,12l6,-7 5,4 5,-8 6,5", "#9bd5a8", 2.4, 'android:name="chart"')
        motion += target("chart", anim("trimPathEnd", 0, 1, 900, delay=850, how=SMOOTH))
        motion += target("cookie", anim("rotation", -90, 0, 1500, how=OUT), anim("scaleX", .5, 1, 800, how=OVERSHOOT),
                         anim("scaleY", .5, 1, 800, how=OVERSHOOT))
        motion += target("glass", anim("fillAlpha", 0, 1, 500, how=OUT))
        if state == "need":
            motion += target("pc", anim("rotation", 0, 3, 130, delay=1400, how=SMOOTH, loop="reverse", n=5))
        else:
            motion += target("pc", anim("translateY", -9, 0, 700, how=OVERSHOOT))
    else:
        pc += line("M-9,-13l18,18M9,-13l-18,18", acc, 4, 'android:name="cross"')
        motion += target("cross", anim("trimPathEnd", 0, 1, 500, delay=200, how=SMOOTH))
        motion += grow("cookie", .85, 1, 600, how=OVERSHOOT)
    body += group("pc", pc) + fill(box(-62, 44, 124, 6, 3), acc)
    return (f'<animated-vector {NS} xmlns:aapt="http://schemas.android.com/aapt">\n<aapt:attr name="android:drawable">\n'
            f'<vector android:width="176dp" android:height="151dp" android:viewportWidth="140" android:viewportHeight="120">\n'
            f'<group android:translateX="70" android:translateY="62">{body}</group></vector></aapt:attr>\n{motion}'
            f'</animated-vector>\n')


ICONS = {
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
         "on": ("Open Argus", "#9bd5a8", "#1f4d2e"), "need": ("Look", "#f8d8fe", "#573e5c"),
         "away": ("Open Argus", "#3d3d46", "#e2e2e9")}


def wide() -> str:
    says = ""
    for s in STATES:
        sub = text(INK[s], 14, "", f'android:id="@+id/sub_{s}" android:maxLines="2" android:ellipsize="end" android:alpha="0.92" '
                   f'android:layout_marginTop="4dp"', "Chronometer" if s == "wake" else "TextView")
        says += (f'<LinearLayout {FULL} android:orientation="vertical">\n'
                 + text(INK[s], 25, HEAD[s], 'android:fontFamily="sans-serif-medium" android:maxLines="2" '
                        'android:lineSpacingMultiplier="0.92" android:includeFontPadding="false"') + sub + "</LinearLayout>\n")
    presses = ""
    for s in STATES:
        words, _, ink = PRESS[s]
        lead = 'android:drawableStart="@drawable/widget_ic_power" android:drawablePadding="8dp" ' if s == "off" else ""
        presses += (f'<FrameLayout {FULL} android:background="@drawable/widget_press_{s}">'
                    + text(ink, 16, words, f'{lead}android:layout_gravity="center" android:gravity="center" android:maxLines="1" '
                           f'android:fontFamily="sans-serif-medium"') + "</FrameLayout>\n")
    return f'''<FrameLayout {NS} android:id="@+id/root" {FULL} android:background="@drawable/widget_bg_off" android:clipToOutline="true">
{backs()}{scenes('android:layout_width="176dp" android:layout_height="match_parent" android:layout_gravity="top|end" android:layout_marginBottom="66dp" android:layout_marginEnd="-10dp"')}
<LinearLayout {FULL} android:orientation="vertical" android:padding="12dp">
{flipper("say", "rise", 'android:layout_width="match_parent" android:layout_height="0dp" android:layout_weight="1" android:layout_marginStart="8dp" android:layout_marginTop="10dp" android:layout_marginEnd="150dp"', says)}
<LinearLayout android:layout_width="match_parent" android:layout_height="56dp" android:orientation="horizontal">
{flipper("main_button", "fade", 'android:layout_width="0dp" android:layout_height="match_parent" android:layout_weight="1.35"', presses)}
<FrameLayout android:id="@+id/ari" android:layout_width="0dp" android:layout_height="match_parent" android:layout_weight="1" android:layout_marginStart="8dp" android:background="@drawable/widget_ari" android:contentDescription="Talk to Ari">
{text("#f8d8fe", 16, "Ari", 'android:layout_gravity="center" android:gravity="center" android:drawableStart="@drawable/widget_ic_mic" android:drawablePadding="6dp" android:fontFamily="sans-serif-medium"')}</FrameLayout>
<FrameLayout android:id="@+id/inbox" android:layout_width="56dp" android:layout_height="match_parent" android:layout_marginStart="8dp" android:background="@drawable/widget_dim" android:contentDescription="Inbox">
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
    write("drawable/widget_badge.xml", rounded("#ffb4ab", 11))
    for n, c in (("power", "#06305f"), ("mic", "#f8d8fe"), ("inbox", "#ffffff")):
        write(f"drawable/widget_ic_{n}.xml", icon(n, c))
    a = f'<alpha android:fromAlpha="{{}}" android:toAlpha="{{}}" android:duration="{{}}"/>'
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
