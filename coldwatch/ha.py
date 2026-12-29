"""Between the MQTT broker, cold-watch and Home Assistant.

    pip install paho-mqtt
    python3 -m coldwatch.ha examples/probes.json --host 192.0.2.10

Bridge decides what to publish and never touches the network, so it is tested without a broker. main() does the rest.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import re
import time
from pathlib import Path

from .core import Probe, Rules, Watch

BASE = "cold_watch"
BIRTH = "homeassistant/status"          # Home Assistant says "online" here when it starts
SOURCES = ["rtl_433/+/events",          # rtl_433 -F mqtt
           "home/+/RTL_433toMQTT/#"]    # OpenMQTTGateway on an ESP32


def discovery(p: Probe):
    """The message that makes Home Assistant create one device and its five entities."""
    uid, topic = f"{BASE}_{p.name}", f"{BASE}/{p.name}"

    def flag(name, key):
        return {"platform": "binary_sensor", "name": name, "unique_id": f"{uid}_{key}", "default_entity_id": f"binary_sensor.{uid}_{key}",
                "device_class": "problem", "state_topic": f"{topic}/state", "value_template": f"{{{{ value_json.{key} }}}}"}

    return f"homeassistant/device/{uid}/config", {
        "device": {"identifiers": [uid], "name": p.name, "model": p.model},
        "origin": {"name": "cold-watch"},
        "availability_topic": f"{BASE}/status",
        "components": {
            "temperature": {"platform": "sensor", "name": "Temperature", "unique_id": f"{uid}_temperature",
                            "default_entity_id": f"sensor.{uid}_temperature", "device_class": "temperature",
                            "state_class": "measurement", "unit_of_measurement": "°C", "state_topic": f"{topic}/temperature",
                            "expire_after": int(p.silent_after)},      # an old value must not look like a good one
            "warm": flag("Too warm", "warm"),
            "silent": flag("Silent", "silent"),
            "identity": {"platform": "sensor", "name": "Identity", "unique_id": f"{uid}_identity", "entity_category": "diagnostic",
                         "state_topic": f"{topic}/state", "value_template": "{{ value_json.identity }}"},
            "answer": {"platform": "text", "name": "Answer", "unique_id": f"{uid}_answer", "entity_category": "config",
                       "command_topic": f"{topic}/answer", "max": 32},
        },
    }


class Bridge:
    """Every method returns the messages to publish: (topic, payload, retain)."""

    def __init__(self, watch: Watch):
        for name in watch.probes:
            if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
                raise ValueError(f"{name}: letters, digits, _ and - only")
        self.watch, self.sent = watch, {}

    def connected(self, now):
        self.sent.clear()
        out = [(f"{BASE}/status", "online", True)]
        out += [(topic, json.dumps(config), True) for topic, config in map(discovery, self.watch.probes.values())]
        return out + self._states(now)

    def receive(self, topic, payload, retained, now):
        text = payload.decode("utf-8", "replace") if isinstance(payload, bytes) else payload
        if topic == BIRTH:
            return self.connected(now) if text == "online" else []
        if retained:                    # a stored message says nothing about now
            return []
        m = re.fullmatch(BASE + r"/([^/]+)/answer", topic)
        if m:
            return self._answer(m[1], text, now)
        before = {p.name: p.last_seen for p in self.watch.probes.values()}
        events = self.watch.feed(text, now)
        fresh = [(f"{BASE}/{p.name}/temperature", f"{p.smooth:.1f}", False)
                 for p in self.watch.probes.values() if p.last_seen != before[p.name]]
        return self._told(events) + fresh + self._states(now)

    def tick(self, now):
        return self._told(self.watch.tick(now)) + self._states(now)

    def _answer(self, name, text, now):
        """'204' means yes, it is 204. 'not 204' means no."""
        m = re.fullmatch(r"\s*(not\s+)?(\S+)\s*", text)
        if name not in self.watch.probes or not m:
            return []
        try:
            events = [] if m[1] else self.watch.confirm(name, m[2], now)
        except ValueError as e:
            return [(f"{BASE}/event", json.dumps({"kind": "error", "probe": name, "text": str(e)}), False)]
        if m[1]:
            self.watch.refuse(name, m[2])
        return self._told(events) + self._states(now)

    @staticmethod
    def _told(events):
        return [(f"{BASE}/event", json.dumps(e._asdict()), False) for e in events]

    def _states(self, now):
        """Only what changed."""
        out = []
        for p in self.watch.probes.values():
            asked = self.watch.questions(p.name, now)
            identity = f"{p.id}, or is it now " + " or ".join(f"{s.id} ({s.smooth:.1f} °C)" for s in asked) + "?" if asked else p.id
            state = {"warm": "ON" if p.warm else "OFF", "silent": "ON" if p.silent or self.watch.deaf else "OFF", "identity": identity[:255]}
            if self.sent.get(p.name) != state:
                self.sent[p.name] = state
                out.append((f"{BASE}/{p.name}/state", json.dumps(state), True))
        return out


def settings(path):
    s = json.loads(Path(path).read_text())
    return Watch([Probe(**p) for p in s["probes"]], Rules(**s.get("rules", {}))), s.get("sources", SOURCES)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("settings")
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--state", type=Path, default=Path("state.json"), help="what has been learnt, kept across restarts")
    args = ap.parse_args()
    import paho.mqtt.client as mqtt

    watch, sources = settings(args.settings)
    if args.state.exists():
        watch.load(json.loads(args.state.read_text()))
    bridge, inbox = Bridge(watch), queue.Queue()

    # The network thread only fills the queue. Everything is decided here, one message at a time.
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if os.environ.get("MQTT_USERNAME"):
        client.username_pw_set(os.environ["MQTT_USERNAME"], os.environ.get("MQTT_PASSWORD"))
    client.will_set(f"{BASE}/status", "offline", retain=True)

    def on_connect(client, userdata, flags, reason_code, properties):
        print(f"broker: {reason_code}")
        if reason_code == 0:
            client.subscribe([(t, 0) for t in [*sources, BIRTH, f"{BASE}/+/answer"]])
            inbox.put(None)

    client.on_connect = on_connect
    client.on_message = lambda client, userdata, m: inbox.put((m.topic, m.payload, m.retain))
    client.connect(args.host, args.port)
    client.loop_start()

    saved = 0
    while True:
        try:
            item = inbox.get(timeout=1)
            out = bridge.connected(time.time()) if item is None else bridge.receive(*item, time.time())
        except queue.Empty:
            out = bridge.tick(time.time())
        for topic, payload, retain in out:
            if topic == f"{BASE}/event":
                print(payload)
            client.publish(topic, payload, retain=retain)
        if time.time() - saved > 60:
            saved = time.time()
            part = args.state.with_suffix(".part")
            part.write_text(json.dumps(watch.save()))
            part.replace(args.state)        # never half a file, even if the power goes


if __name__ == "__main__":
    main()
