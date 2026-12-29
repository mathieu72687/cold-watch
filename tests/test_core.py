"""python3 -m unittest discover tests"""
import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from coldwatch import sim  # noqa: E402
from coldwatch.core import Probe, Rules, Watch, parse  # noqa: E402

MIN = 60


class Air:
    """Sends messages every minute, so that a test reads like a timeline."""

    def __init__(self, *probes, **rules):
        self.watch = Watch(probes or [freezer()], Rules(**rules))
        self.now, self.events = 0, []

    def run(self, minutes, **who):
        """who: id_37=-20 sends -20 °C as ID 37; id_37=(-20, -80) also sets the signal; a function gets the minute."""
        for i in range(minutes):
            for name, value in who.items():
                value = value(i) if callable(value) else value
                temp, rssi = value if isinstance(value, tuple) else (value, -60)
                self.events += self.watch.feed(msg(int(name[3:]), temp, rssi), self.now)
            self.events += self.watch.tick(self.now)
            self.now += MIN
        return self

    def kinds(self, probe=None):
        return [e.kind for e in self.events if probe in (None, e.probe)]

    def id(self, name="freezer_1"):
        return self.watch.probes[name].id


def msg(id, temp, rssi=-60, channel=1, model="Nexus-TH"):
    return {"model": model, "id": id, "channel": channel, "temperature_C": temp, "rssi": rssi}


def freezer(name="freezer_1", id=37, **more):
    return Probe(name, "Nexus-TH", 1, id, high=-12, **more)


class Messages(unittest.TestCase):
    def test_a_real_looking_line(self):
        r = parse('{"time":"2026-01-01 00:00:00","model":"Nexus-TH","id":37,"channel":1,"battery_ok":1,"temperature_C":-20.1,"humidity":60}')
        self.assertEqual((r.model, r.channel, r.id, r.temp, r.rssi), ("Nexus-TH", "1", "37", -20.1, None))

    def test_junk_is_refused(self):
        for junk in ("", "{", "null", "[]", "3", '{"model":"X"}', '{"model":"X","id":1}', '{"model":"X","id":1,"temperature_C":"cold"}',
                     '{"model":"X","id":1,"temperature_C":true}', '{"model":"X","id":1,"temperature_C":NaN}', '{"model":"X","id":1,"temperature_C":409.5}',
                     '{"model":"X","id":null,"temperature_C":4}'):
            self.assertIsNone(parse(junk), junk)

    def test_junk_does_not_stop_the_watch(self):
        watch = Watch([freezer()])
        for junk in (b"\xff\xfe", "{", '{"model":"X"}'):
            self.assertEqual(watch.feed(junk, 0), [])
        self.assertEqual(watch.foreign, 3)

    def test_the_same_probe_twice_is_a_mistake(self):
        with self.assertRaises(ValueError):
            Watch([freezer(), freezer("freezer_2")])


class TooWarm(unittest.TestCase):
    def test_a_door_opening_is_not_an_alert(self):
        air = Air().run(30, id_37=-20).run(20, id_37=-5).run(60, id_37=-20)
        self.assertEqual(air.kinds(), [])

    def test_a_failure_is_one_alert_then_one_end(self):
        air = Air().run(30, id_37=-20).run(120, id_37=-5).run(30, id_37=-20)
        self.assertEqual(air.kinds(), ["warm", "warm_over"])
        self.assertAlmostEqual(air.events[0].at, (30 + 2 + 30) * MIN)      # the median needs 3 readings, then 30 minutes

    def test_trembling_at_the_limit_is_one_alert(self):
        air = Air().run(300, id_37=lambda i: -12 + (0.6 if i % 2 else -0.6))
        self.assertEqual(air.kinds(), ["warm"])

    def test_one_absurd_reading_changes_nothing(self):
        air = Air(freezer(delay=0)).run(60, id_37=lambda i: 45 if i == 30 else -20)
        self.assertEqual(air.kinds(), [])


class Silence(unittest.TestCase):
    def test_an_old_value_is_not_shown_as_a_temperature(self):
        air = Air().run(30, id_37=-20).run(25, id_66=19)
        self.assertEqual(air.kinds(), ["silent"])
        self.assertIsNone(air.watch.temperature("freezer_1", air.now))
        self.assertEqual(air.events[0].detail["last"], -20)

    def test_it_comes_back(self):
        air = Air().run(30, id_37=-20).run(25, id_66=19).run(1, id_37=-19)
        self.assertEqual(air.kinds(), ["silent", "silent_over"])
        self.assertEqual(air.watch.temperature("freezer_1", air.now), -19)      # not mixed with the old readings

    def test_a_probe_never_heard_is_reported(self):
        self.assertEqual(Air().run(30, id_66=19).kinds(), ["silent"])

    def test_a_deaf_receiver_is_one_alert_not_one_per_probe(self):
        air = Air(freezer(), freezer("freezer_2", 90)).run(30, id_37=-20, id_90=-20).run(120).run(30, id_37=-20, id_90=-20)
        self.assertEqual(air.kinds(), ["receiver", "receiver_over"])


class NewName(unittest.TestCase):
    def test_a_battery_change(self):
        warm_then_cold = lambda i: max(-20, 15 - 5 * i)
        air = Air().run(60, id_37=-20).run(2, id_66=19).run(60, id_204=warm_then_cold, id_66=19)
        self.assertEqual(air.kinds(), ["adopted"])
        self.assertEqual(air.id(), "204")

    def test_an_alert_survives_the_new_name(self):
        air = Air().run(60, id_37=-5).run(3, id_66=19).run(60, id_204=-5, id_66=19).run(20, id_204=-20)
        self.assertEqual(air.kinds(), ["warm", "adopted", "warm_over"])

    def test_a_freezer_that_fails_after_the_change_is_still_seen(self):
        air = Air().run(60, id_37=-20).run(30, id_204=-20).run(60, id_204=-5)
        self.assertEqual(air.kinds(), ["adopted", "warm"])

    def test_two_possible_strangers_is_a_question(self):
        air = Air().run(60, id_37=-20).run(60, id_204=-20, id_150=-19)
        self.assertEqual(air.kinds(), ["silent", "ask", "ask"])
        self.assertEqual(air.id(), "37")
        air.events += air.watch.confirm("freezer_1", 204, air.now)
        self.assertEqual(air.kinds()[3:], ["adopted", "silent_over"])
        self.assertEqual(air.run(120, id_204=-20, id_150=-19).id(), "204")

    def test_no_is_an_answer_too(self):
        air = Air().run(60, id_37=-20).run(60, id_204=-20, id_150=-19)
        air.watch.refuse("freezer_1", 150)
        self.assertEqual(air.run(2, id_204=-20, id_150=-19).id(), "204")

    def test_two_batteries_changed_together_need_one_answer(self):
        air = Air(freezer(), freezer("freezer_2", 90)).run(60, id_37=-20, id_90=-20).run(60, id_204=-20, id_150=-20)
        self.assertEqual((air.id(), air.id("freezer_2")), ("37", "90"))
        air.events += air.watch.confirm("freezer_1", 204, air.now)
        self.assertEqual((air.id(), air.id("freezer_2")), ("204", "150"))      # the other one follows by itself

    def test_two_silent_probes_and_one_new_id_is_a_question(self):
        air = Air(freezer(), freezer("freezer_2", 90)).run(60, id_37=-20, id_90=-20).run(60, id_204=-20)
        self.assertEqual((air.id(), air.id("freezer_2")), ("37", "90"))
        self.assertEqual({e.detail["why"] for e in air.events if e.kind == "ask"}, {"several silent probes could be this one"})

    def refused_as(self, reason, before=(), after=(), wait=2, **rules):
        air = Air(**rules).run(60, id_37=-20, **dict(before)).run(wait, id_66=19, **dict(before)).run(90, **{**dict(before), **dict(after)}, id_66=19)
        self.assertEqual(air.id(), "37", "it must not take the name")
        self.assertIn("silent", air.kinds())
        reasons = [e.detail["why"] for e in air.events if e.kind == "ask" and e.detail["new"] != "66"]
        self.assertEqual(reasons, [reason] if reason else [])

    def test_a_neighbour_that_was_already_there(self):
        self.refused_as(None, before={"id_150": -20}.items())

    def test_a_stranger_at_another_temperature(self):
        self.refused_as("the temperature or the signal doesn't match", after={"id_150": -10}.items())

    def test_a_stranger_much_farther_away(self):
        self.refused_as("the temperature or the signal doesn't match", after={"id_150": (-20, -85)}.items())

    def test_a_stranger_that_arrives_too_late(self):
        self.refused_as("it appeared long after the probe went quiet", after={"id_150": -20}.items(), wait=45)

    def test_another_channel_is_never_considered(self):
        watch, events = Watch([freezer()]), []
        for i in range(120):
            events += watch.feed(msg(37, -20) if i < 60 else msg(204, -20, channel=2), i * MIN)
        self.assertEqual([e.kind for e in events], ["silent"])

    def test_a_mistake_is_undone_when_the_old_id_returns(self):
        air = Air().run(60, id_37=-20).run(40, id_150=-20)
        self.assertEqual(air.id(), "150")                       # a neighbour's new freezer took the name
        air.run(120, id_37=-21, id_150=-20)
        self.assertEqual(air.id(), "37")
        self.assertEqual(air.kinds(), ["adopted", "returned"])
        air.run(60, id_150=-20)
        self.assertEqual(air.id(), "37")                        # and it doesn't make the same mistake again

    def test_after_a_day_the_old_number_belongs_to_somebody_else(self):
        air = Air().run(60, id_37=-20).run(25 * 60, id_204=-20).run(30, id_204=-20, id_37=-20)
        self.assertEqual(air.id(), "204")

    def test_repeats_do_not_count_as_messages(self):
        watch = Watch([freezer()])
        for i in range(20):
            watch.feed(msg(204, -20), i / 10)
            watch.feed(msg(37, -20), i / 10)
        self.assertEqual(watch.strangers[("Nexus-TH", "1", "204")].count, 1)
        self.assertEqual(len(watch.probes["freezer_1"].temps), 1)

    def test_a_person_can_be_wrong_too(self):
        air = Air(freezer(), freezer("freezer_2", 90)).run(10, id_37=-20, id_90=-20)
        for id in (90, 123):                                    # another probe, and an ID never heard
            with self.assertRaises(ValueError):
                air.watch.confirm("freezer_1", id, air.now)


class Restart(unittest.TestCase):
    def again(self, air, *probes):
        saved = json.loads(json.dumps(air.watch.save()))        # as a file would keep it
        air.watch = Watch(probes or [freezer()])
        air.watch.load(saved)
        return air

    def test_the_new_name_is_kept(self):
        air = self.again(Air().run(60, id_37=-20).run(30, id_204=-20))
        self.assertEqual(air.id(), "204")
        self.assertEqual(air.run(60, id_204=-20).kinds(), ["adopted"])

    def test_old_neighbours_do_not_become_newcomers(self):
        air = self.again(Air().run(60, id_37=-20, id_150=-20).run(5, id_150=-20))
        air.run(90, id_150=-20)
        self.assertEqual(air.id(), "37")
        self.assertEqual(air.kinds(), ["silent"])

    def test_edited_settings_win(self):
        air = self.again(Air().run(60, id_37=-20), freezer(id=99))
        self.assertEqual(air.id(), "99")


class Simulator(unittest.TestCase):
    def test_the_story(self):
        watch, _, traffic, _ = sim.story()
        events = sim.play(watch, traffic, 24 * sim.HOUR)
        self.assertEqual([(e.probe, e.kind) for e in events], [("freezer_1", "adopted"), ("freezer_1", "warm")])
        self.assertEqual(watch.probes["freezer_1"].id, str(sim.NEW))
        self.assertGreater(events[1].at, sim.FAILURE)

    def test_the_story_holds_for_other_random_draws(self):
        for seed in range(20):
            watch, _, traffic, _ = sim.story(seed)
            events = sim.play(watch, traffic, 24 * sim.HOUR)
            self.assertEqual([e.kind for e in events], ["adopted", "warm"], seed)

    def test_a_dead_probe_is_rarely_replaced_by_a_stranger(self):
        table = sim.trials(400, seed=5)
        died = table[("cold-watch", "died")]
        self.assertLess(died.get("wrong", 0) / sum(died.values()), 0.05)
        came_back = table[("cold-watch", "came back")]
        self.assertGreater(came_back["right"] / sum(came_back.values()), 0.95)


if __name__ == "__main__":
    unittest.main()
