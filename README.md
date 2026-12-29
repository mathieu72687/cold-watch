# cold-watch

Temperature probes in fridges and freezers, a LilyGO radio board that listens to them on 433 MHz, and an alert when a
freezer warms up or a probe stops talking. The installation has been running in my Home Assistant for three years.

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/img/device-dark-still.webp">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/img/device-light-still.webp">
  <source type="image/avif" media="(prefers-color-scheme: dark)" srcset="docs/img/device-dark.avif">
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/device-dark.webp">
  <source type="image/avif" srcset="docs/img/device-light.avif">
  <img src="docs/img/device-light.webp" width="100%" alt="3D animation. Two fridges and a freezer, each with a small battery probe inside. The probes send their temperature by radio at 433 MHz to a LilyGO TTGO board with a small screen and an antenna. The board passes the readings over Wi-Fi to a Home Assistant screen. The freezer warms up from -19.9 to -11.6 °C, its line turns orange and an alert appears: freezer too warm.">
</picture>

<sub>Not to scale, and sped up: a real probe sends about one message a minute.</sub>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/stack-dark.svg">
  <img src="docs/img/stack-light.svg" width="100%" alt="Main tools: LilyGO TTGO, 433 MHz, MQTT, Home Assistant, Python">
</picture>

## Why

The probes are cheap and work well, until one goes quiet. Then the screen keeps showing
its last temperature, say −19.8 °C, and everything looks fine. The freezer could be defrosting behind it.

There is a second trap. Every probe signs its messages with a number, and some models pick a new one when you change
the battery ([Nexus probes do](https://github.com/merbanan/rtl_433/blob/master/src/devices/nexus.c)). The board also
hears the neighbours' probes, so a new number could be your freezer or the weather station next door.

## What it does

- **Too warm:** alerts after 30 minutes above the limit. Opening the door doesn't set it off.
- **Silent probe:** alerts after 20 minutes without a message, and stops showing the old temperature.
- **New battery:** finds the probe again under its new number, or asks you if it isn't sure.
- **Receiver down:** if nobody is heard at all, you get one alert for the board instead of one per probe.

Here is a simulated day with a door left open, a battery change and a broken compressor. The dashed line is what an
ordinary screen would have kept showing:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/day-dark.svg">
  <img src="docs/img/day-light.svg" width="100%" alt="Temperature of a freezer over 24 simulated hours. At 3 h the door opens: -9.1 °C and no alert. At 8 h a new battery: probe 37 becomes 204. At 13 h the compressor stops, and the alert comes 4 h 32 later. A screen that only knows 37 still says -19.8 °C at the end of the day, when the freezer is at -3.3 °C.">
</picture>

## Finding a probe after a battery change

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/handover-dark.svg">
  <img src="docs/img/handover-light.svg" width="100%" alt="Probe 37 went quiet at 07:59. Four other numbers are heard: 204 fits; 66 is too warm at 19.6 °C; 151 was there before; 12 is on another channel. Decision at 08:14.">
</picture>

The new number must be the same model on the same channel, appear within 30 minutes of the silence, and come back near
the last temperature and signal strength. If two numbers could match, cold-watch doesn't choose: it asks.

The simple solution is to take the first new number that shows up. I compared the two on 2,000 simulated silences. When the
probe was really dead (404 times), the simple rule gave its name to a neighbour's probe 216 times. cold-watch did it twice.

## Try it

You only need Python 3. No board, no probes:

```sh
python3 -m coldwatch.sim                 # the day in the chart
python3 -m coldwatch.sim --trials 2000   # the comparison above
python3 -m unittest discover tests
```

To use it with real probes, you need a 433 MHz receiver that publishes to MQTT: a LilyGO LoRa32 with
[OpenMQTTGateway](https://docs.openmqttgateway.com/), or a USB radio stick with
[rtl_433](https://github.com/merbanan/rtl_433). List your probes as in [`examples/probes.json`](examples/probes.json), then:

```sh
pip install paho-mqtt
python3 -m coldwatch.ha examples/probes.json --host 192.0.2.10
```

Each probe should then show up in Home Assistant by itself. The broker's login is read from `MQTT_USERNAME` and
`MQTT_PASSWORD`, and [`examples/alert.yaml`](examples/alert.yaml) is an automation to start from.

## Where it stands

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/receiver-dark.svg">
  <img src="docs/img/receiver-light.svg" width="46%" align="right" alt="Simplified 3D model of the LilyGO board, turning from side to side: a black board with a small screen and an antenna.">
</picture>

The installation is the real part: the LilyGO board, the probes, and the alerts for a warm freezer or a silent probe have been
in service in Home Assistant for three years.

The Python program in this repository is newer. It puts those rules in one place that can be tested, and adds the search after a
battery change. I haven't connected it to the real probes yet: so far it has only seen simulated messages and a local MQTT
broker. The temperatures and neighbours in the pictures are invented.

What I would watch out for:

- A neighbour's identical probe, on the same channel, in a freezer as cold as yours, that appears just after yours dies, will fool it.
- There are only 256 possible numbers. If your probe comes back with one that a neighbour already uses, you get the silence
  alert and nothing more.
- A freezer is a metal box and blocks part of the signal. Give that probe a longer `silent_after`.

The rules are in [`coldwatch/core.py`](coldwatch/core.py), the simulator in [`sim.py`](coldwatch/sim.py), and the link to
Home Assistant in [`ha.py`](coldwatch/ha.py). MIT licence.
