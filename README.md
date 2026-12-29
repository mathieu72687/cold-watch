<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/hero-dark.svg">
  <img src="docs/img/hero-light.svg" width="100%" alt="Who is 204? A freezer probe with the ID 37 goes quiet for a new battery. A stranger, 204, appears in the crowd, warm at first. Same model and channel, born after 37 went quiet, same signal, back near its old temperature, nobody else fits: 204 is freezer_1.">
</picture>

# cold-watch

Cheap 433 MHz thermometers can pick a new random ID when you change their battery. The freezer you were watching becomes a
stranger, among all the devices of the neighbourhood, and the last value stays on the screen, looking fine.

cold-watch follows the probe instead of the ID. It alerts when a freezer warms up and when a probe goes quiet, and it
asks when it isn't sure.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/day-dark.svg">
  <img src="docs/img/day-light.svg" width="100%" alt="freezer_1 over 24 simulated hours. At 3 h the door opens: -9.1 °C and no alert. At 8 h a new battery: 37 becomes 204. At 13 h the compressor stops, and the alert comes 4 h 32 later. A screen that only knows 37 still says -19.8 °C at the end of the day, when the freezer is at -3.3 °C.">
</picture>

<sub>One run of <code>python3 -m coldwatch.sim</code>, drawn by <a href="docs/img/draw.py">docs/img/draw.py</a>.</sub>

## What is real, what is simulated

| Status | What |
|---|---|
| **Inspired by a real installation** | the idea, and nothing else. This code was written afterwards and has never run there. No name, number or recording here comes from it. |
| **Documented by others** | the change of ID. rtl_433 says that an ID [may change with the battery](https://github.com/merbanan/rtl_433/blob/master/docs/DATA_FORMAT.md), and that the [Nexus protocol](https://github.com/merbanan/rtl_433/blob/master/src/devices/nexus.c), used here as the example, does it. Other probes keep theirs. |
| **Simulated** | every temperature, neighbour and failure in this repository. 42 tests run on invented messages. |
| **Tried once** | the MQTT bridge, with a local broker: it published its entities and a temperature, and answered a command. |
| **Not tested** | a live Home Assistant, a real receiver, a real probe. |

## The hard part: recognising it, and nobody else

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/handover-dark.svg">
  <img src="docs/img/handover-light.svg" width="100%" alt="37 went quiet at 07:59. Four other IDs are heard: 204 fits; 66 is too warm at 19.6 °C; 151 was there before; 12 is on another channel. Decision at 08:14. If exactly one fits, it takes the name and says so. If there are several, or a doubt, a person is asked. If nobody is new, there is the silence alert.">
</picture>

A new ID takes the name of a silent probe only if all of this is true:

- it has the same model and channel, and was never heard before the probe went quiet;
- it appeared within 30 minutes, the time of a battery change;
- it has been heard for 10 minutes, at least 5 times;
- it is back within 3 °C of the last known temperature, and within 12 dB of the usual signal;
- no other stranger fits this probe, and no other silent probe fits this stranger.

Otherwise the silence alert stays on and a person chooses. If the old ID speaks again within a day, the change is undone.

Taking the first new ID of the right model would nearly always work, as long as the probe does come back. The trouble starts
when it is really dead: that rule gives its name to a neighbour, and the silence is hidden. Out of 2,000 simulated silences:

| Given to a neighbour by mistake | first new ID | cold-watch |
|---|---|---|
| the probe came back (1,596) | 21 | **4** |
| the probe was dead (404) | 216 | **2** |

For the others, cold-watch was right 1,584 times and asked 8 times when the probe came back. When it was dead, it asked 214
times and left the silence alert alone 188 times.

<sub><code>python3 -m coldwatch.sim --trials 2000</code>. I invented these neighbours, so the table compares two rules; it doesn't
predict a real street. The rules were adjusted on another random draw (<code>--seed 1</code>).</sub>

## The alerts

- **Too warm.** The median of five readings goes above the limit and hasn't come back 2 °C below it for 30 minutes. A door
  is shorter than that. One absurd reading changes nothing.
- **Silent.** No reading for 20 minutes. From then on there is no temperature at all, rather than an old one.
- **Receiver.** Nobody is heard for 10 minutes, not even the neighbours: one alert, not one per probe.

An alert survives a change of ID and a restart.

## Known weak points

- A neighbour's new freezer, with the same model, channel, temperature and signal, that appears just after your probe dies
  will take its name. The change is always announced, so read the message.
- These IDs have only 256 values. If the new one already belongs to a neighbour on the same channel, cold-watch stays with
  the silence alert. If a neighbour has the same ID as your probe, their readings are mixed.
- Signal strength is a weak clue: a change of gain in the receiver moves it for every probe at once.
- A receiver that has become half deaf looks like several dead probes.
- A probe in a metal box may get few messages out. Raise `silent_after` for that one.
- The battery flag that some probes send isn't used.
- The freezer in the simulator is two masses, air and food. It isn't a model of a real one, and this is not a certified alarm.

## Run it

Python 3 and nothing to install:

```sh
python3 -m coldwatch.sim                 # the 24 hours above
python3 -m coldwatch.sim --trials 2000   # the table above
python3 -m unittest discover tests       # the 42 tests
```

| File | Role |
|---|---|
| [`coldwatch/core.py`](coldwatch/core.py) | the rules: no clock, no network, no dependency |
| [`coldwatch/sim.py`](coldwatch/sim.py) | the synthetic traffic, the story and the trials |
| [`coldwatch/ha.py`](coldwatch/ha.py) | MQTT in, Home Assistant out |
| [`tests/`](tests) | timelines of invented messages, mostly the bad cases |

<details>
<summary>With Home Assistant (not tested on a live installation)</summary>

<br>

It needs an MQTT broker, and a receiver that publishes to it: `rtl_433 -C si -M level -F mqtt://192.0.2.10`, or an ESP32 with
OpenMQTTGateway. Describe your probes as in [`examples/probes.json`](examples/probes.json), then:

```sh
pip install paho-mqtt
python3 -m coldwatch.ha examples/probes.json --host 192.0.2.10
```

The user and password of the broker are read from `MQTT_USERNAME` and `MQTT_PASSWORD`. Through MQTT discovery, each
probe should appear as a device with five entities: temperature, *Too warm*, *Silent*, *Identity* and *Answer*.
When *Identity* asks "37, or is it now 204?", write `204` in *Answer*, or `not 204`.
[`examples/alert.yaml`](examples/alert.yaml) is an automation to start from.

Stored (retained) messages are ignored: they would bring an old temperature back to life.

</details>

MIT licence.
