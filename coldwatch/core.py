"""Follows each probe by what it is, not only by the ID it sends.

No clock, no network, no thread: the caller gives every message and the time, in seconds.
So a whole day can be tested in a second.
"""
from __future__ import annotations

import json
from collections import Counter, deque
from dataclasses import dataclass, field
from statistics import median
from typing import NamedTuple, Optional


class Event(NamedTuple):
    kind: str      # warm, warm_over, silent, silent_over, adopted, ask, returned, receiver, receiver_over
    at: float
    probe: str     # empty for the receiver
    detail: dict


class Reading(NamedTuple):
    model: str
    channel: Optional[str]
    id: str
    temp: float
    rssi: Optional[float]


@dataclass
class Rules:
    """When a stranger may take the name of a probe that went quiet."""
    quiet: float = 600          # the old ID has said nothing for this long
    observed: float = 600       # the new ID has been heard for this long...
    messages: int = 5           # ...and this many times
    swap: float = 1800          # a battery change is quick: an ID born later than this is only proposed
    temp_gap: float = 3.0       # °C, from the last known temperature
    rssi_gap: float = 12.0      # dB, from the usual signal strength
    ask_after: float = 1800     # still in doubt: ask a person
    undo_for: float = 86400     # the old ID may come back during this time
    repeat: float = 5           # the same message sent twice in a row counts once
    forget: float = 7 * 86400   # drop a stranger not heard for this long
    receiver: float = 600       # no message from anybody: the receiver is the problem


@dataclass
class Probe:
    name: str
    model: str
    channel: Optional[str]
    id: str
    high: float                    # °C, too warm above this
    hysteresis: float = 2.0        # it must fall this far below `high` to be cold again
    delay: float = 1800            # too warm for this long before the alert
    silent_after: float = 1200     # no reading for this long before the alert
    # what has been learnt so far
    temps: deque = field(default_factory=lambda: deque(maxlen=5))
    rssi: Optional[float] = None   # slow average
    last_seen: Optional[float] = None
    warm_since: Optional[float] = None
    warm: bool = False
    silent: bool = False
    previous: Optional[str] = None  # the ID it had before an automatic change
    adopted_at: float = 0
    born: float = 0                 # when the current ID was first heard
    configured: Optional[str] = None  # the ID in the settings file

    @property
    def place(self):
        return self.model, self.channel

    @property
    def smooth(self):
        """Median of the last five readings: one absurd value changes nothing."""
        return median(self.temps) if self.temps else None


@dataclass
class Stranger:
    """An unknown ID that shares the model and channel of a probe."""
    model: str
    channel: Optional[str]
    id: str
    first_seen: float
    last_seen: float = 0
    count: int = 0
    readings: deque = field(default_factory=lambda: deque(maxlen=60))  # (time, temp, rssi)

    @property
    def smooth(self):
        return median(r[1] for r in list(self.readings)[-5:])

    @property
    def rssi(self):
        known = [r[2] for r in self.readings if r[2] is not None]
        return median(known) if known else None


def parse(message) -> Optional[Reading]:
    """An rtl_433 message, as JSON text or as a dict. None if it isn't a usable temperature."""
    if isinstance(message, (str, bytes)):
        try:
            message = json.loads(message)
        except ValueError:
            return None
    if not isinstance(message, dict) or "model" not in message or message.get("id") is None:
        return None
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    temp, rssi, channel = message.get("temperature_C"), message.get("rssi"), message.get("channel")
    if not number(temp) or not -60 <= temp <= 70:      # also refuses NaN
        return None
    return Reading(str(message["model"]), None if channel is None else str(channel), str(message["id"]),
                   float(temp), float(rssi) if number(rssi) else None)


class Watch:
    def __init__(self, probes, rules=None):
        self.rules = rules or Rules()
        self.probes = {}
        for p in probes:
            p.id, p.channel = str(p.id), None if p.channel is None else str(p.channel)
            p.configured = p.id
            if p.name in self.probes or any((p.place, p.id) == (q.place, q.id) for q in self.probes.values()):
                raise ValueError(f"{p.name}: the same name or the same ID twice")
            self.probes[p.name] = p
        self.strangers = {}             # (model, channel, id) -> Stranger
        self.refused = set()            # (probe name, id): never propose again
        self.asked = set()              # (probe name, id): ask once
        self.foreign = 0                # messages from everything else
        self.listening_since = None     # start-up, or the end of a receiver failure
        self.last_any = None
        self.deaf = False

    # ------------------------------------------------------------ what comes in

    def feed(self, message, now) -> list:
        """One message from the air. Returns the events it causes."""
        events = []
        if self.listening_since is None:
            self.listening_since = now
        if self.deaf:                   # nobody could be heard: don't blame the probes for it
            self.deaf, self.listening_since = False, now
            events.append(Event("receiver_over", now, "", {}))
        self.last_any = now

        r = parse(message)
        if r is None:
            self.foreign += 1
            return events + self.tick(now)
        place = (r.model, r.channel)
        probe = next((p for p in self.probes.values() if (p.place, p.id) == (place, r.id)), None)
        if probe:
            if probe.last_seen is None or now - probe.last_seen >= self.rules.repeat:
                events += self._read(probe, now, r.temp, r.rssi)
        elif any(p.place == place for p in self.probes.values()):
            s = self.strangers.setdefault((*place, r.id), Stranger(*place, r.id, now))
            if not s.count or now - s.last_seen >= self.rules.repeat:
                s.last_seen, s.count = now, s.count + 1
                s.readings.append((now, r.temp, r.rssi))
        else:
            self.foreign += 1
        return events + self.tick(now)

    def tick(self, now) -> list:
        """Call it regularly: silence is noticed because time passes, not because a message arrives."""
        events = []
        if self.listening_since is None:
            self.listening_since = now
        if not self.deaf and now - max(self.listening_since, self.last_any or 0) >= self.rules.receiver:
            self.deaf = True
            events.append(Event("receiver", now, "", {}))
        if self.deaf:
            return events               # one alert for the receiver, not one per probe
        events += self._returns(now)
        events += self._handover(now)
        for p in self.probes.values():
            if not p.silent and self.quiet_for(p, now) >= p.silent_after:
                p.silent = True
                events.append(Event("silent", now, p.name, {"last": p.smooth, "id": p.id}))
        self.strangers = {k: s for k, s in self.strangers.items() if now - s.last_seen < self.rules.forget}
        return events

    def quiet_for(self, probe, now):
        return now - max(self.listening_since or 0, probe.last_seen or 0)

    def temperature(self, name, now):
        """The smoothed temperature, or None when it is too old to be believed."""
        p = self.probes[name]
        fresh = p.last_seen is not None and now - p.last_seen < p.silent_after
        return p.smooth if fresh and not self.deaf else None

    # ------------------------------------------------------------ one reading of a known probe

    def _read(self, p, at, temp, rssi):
        events = []
        if p.last_seen is not None and at - p.last_seen >= p.silent_after:
            p.temps.clear()             # don't mix yesterday's readings with today's
        p.temps.append(temp)
        p.last_seen = at
        if rssi is not None:
            p.rssi = rssi if p.rssi is None else p.rssi + (rssi - p.rssi) / 10
        if p.silent:
            p.silent = False
            events.append(Event("silent_over", at, p.name, {"temp": p.smooth}))

        if p.smooth > p.high:
            p.warm_since = at if p.warm_since is None else p.warm_since
        elif p.smooth < p.high - p.hysteresis:
            p.warm_since = None
            if p.warm:
                p.warm = False
                events.append(Event("warm_over", at, p.name, {"temp": p.smooth}))
        if p.warm_since is not None and not p.warm and at - p.warm_since >= p.delay:
            p.warm = True
            events.append(Event("warm", at, p.name, {"temp": p.smooth, "since": p.warm_since}))
        return events

    # ------------------------------------------------------------ the change of ID

    def _newcomers(self, p, now):
        """Same model, same channel, never heard before the probe went quiet, still talking."""
        return [s for s in self.strangers.values()
                if (s.model, s.channel) == p.place and s.first_seen > p.last_seen
                and now - s.last_seen < self.rules.quiet and (p.name, s.id) not in self.refused]

    def _fits(self, p, s):
        gap = None if p.rssi is None or s.rssi is None else abs(s.rssi - p.rssi)
        return abs(s.smooth - p.smooth) <= self.rules.temp_gap and (gap is None or gap <= self.rules.rssi_gap)

    def _handover(self, now):
        quiet = [p for p in self.probes.values() if p.last_seen is not None and self.quiet_for(p, now) >= self.rules.quiet]
        new = {p.name: self._newcomers(p, now) for p in quiet}
        fits = {p.name: [s for s in new[p.name] if self._fits(p, s)] for p in quiet}
        claims = Counter(id(s) for found in fits.values() for s in found)
        events = []
        for p in quiet:
            found = fits[p.name]
            if len(found) == 1 and claims[id(found[0])] == 1:      # one stranger for this probe, one probe for it
                s = found[0]
                heard_enough = s.count >= self.rules.messages and now - s.first_seen >= self.rules.observed
                if heard_enough and s.first_seen - p.last_seen <= self.rules.swap:
                    events += self._adopt(p, s, now, by="rules")
                    continue
            for s in new[p.name]:
                if (p.name, s.id) in self.asked or s.count < self.rules.messages or now - s.first_seen < self.rules.ask_after:
                    continue
                self.asked.add((p.name, s.id))
                if s not in found:
                    why = "the temperature or the signal doesn't match"
                elif claims[id(s)] > 1:
                    why = "several silent probes could be this one"
                elif len(found) > 1:
                    why = "several strangers could be this probe"
                else:
                    why = "it appeared long after the probe went quiet"
                events.append(Event("ask", now, p.name, {**self._compare(p, s), "why": why}))
        return events

    @staticmethod
    def _compare(p, s):
        return {"old": p.id, "new": s.id, "temp_before": p.smooth, "temp": s.smooth, "rssi_before": p.rssi, "rssi": s.rssi}

    def _adopt(self, p, s, now, by):
        events = [Event("adopted", now, p.name, {**self._compare(p, s), "by": by})]
        self.strangers.pop((s.model, s.channel, s.id), None)
        p.previous, p.adopted_at = (p.id, now) if by == "rules" else (None, now)
        p.id, p.born = s.id, s.first_seen
        p.rssi = None
        p.temps.clear()
        for reading in s.readings:      # what it said as a stranger was the probe's own temperature
            events += [e._replace(at=now) for e in self._read(p, *reading)]
        return events

    def _returns(self, now):
        """The old ID speaks again: the automatic change was a mistake. Undo it."""
        events = []
        for p in self.probes.values():
            if p.previous is None:
                continue
            if now - p.adopted_at > self.rules.undo_for:
                p.previous = None       # IDs are short: after a day, a stranger may draw the same number
                continue
            old = self.strangers.get((*p.place, p.previous))
            if old and old.count >= 3:
                wrong = Stranger(*p.place, p.id, p.born, p.last_seen, self.rules.messages, deque([(p.last_seen, p.smooth, p.rssi)], 60))
                self.strangers[(*p.place, p.id)] = wrong
                events.append(Event("returned", now, p.name, {"id": old.id, "wrong": p.id}))
                events += self._adopt(p, old, now, by="return")[1:]
        return events

    # ------------------------------------------------------------ what a person decides

    def confirm(self, name, new_id, now) -> list:
        """A person says: this ID is that probe."""
        p, new_id = self.probes[name], str(new_id)
        if any(q.place == p.place and q.id == new_id for q in self.probes.values()):
            raise ValueError(f"{new_id} is already the ID of a probe")
        s = self.strangers.get((*p.place, new_id))
        if s is None:
            raise ValueError(f"{new_id} has not been heard")
        self.refused.discard((name, new_id))
        return self._adopt(p, s, now, by="person") + self.tick(now)

    def refuse(self, name, new_id):
        """A person says: this ID is not that probe."""
        self.refused.add((self.probes[name].name, str(new_id)))

    def questions(self, name, now) -> list:
        """The strangers a person could still choose from for this probe."""
        p = self.probes[name]
        if p.last_seen is None or self.quiet_for(p, now) < self.rules.quiet:
            return []
        return [s for s in self._newcomers(p, now) if (name, s.id) in self.asked]

    # ------------------------------------------------------------ surviving a restart

    LEARNT = ("id", "rssi", "last_seen", "warm_since", "warm", "silent", "previous", "adopted_at", "born", "configured")

    def save(self) -> dict:
        """Without this, a restart would forget the new IDs, and take every old neighbour for a newcomer."""
        return {"probes": {p.name: {**{k: getattr(p, k) for k in self.LEARNT}, "temps": list(p.temps)} for p in self.probes.values()},
                "strangers": [{**vars(s), "readings": list(s.readings)} for s in self.strangers.values()],
                "refused": sorted(self.refused), "asked": sorted(self.asked)}

    def load(self, saved: dict):
        for name, learnt in saved["probes"].items():
            p = self.probes.get(name)
            if p and p.configured == learnt["configured"]:      # else the settings were edited: they win
                for k in self.LEARNT:
                    setattr(p, k, learnt[k])
                p.temps = deque(learnt["temps"], 5)
        for s in saved["strangers"]:
            s = Stranger(**{**s, "readings": deque(map(tuple, s["readings"]), 60)})
            self.strangers[(s.model, s.channel, s.id)] = s
        self.refused = set(map(tuple, saved["refused"]))
        self.asked = set(map(tuple, saved["asked"]))
