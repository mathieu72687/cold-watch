"""What is sent to Home Assistant, without a broker."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from coldwatch.core import Probe, Watch  # noqa: E402
from coldwatch.ha import Bridge, settings  # noqa: E402

EVENTS = "rtl_433/receiver/events"


def line(id, temp):
    return json.dumps({"model": "Nexus-TH", "id": id, "channel": 1, "temperature_C": temp, "rssi": -60}).encode()


class Home(unittest.TestCase):
    def setUp(self):
        self.bridge = Bridge(Watch([Probe("freezer_1", "Nexus-TH", 1, 37, high=-12)]))
        self.now, self.last = 0, {}
        self.keep(self.bridge.connected(0))

    def keep(self, out):
        for topic, payload, retain in out:
            self.last[topic] = (payload, retain)
        return out

    def run_minutes(self, n, **who):
        for _ in range(n):
            for name, temp in who.items():
                self.keep(self.bridge.receive(EVENTS, line(int(name[3:]), temp), False, self.now))
            self.keep(self.bridge.tick(self.now))
            self.now += 60

    def state(self):
        return json.loads(self.last["cold_watch/freezer_1/state"][0])

    def test_discovery_has_what_home_assistant_requires(self):
        payload, retain = self.last["homeassistant/device/cold_watch_freezer_1/config"]
        config = json.loads(payload)
        self.assertTrue(retain)
        self.assertTrue({"device", "origin", "components"} <= set(config))
        parts = config["components"].values()
        self.assertTrue(all("platform" in c and "unique_id" in c for c in parts))
        self.assertEqual(len({c["unique_id"] for c in parts}), 5)

    def test_a_temperature_is_never_retained_and_expires(self):
        self.run_minutes(5, id_37=-20)
        self.assertEqual(self.last["cold_watch/freezer_1/temperature"], ("-20.0", False))
        config = json.loads(self.last["homeassistant/device/cold_watch_freezer_1/config"][0])
        self.assertEqual(config["components"]["temperature"]["expire_after"], 1200)

    def test_a_silent_probe_sends_no_temperature(self):
        self.run_minutes(5, id_37=-20)
        self.last.clear()
        self.run_minutes(30, id_66=19)
        self.assertNotIn("cold_watch/freezer_1/temperature", self.last)
        self.assertEqual(self.state()["silent"], "ON")

    def test_a_stored_message_is_not_a_reading(self):
        self.assertEqual(self.bridge.receive(EVENTS, line(37, -20), True, 0), [])
        self.assertIsNone(self.bridge.watch.probes["freezer_1"].last_seen)

    def test_a_question_and_its_answer(self):
        self.run_minutes(30, id_37=-20)
        self.run_minutes(60, id_204=-20, id_150=-19)
        self.assertEqual(self.state()["identity"], "37, or is it now 204 (-20.0 °C) or 150 (-19.0 °C)?")
        self.keep(self.bridge.receive("cold_watch/freezer_1/answer", b"204", False, self.now))
        self.assertEqual(self.state(), {"warm": "OFF", "silent": "OFF", "identity": "204"})

    def test_a_bad_answer_is_reported_and_changes_nothing(self):
        self.run_minutes(5, id_37=-20)
        for text in (b"999", b"", b"yes please do", b"\xff"):
            self.keep(self.bridge.receive("cold_watch/freezer_1/answer", text, False, self.now))
        self.assertEqual(self.bridge.watch.probes["freezer_1"].id, "37")
        self.assertEqual(json.loads(self.last["cold_watch/event"][0])["kind"], "error")

    def test_everything_is_sent_again_when_home_assistant_restarts(self):
        self.last.clear()
        self.keep(self.bridge.receive("homeassistant/status", b"online", False, 60))
        self.assertIn("homeassistant/device/cold_watch_freezer_1/config", self.last)
        self.assertIn("cold_watch/freezer_1/state", self.last)

    def test_the_example_settings_load(self):
        watch, sources = settings(ROOT / "examples" / "probes.json")
        self.assertEqual(list(watch.probes), ["freezer_1", "fridge_1"])
        self.assertEqual(len(sources), 2)


if __name__ == "__main__":
    unittest.main()
