"""Draws the pictures of the README from the simulator's story: python3 docs/img/draw.py

hero-*.svg      the two hours around the battery change: 37 goes quiet, 204 takes over
handover-*.svg  why it is 204 and none of the others
day-*.svg       the whole story: a door, a battery, a failure
letters.json    display text (typeface: Archivo, SIL Open Font License) as outlines: no font to load
"""
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from coldwatch import sim  # noqa: E402
from coldwatch.sim import BATTERY, DOOR, FAILURE, HOUR, MINUTE, NEW, OLD, clock  # noqa: E402

LETTERS = json.loads((HERE / "letters.json").read_text())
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


def letters(name, x, y, fill, extra=""):
    return f'<path transform="translate({num(x)} {num(y)})" fill="{fill}" d="{LETTERS[name]["d"]}" {extra}/>'


def tick(x, y, colour):
    return f'<path d="M{x} {y - 8}l6 7l11 -15" fill="none" stroke="{colour}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'


def cross(x, y, colour):
    return f'<path d="M{x} {y - 15}l13 13m0 -13l-13 13" fill="none" stroke="{colour}" stroke-width="3" stroke-linecap="round"/>'


def page(name, theme, h, title, style, body):
    (HERE / f"{name}-{theme}.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 {h}" role="img" aria-labelledby="t"><title id="t">{title}</title><style>'
        "text{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;white-space:pre}"
        f"{style}@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}</style>"
        f'<rect width="1200" height="{h}" rx="18" fill="{THEMES[theme]["bg"]}"/>{body}</svg>\n')


# ---------------------------------------------------------------- hero
LOOP = 14
CLOCK = f"{LOOP}s -10.4s infinite"           # it opens on the finished picture, then tells the story


def hero(theme):
    c, rnd = THEMES[theme], random.Random(3)
    start, end = BATTERY - 45 * MINUTE, BATTERY + 60 * MINUTE
    x = lambda t: 60 + (t - start) * 1080 / (end - start)
    y = lambda v: 392 + (22 - v) * 3.7
    said = lambda who: [(x(t), y(m["temperature_C"])) for t, m in traffic
                        if (m["model"], m["id"]) == ("Nexus-TH", who) and start <= t < end]
    old, new = said(OLD), said(NEW)
    x_new, x_yes = new[0][0], x(adopted.at)

    # When things happen in the loop, in seconds. The film slows down for the 14 minutes that matter.
    quiet, born, yes, done = 2.4, 3.6, 8.2, 10.4
    at = lambda s: s / LOOP
    fade = lambda name, s: (f"@keyframes {name}{{0%,{num(100 * at(s))}%{{opacity:0}}{num(100 * at(s + .5))}%,97%{{opacity:1}}100%{{opacity:0}}}}"
                                   f".{name}{{animation:{name} {CLOCK} ease-in-out}}")
    style = fade("yes", yes) + fade("born", born) + fade("quiet", quiet)
    # Things that go away once 204 has the name (they are absent from the still picture).
    style += f"@keyframes live{{0%,{num(100 * at(quiet))}%{{opacity:1}}{num(100 * at(quiet + .5))}%,97%{{opacity:0}}100%{{opacity:1}}}}.live{{opacity:0;animation:live {CLOCK}}}"
    style += f"@keyframes asking{{0%,{num(100 * at(born))}%{{opacity:0}}{num(100 * at(born + .5))}%,{num(100 * at(yes))}%{{opacity:1}}{num(100 * at(yes + .5))}%,100%{{opacity:0}}}}.asking{{opacity:0;animation:asking {CLOCK}}}"
    # The cover hides the future and moves right.
    stops = [(0, 60), (at(quiet), old[-1][0] + 4), (at(born), x_new - 6), (at(yes), x_yes), (at(done), 1150), (1, 1150)]
    style += "@keyframes pen{" + "".join(f"{num(100 * k)}%{{transform:translateX({num(v)}px)}}" for k, v in stops) + "}"
    style += f".pen{{transform:translateX(1150px);animation:pen {CLOCK} linear}}"
    move = 640 - 60
    style += (f"@keyframes name{{0%,{num(100 * at(yes))}%{{transform:translateX(-{move}px)}}{num(100 * at(yes + 1.1))}%,97%{{transform:none}}100%{{transform:translateX(-{move}px)}}}}"
              f".name{{animation:name {CLOCK} cubic-bezier(.5,0,.2,1)}}")
    checks = [("same model and channel", born + .7), (f"born after {OLD} went quiet", born + 1.6),
              (f"{FACTS['rssi']:.0f} dB, was {FACTS['rssi_before']:.0f} dB".replace("-", "\u2212"), born + 2.5),
              (f"{deg(FACTS['temp'])}, was {deg(FACTS['temp_before'])}", yes - .9), ("nobody else fits", yes - .4), (f"{NEW} is freezer_1", yes)]
    style += "".join(fade(f"k{i}", when) for i, (_, when) in enumerate(checks))

    # The crowd: IDs of the other devices heard during these two hours.
    ids = sorted({str(m["id"]) for t, m in traffic if start <= t < end and m["model"] in ("Prologue-TH", "inFactory-TH", "Bresser-3CH")} - {str(OLD), str(NEW)})
    rnd.shuffle(ids)
    spots = [(px, py) for py in (60, 104, 148) for px in range(850, 1150, 78)] + [(px, py) for py in (206, 250, 294, 338) for px in range(262, 600, 78)] \
        + [(px, py) for py in (206, 250, 294, 338) for px in range(900, 1150, 78)]
    style += f"@keyframes far{{0%,100%{{opacity:.28}}12%{{opacity:.95}}30%{{opacity:.28}}}}.far{{opacity:.5;animation:far {num(LOOP / 2)}s ease-in-out infinite}}"
    crowd = ""
    for who, (px, py) in zip(ids, rnd.sample(spots, min(len(ids), len(spots)))):
        crowd += text(px + rnd.uniform(-14, 14), py + rnd.uniform(-9, 9), who, c["muted"], 20,
                      f'class="far" style="animation-delay:-{num(rnd.uniform(0, LOOP / 2))}s"')

    dots = lambda pts, colour: "".join(f'<circle cx="{num(a)}" cy="{num(b)}" r="3.4"/>' for a, b in pts).join([f'<g fill="{colour}">', "</g>"])
    trace = lambda pts, colour: f'<path d="{line(pts)}" fill="none" stroke="{colour}" stroke-width="2" stroke-opacity=".55"/>' + dots(pts, colour)
    body = crowd + letters("Who is 204?", 52, 132, c["text"])
    body += trace(old, c["muted"]) + f'<g class="live">{trace(old, c["signal"])}</g>'
    body += trace(new, c["muted"]) + f'<g class="yes">{trace(new, c["signal"])}</g>'
    body += f'<rect class="pen" x="0" y="372" width="1200" height="200" fill="{c["bg"]}"/>'
    body += "".join(f'<path d="M60 {num(y(v))}H1140" stroke="{c["hair"]}" stroke-width="1.5"/>' + text(1140, y(v) - 8, deg(v).replace(".0", ""), c["muted"], 20, END) for v in (20, 0))
    body += text(60, y(20) - 8, f"simulated, {(end - start) // MINUTE} minutes", c["muted"], 20)
    body += letters("37", 52, 300, c["muted"]) + letters("37", 52, 300, c["signal"], 'class="live"')
    body += f'<g class="born">{letters("204", 634, 300, c["muted"])}</g>' + letters("204", 634, 300, c["signal"], 'class="yes"')
    body += f'<g class="name"><rect x="632" y="316" width="146" height="34" fill="{c["bg"]}"/>{text(640, 340, "freezer_1", c["text"], 24)}</g>' + text(60, 340, "silent", c["muted"], 24, 'class="yes"')
    body += text(640, 340, "a stranger", c["muted"], 24, 'class="asking"')
    gap = (old[-1][0] + new[0][0]) / 2
    body += f'<g class="quiet">{text(gap - 20, 440, "new battery", c["text"], 22, END)}<path d="M{num(gap - 12)} 433H{num(gap)}V{num(y(-20))}" fill="none" stroke="{c["text"]}" stroke-width="1.5" stroke-dasharray="3 6"/></g>'
    for i, (words, _) in enumerate(checks):
        px, py = 60 + (i % 3) * 384, 622 + (i // 3) * 42
        last = i == 5
        body += f'<g class="k{i}">{tick(px, py, c["signal"] if last else c["second"])}{text(px + 28, py, words, c["signal"] if last else c["text"], 22)}</g>'
    page("hero", theme, 696, "A freezer probe gets a new battery and comes back under another number. cold-watch recognises it", style, body)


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
    body = text(48, 58, f"{OLD} went quiet. Which stranger is it now?", c["text"], 28)
    body += text(48, 92, "simulated; one dot per message received, all from the same model of probe", c["muted"], 20)
    top, step = 176, 58
    bottom = top + step * 4 + 34
    body += f'<rect x="{num(x(last))}" y="{top - 34}" width="{num(x(adopted.at) - x(last))}" height="{bottom - top + 34}" fill="{c["second"]}" fill-opacity=".10"/>'
    body += f'<path d="M{num(x(adopted.at))} {top - 34}V{bottom}" stroke="{c["signal"]}" stroke-width="2.5"/>'
    for i, (who, channel, why, good) in enumerate(rows):
        py = top + i * step
        colour = c["signal"] if good else c["text"] if good is None else c["muted"]
        body += f'<path d="M214 {py}H774" stroke="{c["hair"]}" stroke-width="1.5"/>'
        body += text(48, py + 8, f"{who}", colour, 26) + text(118, py + 7, f"ch {channel}", c["muted"], 20)
        body += "".join(f'<circle cx="{num(x(t))}" cy="{py}" r="5" fill="{colour}"/>' for t in heard(who, channel) if start <= t < end)
        body += (tick if good else cross)(808, py + 8, colour) if good is not None else ""
        body += text(836 if good is not None else 808, py + 8, why, colour if good is not False else c["muted"], 22)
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
    page("handover", theme, round(y0 + 138 + 44), "How cold-watch chooses between the strangers that share a model with the silent probe", "", body)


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
    body += f'<rect x="{num(x(warm.at))}" y="{num(y(0))}" width="{num(1150 - x(warm.at))}" height="{num(floor - y(0))}" fill="{c["signal"]}" fill-opacity=".10"/>'
    body += f'<path d="M110 {num(y(-12))}H1150" stroke="{c["text"]}" stroke-width="2" stroke-dasharray="2 7"/>' + text(118, y(-12) - 10, "limit \u221212", c["text"], 20)

    curve, seen = [], None
    for t, v in shown:
        if v is not None and (seen is None or t - seen >= 3 * MINUTE):
            curve.append((x(t), y(v)))
            seen = t
    body += f'<path d="{line(curve)}" fill="none" stroke="{c["signal"]}" stroke-width="2.6" stroke-linejoin="round"/>'
    body += f'<path d="M{num(x(BATTERY))} {num(y(STUCK))}H1150" stroke="{c["second"]}" stroke-width="4" stroke-dasharray="10 6"/>'
    final = [v for _, v in shown if v is not None][-1]
    body += text(1146, y(STUCK) - 14, f"still says {deg(STUCK)}", c["second"], 22, END)
    body += f'<circle cx="{num(x(warm.at))}" cy="{num(y(warm.detail["temp"]))}" r="8" fill="{c["signal"]}" stroke="{c["bg"]}" stroke-width="3"/>'
    body += text(x(warm.at) + 12, y(0) + 28, "alert", c["signal"], 24) + text(1146, y(final) - 18, deg(final), c["signal"], 22, END)

    foot = floor + 82
    peak = max(v for t, v in shown if v is not None and DOOR <= t < DOOR + HOUR)
    for t, head, words in ((DOOR, "door open", f"{deg(peak)}, no alert"), (BATTERY, "new battery", f"{OLD} becomes {NEW}"),
                           (FAILURE, "compressor stops", f"alert after {clock(warm.at - FAILURE).lstrip('0').replace(':', ' h ')}")):
        body += f'<path d="M{num(x(t))} {num(floor + 48)}V{num(foot - 20)}M{num(x(t))} {num(y(0))}V{num(floor + 8)}" stroke="{c["muted"]}" stroke-width="1.5" stroke-dasharray="3 5"/>'
        body += text(x(t), foot, head, c["text"], 22) + text(x(t), foot + 28, words, c["muted"], 19)
    page("day", theme, round(foot + 62), "A day in the simulator: the door causes no alert, the failure does, and the old ID would have hidden it", "", body)
    return dict(peak=peak, stuck=STUCK, final=final, alert=clock(warm.at))


if __name__ == "__main__":
    for theme in THEMES:
        hero(theme)
        handover(theme)
        info = day(theme)
    print(info, FACTS)
