# gr-ofdma_mesh

An OFDMA mesh radio for two to five ANTSDR E200s, as a GNU Radio 3.10 module:
the radio link for the chat app and the Game Hub. Every station sends and
receives at the same time on its own slice of one 2 MHz channel at 2.45 GHz,
with no hub and no access point. The same flowgraph runs on real E200s or on
**Fake Air**, a simulated room with fake E200s, so everything can be tested
without radios.

## What is inside

**PHY** (C++, `lib/phy_core.cc`)

- 1.92 MS/s, 128-point FFT, 10 ms frames. Five sub-bands of 12 subcarriers:
  station *i* sends on sub-band *i* and hears all of them.
- 5G NR LDPC (base graph 1 and 2) with the 28 MCS of TS 38.214 table 2: QPSK,
  16-, 64- and 256-QAM, code rates from 0.12 to 0.93. 30 to 912 bytes per
  station per frame (24 to 730 kb/s).
- The lowest station id that is on the air is the coordinator: it sends the
  sync symbol. The others lock to it, measure their own loop delay and align
  their frames. If the coordinator goes, the next one takes over within a few
  seconds; two separate networks merge.
- Same-band full duplex, with a canceller for the IQ image of the station's
  own signal. When full duplex is too weak, the whole network switches to half
  duplex (stations take turns frame by frame).

**MAC** (Python, `python/ofdma_mesh/mac_core.py`, block `mac.py`)

- Reliable messages: selective-repeat ARQ per sender and receiver, up to 64 kB
  per message, one copy for several receivers, no head-of-line blocking (a lost
  piece only delays its own message).
- Unreliable messages for games: sent once, dropped when they are too old.
- Link adaptation: each receiver measures every sender and tells it which MCS
  to use, corrected by how many blocks really fail.
- Half duplex when it gives the weakest link more data per frame, with
  regular tries to go back to full duplex.
- Apps connect over ZeroMQ (`mac_client.py`), so the chat app and the Game Hub
  run as separate programs.

**Fake Air** (C++, `lib/air_core.cc`): the stations' signals mixed sample by
sample with path loss, multipath, clock and frequency errors, phase noise, IQ
imbalance, PA compression, AGC, ADC and DAC resolution, noise, and each
station's own echo.

## Build and install (RadioConda, macOS or Ubuntu)

In a terminal:

```
source /path/to/radioconda/bin/activate
cd gr-ofdma_mesh
./build.sh
```

`build.sh` configures, builds and installs the module into the RadioConda
environment, then runs the tests. All of them should pass (codec, PHY with 2
to 5 stations including half duplex, failover, merge, rejoin, lost samples and
big buffers, the MAC with random storms, the MAC's radio stats, the slip watch
and the buffer settings). Restart GNU Radio Companion afterwards; the
blocks are in **[OFDMA Mesh]**.

On macOS 26 and later the script builds with Apple's compiler and linker,
because RadioConda's linker cannot read the new SDK. It still links
RadioConda's C++ library, so the module and GNU Radio use the same one. On
Ubuntu it is the plain CMake build:

```
cmake -B build -G Ninja -DCMAKE_INSTALL_PREFIX=$CONDA_PREFIX -DCMAKE_PREFIX_PATH=$CONDA_PREFIX -DLIB_SUFFIX=""
cmake --build build
cmake --install build
cd build && ctest --output-on-failure
```

## Try it without radios

One command runs the Fake Air and five fake stations, each in its own process
like five computers, sends chat, group, file and game traffic through every
station's MAC and checks every message:

```
ofdma_sim.py --stations 5 --duration 60 --mac
ofdma_sim.py --stations 5 --duration 115 --mac --event "20 kill 3" --event "32 start 3" \
             --event "45 off 1" --event "50 on 1" --event "85 kill 0" --event "97 start 0"
ofdma_sim.py --stations 5 --duration 90 --mac --loss 28     # weak links: half duplex
```

Events: `T kill I` / `T start I` stop or start station I's program, `T off I` /
`T on I` switch its antenna off or on, `T loss I J DB` changes a path loss.
Without `--mac` it runs the PHY link test instead and prints a delivery matrix.

Or in GNU Radio Companion: open `examples/fake_air_hub.grc` and run it, then
open `examples/ofdma_mesh_chat_station.grc` and run one copy per station with
Station ID 0, 1, 2 ... (see `examples/README.md`).

## Real E200s

Each E200 on its own computer (or several on one computer with separate
gigabit ports), radio mode **real** and the radio's IIO URI:

```
ofdma_station.py --id 0 --radio real --uri ip:192.168.1.10 --mac
ofdma_station.py --id 1 --radio real --uri ip:192.168.1.11 --mac
```

A suggested start: the radios a few metres apart, TX attenuation 10 dB, RX
gain 40 dB (the defaults). Watch the console: every station
should say `synced to 0` and hear the others well above 10 dB. Lower the TX
attenuation (more power) for longer distances. The PHY link test
(`--link-test` instead of `--mac`) shows the raw link quality without the MAC.

IIO buffers default to 32768 samples each way (`--tx-buffer`, `--rx-buffer`;
`--buffer N` sets both). Smaller ones lose signal on a busy computer; 65536
loses the least and adds up to 85 ms of loop delay, and the station then
searches further for its own echo by itself. In GNU Radio Companion set the
PHY's Max loop delay to 5 TX buffers plus 2 RX buffers when you change them.
A `slip_watch` block reads the
radio's underflow and overflow flags ten times a second; when samples are
lost the PHY measures its loop delay again at once, and the status line shows
`radio slips N, re-measured M`. `--realtime` asks for real-time scheduling.
Keep laptops on mains power. At very close range try RX gain 30 dB and TX
attenuation 20 dB.

## For app developers

```python
from gnuradio.ofdma_mesh.mac_client import MacClient

mac = MacClient(port=56100 + my_station_id, ports=[1])   # receive MAC port 1
mac.send(3, b"hello")                                    # reliable, to station 3
mac.send("all", b"position", port=2, reliable=False, lifetime=0.1)
for ev in mac.events(timeout=0.5):
    if ev["op"] == "rx":
        print("from", ev["src"], ev["data"])
    elif ev["op"] in ("acked", "failed", "done"):
        print("message", ev["ref"], ev["op"], ev.get("dest"))
```

Messages may arrive out of order (a lost piece does not hold up the others,
and a message of up to 2 kB goes before a longer one already queued, so chat
never waits behind a file transfer); put a sequence number in your own data
if order matters. Split big files into pieces of up to 64 kB. The protocol is
described in `python/ofdma_mesh/mac.py` (class `AppBridge`).

## Layout

- `lib/` C++ PHY, LDPC codec, Fake Air, GNU Radio blocks and C++ tests
- `python/ofdma_mesh/` E200 radio block, radio slip watch, MAC, app bridge and client, test traffic, console
- `apps/` `ofdma_fake_air.py`, `ofdma_station.py`, `ofdma_sim.py`
- `grc/` block definitions for GNU Radio Companion
- `examples/` flowgraphs: Fake Air hub, station with link test, station with MAC
