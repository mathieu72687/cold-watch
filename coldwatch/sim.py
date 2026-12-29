"""Synthetic traffic: a freezer, a fridge, their probes, and everybody else's devices.

    python3 -m coldwatch.sim                 the story: 24 hours, what cold-watch says about them
    python3 -m coldwatch.sim --messages      the same 24 hours, as rtl_433-style JSON lines
    python3 -m coldwatch.sim --trials 1000   1,000 battery changes among random neighbours

Nothing here was recorded. The freezer is a toy: two masses, the air and the food.
"""
from __future__ import annotations

import argparse
import json
import random
from dataclasses import dataclass
from typing import Callable

from .core import Probe, Watch

MINUTE, HOUR = 60, 3600
STEP = 10            # seconds, for the thermal model
ROOM = 21.0


def cold_box(hours, target, doors=(), fails_at=None, out=None):
    """Temperature read by a probe in a freezer or a fridge, every STEP seconds.

    doors: (start, seconds) of each opening. fails_at: the compressor stops for good.
    out: (start, end) of the time the probe spends in the room, for its battery."""
    air = food = probe = target
    on, temps = False, []
    for i in range(int(hours * HOUR / STEP) + 1):
        t, dt = i * STEP, STEP / MINUTE
        on = air > target - 1.5 if on else air > target + 1.5
        if fails_at is not None and t >= fails_at:
            on = False
        door = any(a <= t < a + s for a, s in doors)
        cooling = 0.024 * (ROOM - target) if on else 0
        air += dt * ((food - air) / 6 + (ROOM - air) / 120 + (ROOM - air) / 3 * door - cooling)
        food += dt * (air - food) / 60
        around = ROOM if out and out[0] <= t < out[1] else air
        probe += dt * (around - probe) / 3
        temps.append(probe)
    return lambda t: temps[min(int(t / STEP), len(temps) - 1)]


@dataclass
class Device:
    model: str
    channel: object
    id: object
    temp: Callable[[float], float]      # of the time, in seconds
    rssi: float
    start: float = 0
    stop: float = 1e9
    period: float = 57
    lost: float = 0.1                   # share of the messages that nobody receives


def messages(devices, seconds, rnd):
    """Every message received, in order: (time, dict)."""
    out = []
    for d in devices:
        t = d.start + rnd.uniform(0, d.period)
        while t < min(d.stop, seconds):
            if rnd.random() >= d.lost:
                m = {"model": d.model, "id": d.id}
                if d.channel is not None:
                    m["channel"] = d.channel
                out.append((t, {**m, "battery_ok": 1, "temperature_C": round(d.temp(t) + rnd.gauss(0, 0.1), 1),
                                "rssi": round(d.rssi + rnd.gauss(0, 1.5), 1)}))
            t += d.period + rnd.uniform(-0.5, 0.5)
    return sorted(out, key=lambda m: m[0])


# ---------------------------------------------------------------- the story

DOOR, BATTERY, FAILURE = 3 * HOUR, 8 * HOUR, 13 * HOUR
OUT = 5 * MINUTE                        # the time a battery change takes
OLD, NEW = 37, 204


def story(seed=8):
    """24 hours. Returns the watch, the devices and the messages."""
    rnd = random.Random(seed)
    freezer = cold_box(24, -20, doors=[(DOOR, 150)], fails_at=FAILURE, out=(BATTERY, BATTERY + OUT))
    fridge = cold_box(24, 4, doors=[(h * HOUR, 60) for h in (2, 5, 9, 16)])
    flat = lambda c: lambda t: c
    ours = [
        Device("Nexus-TH", 1, OLD, freezer, -58, stop=BATTERY),
        Device("Nexus-TH", 1, NEW, freezer, -58, start=BATTERY + 1 * MINUTE),
        Device("Nexus-TH", 2, 90, fridge, -64),
    ]
    neighbours = [
        Device("Nexus-TH", 1, 151, flat(-18.5), -79),                              # a freezer, there from the start
        Device("Nexus-TH", 1, 66, flat(19.5), -71, start=BATTERY + 4 * MINUTE),    # a room, switched on at the worst moment
        Device("Nexus-TH", 3, 12, flat(-19.8), -60, start=BATTERY + 6 * MINUTE),   # everything right but the channel
    ]
    for _ in range(40):
        neighbours.append(Device(rnd.choice(["Prologue-TH", "inFactory-TH", "Bresser-3CH"]), rnd.randint(1, 3), rnd.randrange(256),
                                 flat(rnd.uniform(-5, 24)), rnd.uniform(-95, -60), lost=rnd.uniform(0.1, 0.9)))
    for _ in range(300):                                                           # tyres: heard while a car drives past
        t = rnd.uniform(0, 24 * HOUR)
        neighbours.append(Device("Toyota", None, f"{rnd.randrange(1 << 32):08x}", flat(rnd.uniform(5, 40)), -90, t, t + 90))
    watch = Watch([Probe("freezer_1", "Nexus-TH", 1, OLD, high=-12), Probe("fridge_1", "Nexus-TH", 2, 90, high=8)])
    return watch, ours + neighbours, messages(ours + neighbours, 24 * HOUR, rnd), freezer


def play(watch, traffic, until, look=None):
    """Feeds the messages, and ticks every 30 seconds, as the real program does."""
    events, tick = [], 0
    for t, m in traffic:
        while tick < t:
            events += watch.tick(tick)
            if look:
                look(tick)
            tick += 30
        events += watch.feed(m, t)
    while tick < until:
        events += watch.tick(tick)
        if look:
            look(tick)
        tick += 30
    return events


def clock(t):
    return f"{int(t // HOUR):02d}:{int(t % HOUR // MINUTE):02d}"


def describe(e):
    d = e.detail
    signal = lambda v: "?" if v is None else f"{v:.0f} dB"
    return {
        "adopted": lambda: f"{d['old']} is now called {d['new']}: {d['temp_before']:.1f} then {d['temp']:.1f} °C, "
                           f"{signal(d['rssi_before'])} then {signal(d['rssi'])}",
        "ask": lambda: f"is it {d['new']}? {d['temp']:.1f} °C, {d['temp_before']:.1f} °C before: {d['why']}",
        "returned": lambda: f"{d['id']} is back, so {d['wrong']} was somebody else",
        "warm": lambda: f"{d['temp']:.1f} °C, too warm since {clock(d['since'])}",
        "warm_over": lambda: f"cold again, {d['temp']:.1f} °C",
        "silent": lambda: f"nothing from {d['id']} any more" + ("" if d["last"] is None else f", last value {d['last']:.1f} °C"),
        "silent_over": lambda: f"heard again, {d['temp']:.1f} °C",
        "receiver": lambda: "the receiver hears nobody",
        "receiver_over": lambda: "the receiver hears again",
    }[e.kind]()


# ---------------------------------------------------------------- many battery changes

def trial(rnd):
    """One probe goes quiet among random neighbours. Returns (what cold-watch did, what the simple rule did).

    The simple rule: the first new ID with the same model and channel is the probe."""
    hour = rnd.uniform(1, 2) * HOUR
    level = rnd.uniform(-24, -16)
    out = rnd.uniform(1, 8) * MINUTE
    dead = rnd.random() < 0.2                                   # it never comes back
    wave = rnd.uniform(0, 6)

    def temp(t):
        inside = level + 1.5 * _triangle(t / (40 * MINUTE) + wave)
        if t < hour:
            return inside
        warmed = (ROOM - inside) * (1 - 2.718 ** (-min(t - hour, out) / (3 * MINUTE)))
        return inside + warmed * 2.718 ** (-max(0, t - hour - out) / (5 * MINUTE))

    ids = rnd.sample(range(256), 9)
    rssi = rnd.uniform(-85, -50)
    devices = [Device("Nexus-TH", 1, ids[0], temp, rssi, stop=hour, lost=0.2)]
    if not dead:
        devices.append(Device("Nexus-TH", 1, ids[1], temp, rssi + rnd.gauss(0, 3), start=hour + min(out, MINUTE), lost=0.2))
    places = [lambda: rnd.uniform(17, 25), lambda: rnd.uniform(-5, 15), lambda: rnd.uniform(2, 7), lambda: rnd.uniform(-24, -16)]
    for i in range(rnd.randint(0, 3) + rnd.randint(0, 2)):      # some were there before, some arrive during the three hours
        c = rnd.choice(places)()
        start = 0 if rnd.random() < 0.6 else hour + rnd.uniform(-30, 120) * MINUTE
        devices.append(Device("Nexus-TH", 1, ids[2 + i], lambda t, c=c: c, rnd.uniform(-95, -50), start=max(0, start), lost=rnd.uniform(0.1, 0.8)))

    watch = Watch([Probe("freezer_1", "Nexus-TH", 1, ids[0], high=level + 8)])
    traffic = messages(devices, hour + 3 * HOUR, rnd)
    events = play(watch, traffic, hour + 3 * HOUR)

    seen, simple = set(), None
    for t, m in traffic:
        if t > hour and m["id"] not in seen:
            simple = m["id"]
            break
        seen.add(m["id"])
    right = None if dead else str(ids[1])
    now = watch.probes["freezer_1"].id
    if now != str(ids[0]):
        ours = "right" if now == right else "wrong"
    else:
        ours = "asked" if any(e.kind == "ask" for e in events) else "alert only"
        assert any(e.kind in ("silent", "receiver") for e in events)     # never quiet about it
    return ours, "alert only" if simple is None else "right" if str(simple) == right else "wrong", dead


def _triangle(x):
    x %= 1
    return 4 * abs(x - 0.5) - 1


def trials(n, seed=1):
    """{(rule, probe came back or not): {outcome: count}}"""
    rnd, table = random.Random(seed), {}
    for _ in range(n):
        ours, simple, dead = trial(rnd)
        for rule, outcome in (("cold-watch", ours), ("simple rule", simple)):
            row = table.setdefault((rule, "died" if dead else "came back"), {})
            row[outcome] = row.get(outcome, 0) + 1
    return table


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--messages", action="store_true")
    ap.add_argument("--trials", type=int)
    ap.add_argument("--seed", type=int, default=2, help="of the trials (the rules were adjusted on seed 1)")
    args = ap.parse_args()
    if args.trials:
        table = trials(args.trials, args.seed)
        names = ["right", "asked", "alert only", "wrong"]
        print(f"{'':32}" + "".join(f"{n:>15}" for n in names))
        for (rule, fate), row in sorted(table.items()):
            print(f"{rule + ', the probe ' + fate:32}" + "".join(f"{row.get(n, 0):15}" for n in names))
        return
    watch, devices, traffic, _ = story()
    if args.messages:
        for t, m in traffic:
            print(json.dumps({"time": round(t, 1), **m}))
        return
    for e in play(watch, traffic, 24 * HOUR):
        print(f"{clock(e.at)}  {e.probe:10} {e.kind:12} {describe(e)}")
    print(f"\n{len(traffic):,} messages from {len({(m['model'], m.get('channel'), m['id']) for _, m in traffic})} IDs, 3 of them ours")


if __name__ == "__main__":
    main()
