"""Draws the pictures of the README from the simulator's story: python3 docs/img/draw.py

handover-*.svg  why it is 204 and none of the others
day-*.svg       the whole story: a door, a battery, a failure
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from coldwatch import sim  # noqa: E402
from coldwatch.sim import BATTERY, DOOR, FAILURE, HOUR, MINUTE, NEW, OLD, clock  # noqa: E402

THEMES = {
    "dark": dict(bg="#0B0D0E", panel="#121516", hair="#262B2D", text="#ECEAE4", muted="#8A9294",
                 signal="#FF6A3D", second="#7FB2C4"),
    "light": dict(bg="#F6F4EE", panel="#FFFFFF", hair="#D9D5CA", text="#15181A", muted="#666D70",
                  signal="#D9480F", second="#2F6F86"),
}
MID, END = 'text-anchor="middle"', 'text-anchor="end"'

# One run of the story gives every number below.
watch, devices, traffic, _ = sim.story()
shown = []                                  # (time, what cold-watch shows for freezer_1)
events = sim.play(watch, traffic, 24 * HOUR, lambda t: shown.append((t, watch.temperature("freezer_1", t))))
adopted, warm = events
FACTS = adopted.detail
assert (adopted.kind, warm.kind, FACTS["new"]) == ("adopted", "warm", str(NEW))
STUCK = [m["temperature_C"] for _, m in traffic if (m["model"], m["id"]) == ("Nexus-TH", OLD)][-1]     # the last word of 37


def num(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


def deg(v):
    return f"{v:.1f} °C".replace("-", "\u2212")


def line(points):
    return "M" + "L".join(f"{num(x)} {num(y)}" for x, y in points)


def text(x, y, s, fill, size=22, extra=""):
    return f'<text x="{num(x)}" y="{num(y)}" fill="{fill}" font-size="{size}" {extra}>{s}</text>'


def tick(x, y, colour):
    return f'<path d="M{x} {y - 8}l6 7l11 -15" fill="none" stroke="{colour}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'


def cross(x, y, colour):
    return f'<path d="M{x} {y - 15}l13 13m0 -13l-13 13" fill="none" stroke="{colour}" stroke-width="3" stroke-linecap="round"/>'


def sweep(x0, x1, y0, y1, drawn, colour, loop=16, go=8):
    """What `drawn` shows appears from left to right, like time passing; a pale copy always stays. Starts complete."""
    end, out = 100 * go / loop, 97
    style = (f"@keyframes w{{0%{{transform:translateX({num(x0 - x1)}px)}}{end:g}%,to{{transform:none}}}}"
             f"@keyframes o{{0%{{opacity:0}}1%,{end - 1:g}%{{opacity:.7}}{end:g}%,to{{opacity:0}}}}@keyframes f{{0%,{out}%{{opacity:1}}to{{opacity:0}}}}"
             f"#wr,#wc,#wo,#wf{{animation:{loop}s linear -{go + 1}s infinite}}#wr,#wc{{animation-name:w}}#wo{{animation-name:o}}#wf{{animation-name:f}}")
    body = (f'<defs><clipPath id="cl"><rect id="wr" x="{num(x0)}" y="{num(y0)}" width="{num(x1 - x0)}" height="{num(y1 - y0)}"/></clipPath></defs>'
            f'<g opacity=".25"><use href="#dr"/></g><g id="wf"><g clip-path="url(#cl)"><g id="dr">{drawn}</g></g></g>'
            f'<g id="wo" opacity="0"><path id="wc" d="M{num(x1)} {num(y0)}V{num(y1)}" stroke="{colour}" stroke-width="2"/></g>')
    return style, body


def page(name, theme, h, title, style, body):
    (HERE / f"{name}-{theme}.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 {h}" role="img" aria-labelledby="t"><title id="t">{title}</title><style>'
        "text{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;white-space:pre}"
        f"{style}@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}</style>"
        f'<rect width="1200" height="{h}" rx="18" fill="{THEMES[theme]["bg"]}"/>{body}</svg>\n')


# ---------------------------------------------------------------- handover
def handover(theme):
    c = THEMES[theme]
    start, end = BATTERY - 14 * MINUTE, BATTERY + 24 * MINUTE
    x = lambda t: 214 + (t - start) * 560 / (end - start)
    heard = lambda who, channel: [t for t, m in traffic if (m["model"], m["id"], m["channel"] if "channel" in m else 0) == ("Nexus-TH", who, channel)]
    value = lambda who, channel: [m["temperature_C"] for t, m in traffic if (m["model"], m["id"]) == ("Nexus-TH", who) and t <= adopted.at][-1]
    rows = [(OLD, 1, "went quiet", None), (NEW, 1, "fits", True), (66, 1, f"{deg(value(66, 1))}: too warm", False),
            (151, 1, "was there before", False), (12, 3, "on another channel", False)]
    last = heard(OLD, 1)[-1]
    body = text(48, 58, f"{OLD} went quiet. Which number is it now?", c["text"], 28)
    body += text(48, 92, "simulated; one dot per message received, all from the same model of probe", c["muted"], 20)
    top, step = 176, 58
    bottom = top + step * 4 + 34
    drawn = f'<rect x="{num(x(last))}" y="{top - 34}" width="{num(x(adopted.at) - x(last))}" height="{bottom - top + 34}" fill="{c["second"]}" fill-opacity=".10"/>'
    drawn += f'<path d="M{num(x(adopted.at))} {top - 34}V{bottom}" stroke="{c["signal"]}" stroke-width="2.5"/>'
    for i, (who, channel, why, good) in enumerate(rows):
        py = top + i * step
        colour = c["signal"] if good else c["text"] if good is None else c["muted"]
        body += f'<path d="M214 {py}H774" stroke="{c["hair"]}" stroke-width="1.5"/>'
        body += text(48, py + 8, f"{who}", colour, 26) + text(118, py + 7, f"ch {channel}", c["muted"], 20)
        drawn += "".join(f'<circle cx="{num(x(t))}" cy="{py}" r="5" fill="{colour}"/>' for t in heard(who, channel) if start <= t < end)
        body += (tick if good else cross)(808, py + 8, colour) if good is not None else ""
        body += text(836 if good is not None else 808, py + 8, why, colour if good is not False else c["muted"], 22)
    style, moving = sweep(208, 780, top - 36, bottom + 2, drawn, c["text"])
    body += moving
    for t, words, extra in ((last, f"{clock(last)} silence", MID), (adopted.at, f"{clock(adopted.at)} decision", MID)):
        body += text(x(t), bottom + 30, words, c["text"], 20, extra)

    y0 = bottom + 82
    boxes = [("exactly one fits", ["it takes the name,", "and says so"], c["signal"]), ("several, or a doubt", ["a person is asked"], c["second"]),
             ("nobody new", ["the silence alert,", "and nothing else"], c["text"])]
    for i, (head, words, colour) in enumerate(boxes):
        px = 48 + i * 376
        body += f'<rect x="{px}" y="{y0}" width="352" height="138" rx="10" fill="{c["panel"]}" stroke="{c["hair"]}" stroke-width="2"/>'
        body += f'<path d="M{px + 22} {y0 + 24}h34" stroke="{colour}" stroke-width="4"/>'
        body += text(px + 22, y0 + 62, head, c["text"], 24) + "".join(text(px + 22, y0 + 94 + 27 * k, w, c["muted"], 21) for k, w in enumerate(words))
    page("handover", theme, round(y0 + 138 + 44), "How cold-watch chooses between the strangers that share a model with the silent probe", style, body)


# ---------------------------------------------------------------- day
def day(theme):
    c = THEMES[theme]
    x = lambda t: 110 + t * 1040 / (24 * HOUR)
    y = lambda v: 190 + (0 - v) * 15
    body = text(48, 58, "Freezer_1 for 24 hours".replace("F", "f", 1), c["text"], 28)
    body += text(48, 92, "simulated; the median of the last five readings, in °C", c["muted"], 20)
    body += f'<path d="M48 124h40" stroke="{c["signal"]}" stroke-width="4"/>' + text(100, 131, "cold-watch", c["text"], 22)
    body += f'<path d="M300 124h40" stroke="{c["second"]}" stroke-width="4" stroke-dasharray="10 6"/>' + text(352, 131, f"a screen that only knows {OLD}", c["text"], 22)
    for v in (0, -5, -10, -15, -20):
        body += f'<path d="M110 {num(y(v))}H1150" stroke="{c["hair"]}" stroke-width="1.5"/>' + text(96, y(v) + 7, f"{v}".replace("-", "\u2212"), c["muted"], 20, END)
    floor = y(-24)
    for h in range(0, 25, 4):
        body += text(x(h * HOUR), floor + 34, f"{h} h", c["muted"], 20, MID)
    drawn = f'<rect x="{num(x(warm.at))}" y="{num(y(0))}" width="{num(1150 - x(warm.at))}" height="{num(floor - y(0))}" fill="{c["signal"]}" fill-opacity=".10"/>'
    body += f'<path d="M110 {num(y(-12))}H1150" stroke="{c["text"]}" stroke-width="2" stroke-dasharray="2 7"/>' + text(118, y(-12) - 10, "limit \u221212", c["text"], 20)

    curve, seen = [], None
    for t, v in shown:
        if v is not None and (seen is None or t - seen >= 3 * MINUTE):
            curve.append((x(t), y(v)))
            seen = t
    drawn += f'<path d="{line(curve)}" fill="none" stroke="{c["signal"]}" stroke-width="2.6" stroke-linejoin="round"/>'
    drawn += f'<path d="M{num(x(BATTERY))} {num(y(STUCK))}H1150" stroke="{c["second"]}" stroke-width="4" stroke-dasharray="10 6"/>'
    final = [v for _, v in shown if v is not None][-1]
    body += text(1146, y(STUCK) - 14, f"still says {deg(STUCK)}", c["second"], 22, END)
    drawn += f'<circle cx="{num(x(warm.at))}" cy="{num(y(warm.detail["temp"]))}" r="8" fill="{c["signal"]}" stroke="{c["bg"]}" stroke-width="3"/>'
    drawn += text(x(warm.at) + 12, y(0) + 28, "alert", c["signal"], 24) + text(1146, y(final) - 18, deg(final), c["signal"], 22, END)

    style, moving = sweep(110, 1152, y(0) - 4, floor + 4, drawn, c["text"])
    body += moving
    foot = floor + 82
    peak = max(v for t, v in shown if v is not None and DOOR <= t < DOOR + HOUR)
    for t, head, words in ((DOOR, "door open", f"{deg(peak)}, no alert"), (BATTERY, "new battery", f"{OLD} becomes {NEW}"),
                           (FAILURE, "compressor stops", f"alert after {clock(warm.at - FAILURE).lstrip('0').replace(':', ' h ')}")):
        body += f'<path d="M{num(x(t))} {num(floor + 48)}V{num(foot - 20)}M{num(x(t))} {num(y(0))}V{num(floor + 8)}" stroke="{c["muted"]}" stroke-width="1.5" stroke-dasharray="3 5"/>'
        body += text(x(t), foot, head, c["text"], 22) + text(x(t), foot + 28, words, c["muted"], 19)
    page("day", theme, round(foot + 62), "A day in the simulator: the door causes no alert, the failure does, and the old ID would have hidden it", style, body)
    return dict(peak=peak, stuck=STUCK, final=final, alert=clock(warm.at))


if __name__ == "__main__":
    for theme in THEMES:
        handover(theme)
        info = day(theme)
    print(info, FACTS)
