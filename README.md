<p align="center">
  <img src="assets/banner.svg" alt="OFDMA Mesh Chat: chat, calls and games over a 5-radio full-duplex OFDMA mesh" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/GNU%20Radio-3.10-7c3aed?style=for-the-badge" alt="GNU Radio 3.10">
  <img src="https://img.shields.io/badge/PySide6-Qt%20Quick-0ea5e9?style=for-the-badge" alt="PySide6 and Qt Quick">
  <img src="https://img.shields.io/badge/C%2B%2B-17-16a34a?style=for-the-badge" alt="C++17">
  <img src="https://img.shields.io/badge/Python-3.10%2B-ca8a04?style=for-the-badge" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Radio-ANTSDR%20E200-db2777?style=for-the-badge" alt="ANTSDR E200">
</p>

<p align="center">
  <b>Five software radios. One 2 MHz channel. Everyone talks at once.</b><br>
  A messenger, voice calls and two multiplayer games that run over a home-built OFDMA mesh,<br>
  with no Wi-Fi, no internet and no access point.
</p>

---

## Contents

- [See it move](#see-it-move)
- [What it is](#what-it-is)
- [Features](#features)
- [How the radio works](#how-the-radio-works)
- [Screenshots](#screenshots)
- [Getting started](#getting-started)
- [Running on real radios](#running-on-real-radios)
- [Tests](#tests)
- [Repository layout](#repository-layout)
- [Measured results](#measured-results)
- [Status and roadmap](#status-and-roadmap)
- [Documentation](#documentation)
- [Credits](#credits)

---

## See it move

<table>
  <tr>
    <td width="50%" align="center"><b>🎲 Ludo in 3D</b><br><img src="assets/ludo.gif" alt="Ludo match: tilted 3D board, pawns hopping square by square" width="100%"></td>
    <td width="50%" align="center"><b>💥 Arena battle</b><br><img src="assets/arena.gif" alt="Arena battle: tanks, shrinking zone, knockouts and replays" width="100%"></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><b>💬 The chat app</b><br><img src="assets/chat-tour.gif" alt="Chat app tour: messages flip in, panels swing open, Game Hub cards tilt" width="85%"></td>
  </tr>
</table>

---

## What it is

OFDMA Mesh Chat is a complete stack, from radio waveform to user interface, for two to five
ANTSDR E200 software-defined radios (AD9361 transceiver):

- **A radio** (`gr-ofdma_mesh/`): a GNU Radio 3.10 module. Every station transmits and receives
  at the same time on its own slice of one 2 MHz channel at 2.45 GHz. There is no hub: the lowest
  station on the air keeps time, and the next one takes over if it leaves.
- **A messenger** (`ofdma-chat/`): a modern chat app in PySide6 and Qt Quick, with groups,
  files, voice notes, voice calls and themes, built on a replicated chat log that heals itself
  after outages.
- **A Game Hub** (`games/core/` and `ofdma-chat/ofdma_chat/games/`): Ludo and a real-time arena
  battle, with deterministic C++ game cores, a lobby, live spectators and instant knockout replays.
- **Fake Air**: a simulated room of fake E200s, so the whole system can be built and tested
  on one computer with no radios at all.

<p align="center">
  <img src="assets/stack.svg" alt="The software stack, from the ANTSDR E200 radio up to the Qt Quick UI" width="85%">
</p>

---

## Features

### 💬 Chat

| | |
|---|---|
| **Chats** | Everyone nearby, direct chats and groups; replies, edits, delete for everyone, reactions, @mentions, pins, polls |
| **Media** | Pictures, files, stickers and voice notes (Ogg Opus, about 13 kbit/s) |
| **Calls** | One-to-one voice calls with a jitter buffer; 86 ms mouth to ear on a clean link |
| **Presence** | Read receipts, typing, who is in range, live link quality (SINR and modulation), and a radio stats page with spectrum, constellations and EVM |
| **Sync** | Every station keeps a replicated log; a station that comes back catches up by itself |
| **Look** | 8 themes and a theme editor, wallpapers, sounds, text size, three animation levels |
| **Keys** | Ctrl/Cmd+F search, Ctrl/Cmd+Shift+F search all, Ctrl/Cmd+N new group, Ctrl/Cmd+, settings |

### 🎮 Game Hub

| | |
|---|---|
| **Ludo** | 2 to 4 players, 10 house rules, computer players at three levels, a 3D board and a tumbling 3D die |
| **Arena battle** | Up to 5 vehicles, drifting, ricochets, crates, power-ups and a shrinking zone |
| **Lobby** | Invite from any chat, take a seat, add computer players, press Ready |
| **Spectators** | Join a live match at any time: follow a player, free camera or the whole arena, minimap, scoreboard, kill list |
| **Replays** | Every knockout becomes an instant replay that plays by itself while you watch |
| **Netcode** | Deterministic C++ cores, 919-byte full snapshots and 68-byte deltas; matches finish with no desync at 20% loss |

### ✨ 3D look

- A tilted wooden Ludo board in perspective, with raised squares and lit pawns that hop square by square.
- A 2.5D arena with standing walls and crates, shaded tanks, glowing shots and fireball knockouts.
- Raised keys that press down, lit avatar spheres, message bubbles that flip in, panels that swing open like a door.
- Game Hub cards that tilt toward the pointer, with a spinning die and a vehicle driving round the zone.
- No shader effects, so it looks the same with every Qt renderer; Settings > Appearance turns the motion down or off.

---

## How the radio works

<p align="center">
  <img src="assets/spectrum.svg" alt="Five stations each own a slice of subcarriers in one 2 MHz channel" width="85%">
</p>

| | |
|---|---|
| **Waveform** | 1.92 MS/s, 128-point FFT, 10 ms frames, five sub-bands of 12 subcarriers |
| **Access** | Station *i* sends only on sub-band *i* and hears all five in every frame |
| **Coding** | 5G NR LDPC (base graphs 1 and 2) with the 28 MCS of 3GPP TS 38.214: QPSK to 256-QAM, rates 0.12 to 0.93 |
| **Rate** | 30 to 912 bytes per station per frame, 24 to 730 kbit/s per link |
| **Full duplex** | Same-band full duplex on the AD9361, exact time alignment, guard subcarriers and an IQ image canceller |
| **Fallback** | If full duplex is too weak, the whole network switches to half duplex and stations take turns |
| **Sync** | The lowest station id on the air sends a sync symbol; the others lock to it; it fails over within seconds; separate networks merge |
| **MAC** | Selective-repeat ARQ, messages up to 64 kB, one copy for several receivers, per-link adaptive modulation, real-time backoff for voice and games |

More detail: [`docs/design/modem.md`](docs/design/modem.md) and [`docs/design/mac.md`](docs/design/mac.md).

---

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/screens/13-3d-chat.png" alt="Group chat"><br><sub><b>Group chat</b>: raised bubbles, lit avatars, the open chat lifted off the list</sub></td>
    <td width="50%"><img src="docs/screens/14-3d-gamehub.png" alt="Game Hub"><br><sub><b>Game Hub</b>: cards tilt toward the pointer, with a spinning 3D die</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screens/15-3d-lobby.png" alt="Ludo lobby"><br><sub><b>Lobby</b>: seats stand up in their colour, house rules below</sub></td>
    <td><img src="docs/screens/16-3d-ludo.png" alt="Ludo board"><br><sub><b>Ludo</b>: tilted wooden board, raised squares, shaded pawns</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screens/17-3d-arena.png" alt="Arena battle"><br><sub><b>Arena battle</b>: following a vehicle, with minimap and scoreboard</sub></td>
    <td><img src="docs/screens/19-3d-knockout-replay.png" alt="Knockout replay"><br><sub><b>Knockout replay</b>: plays by itself, then back to live</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screens/20-3d-network.png" alt="Network panel"><br><sub><b>Network</b>: the live mesh, SINR per link, full or half duplex</sub></td>
    <td><img src="docs/screens/18-3d-settings.png" alt="Settings"><br><sub><b>Settings</b>: panels swing open like a door</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screens/22-radio-stats.png" alt="Radio stats"><br><sub><b>Radio stats</b>: received spectrum and SNR per subcarrier across the band</sub></td>
    <td><img src="docs/screens/23-radio-stations.png" alt="Constellations"><br><sub><b>Per station</b>: constellation, EVM, SINR, MCS, offsets and SINR history</sub></td>
  </tr>
</table>

---

## Getting started

The quickest way to see everything is the **demo**: you plus four bot stations on a pretend mesh.
No radio and no GNU Radio needed.

### 1. Requirements

- Python 3.10 or newer
- PySide6 6.8 or newer, pyzmq and numpy: `python3 -m pip install -r ofdma-chat/requirements.txt`
- CMake and a C++17 compiler (for the game cores)
- For the radio: GNU Radio 3.10 (easiest through [RadioConda](https://github.com/ryanvolz/radioconda))

### 2. Build the game cores

```sh
cd games/core
./build.sh                     # builds build/libofdma_games.{so,dylib} and runs the core tests
```

The app looks for the library in `$OFDMA_GAMES_LIB` first, then in `games/core/build/`.

### 3. Run the demo

```sh
cd ofdma-chat
python3 -m ofdma_chat.app.main --demo
```

Open **Games** in the left rail, start a Ludo match, add computer players and press **Start match**.

### 4. Simulate a full mesh (needs GNU Radio)

```sh
source ~/radioconda/bin/activate          # wherever RadioConda is installed
cd gr-ofdma_mesh && ./build.sh            # builds, installs into RadioConda, runs the test suites

ofdma_sim.py --stations 5 --duration 60 --mac
ofdma_sim.py --stations 5 --duration 90 --mac --loss 28                   # weak links, half duplex
ofdma_sim.py --stations 5 --duration 115 --mac --event "20 kill 3" --event "32 start 3"
```

To use the app over Fake Air, start the hub and one station per app:

```sh
ofdma_fake_air.py &                                 # the simulated room
ofdma_station.py --id 0 --radio fake --mac &        # station 0; repeat with --id 1, 2 ...
python3 -m ofdma_chat.app.main --station 0 --data /tmp/st0
```

Or in GNU Radio Companion: run `examples/fake_air_hub.grc`, then one copy of
`examples/ofdma_mesh_chat_station.grc` per station. Each station keeps its chats in
`~/.ofdma-chat/station<N>`; `--data DIR` picks another folder, so several copies of the app can
run on one computer.

---

## Running on real radios

Each E200 on its own computer (or several on one computer with separate gigabit ports), with
the radio's IIO address:

```sh
ofdma_station.py --id 0 --radio real --uri ip:192.168.1.10 --mac
ofdma_station.py --id 1 --radio real --uri ip:192.168.1.11 --mac
python3 -m ofdma_chat.app.main --station 0          # on each computer, with its own id
```

A suggested start: radios a few metres apart, TX attenuation 10 dB, RX gain 40 dB. Every station
should print `synced to 0` and hear the others well above 10 dB. Keep the default IIO buffers
(32768 samples each way), keep laptops on mains power, and add `--realtime` where the OS allows
it. The station watches the radio's own underflow and overflow flags and re-measures its timing
at once when samples are lost (`--no-slip-watch` turns that off). If the log keeps showing
`radio RX overflow`, `--rx-buffer 65536` loses less for 17 ms more delay. At very close range
(under a metre) try RX gain 30 dB and TX attenuation 20 dB. Two E200s have run on air so far;
see [`gr-ofdma_mesh/README.md`](gr-ofdma_mesh/README.md) and
[`docs/PROGRESS.md`](docs/PROGRESS.md).

---

## Tests

```sh
cd ofdma-chat
python3 tests/test_wire.py          # message encoding
python3 tests/test_engine.py        # sync, groups, files, random storms
python3 tests/test_calls.py         # voice calls and the jitter buffer
python3 tests/test_game_cores.py    # C++ cores through ctypes
python3 tests/test_games.py         # 5-station Ludo and arena with a spectator, with loss
python3 tests/test_app_files.py     # pictures, shared replays and group colours in the app
python3 tests/test_requirements.py  # requirements.txt lists all the app imports
QT_QPA_PLATFORM=offscreen python3 tests/test_app_smoke.py   # every screen; fails on any QML warning
python3 tests/e2e_fake_air.py       # the real MAC over Fake Air (needs the built module)
```

The radio module runs its own suites with `ctest` (LDPC, PHY scenarios, Fake Air, MAC and storms).

---

## Repository layout

```
.
├── gr-ofdma_mesh/          GNU Radio module
│   ├── lib/                C++ PHY, LDPC codec, Fake Air, blocks, C++ tests
│   ├── python/ofdma_mesh/  E200 block, MAC, app bridge and client, tests
│   ├── apps/               ofdma_sim.py, ofdma_station.py, ofdma_fake_air.py
│   ├── grc/                blocks for GNU Radio Companion
│   └── examples/           flowgraphs: Fake Air hub, station, station with MAC
├── ofdma-chat/             the chat engine and app
│   ├── ofdma_chat/         engine, wire format, calls, games protocol
│   │   └── app/            PySide6 backend, QML pages and components, 3D renderers
│   └── tests/
├── games/core/             C++17 Ludo and arena cores, snapshots, C API, tests
├── docs/                   plan, progress, design notes and screenshots
├── third_party/            5G NR LDPC base graphs (Sionna, Apache 2.0)
├── tools/                  table generators (LDPC, sine)
└── assets/                 README banner, diagrams and GIFs
```

---

## Measured results

| What | Result |
|---|---|
| Chat latency, 5 stations, strong links | 37 to 47 ms median |
| Chat latency, weak links | 72 to 91 ms median |
| Voice call, clean link | rings in 0.1 s, 86 ms mouth to ear, quality 0.95 |
| Voice loss on a busy weak link | 7.6% down to 0.6% with real-time backoff |
| Game messages delivered, 5 stations | 99.97% |
| Arena host traffic | about 22 kbit/s |
| Ludo computer player (careful level) | wins 527 of 600 games against random play |
| Arena determinism | 20 of 20 AI matches replay bit for bit |
| LDPC decoding | 0.1 to 0.6 ms per frame |

All measured in simulation (Fake Air) on Linux and macOS. Details in [`docs/PROGRESS.md`](docs/PROGRESS.md).

---

## Status and roadmap

| Step | Status |
|---|---|
| 1. Modem, MAC and Fake Air | ✅ Done in simulation, first runs on two E200s · ⏳ on-air test with more |
| 2. Chat app with calls and files | ✅ Done · ⏳ group calls |
| 3. Game Hub with Ludo and arena battle | ✅ Built, tested on simulated stations and over Fake Air · ⏳ radio runs |
| 4. Customisation, hardening, packaging | ⏳ Not started (themes and a theme editor already exist) |

Not built yet: group calls, chat folders and end-to-end encryption.

---

## Documentation

| Document | What is in it |
|---|---|
| [`docs/PLAN.md`](docs/PLAN.md) | Goal, core design and the four steps with their checks |
| [`docs/PROGRESS.md`](docs/PROGRESS.md) | What is done, test results, known gaps, how to build |
| [`docs/design/modem.md`](docs/design/modem.md) | PHY: frame, sync, coding, self-interference |
| [`docs/design/mac.md`](docs/design/mac.md) | MAC: ARQ, scheduling, link adaptation |
| [`docs/design/chat-engine.md`](docs/design/chat-engine.md) | Replicated log, groups, files, catch-up |
| [`docs/design/voice-calls.md`](docs/design/voice-calls.md) | Calls, Opus, jitter buffer |
| [`docs/design/app.md`](docs/design/app.md) | The PySide6 and QML app |
| [`docs/design/game-hub.md`](docs/design/game-hub.md) | Game cores, lobby, netcode, spectators, replays, 3D look |
| [`gr-ofdma_mesh/README.md`](gr-ofdma_mesh/README.md) | The radio module, Fake Air and simulations |
| [`ofdma-chat/README.md`](ofdma-chat/README.md) | The chat app and its tests |

---

## Credits

- 5G NR LDPC base graphs from NVIDIA Sionna, Apache 2.0 (`third_party/sionna_ldpc/`).
- Built on [GNU Radio](https://www.gnuradio.org/) and [Qt for Python](https://doc.qt.io/qtforpython-6/).
- The GNU Radio module skeleton comes from `gr_modtool` (GPL-3.0 files from the Free Software Foundation).

<p align="center"><sub>Made with radios and a lot of subcarriers 📡</sub></p>
