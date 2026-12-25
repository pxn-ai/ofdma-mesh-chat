# OFDMA mesh chat: progress

Last updated 24 Dec 2026.

## Where things stand

| Step | Status |
|---|---|
| 1. Modem, MAC and Fake Air | Done in simulation. First runs with two E200s on 17 Dec; more radios and full duplex still to try on air. |
| 2. Chat app with calls and files | Done except group calls (so the "5-way call" check is open). |
| 3. Game Hub with Ludo and arena battle | Built and tested in the cloud on simulated stations (13 Dec) and over Fake Air (24 Dec). Radio runs still to do. |
| 4. Customization, hardening, packaging | Not started (theme editor and 8 themes already exist from Step 2). |

## Step 1 results

**6 Dec, cloud (Linux)**
- LDPC codec: every base graph and lifting size passes, CRCs match, decoding takes 0.1 to 0.6 ms per frame, thresholds measured for all 28 MCS.
- PHY: 5 scenario tests at 100% delivery (3 to 5 stations, half duplex, failover, merge, rejoin).
- Fake Air runs 5 stations in real time (the channel model alone runs 2.4 times real time).
- MAC: 25/25 tests, plus 300 random storm runs with no problems.
- Latency, strong links: chat 40 ms median, game messages 41 ms.
- Latency, weak links: chat 91 ms median (95% under 0.9 s, was 4.6 s before fixes), game 69 ms.
- All 7 test suites pass.
- Bugs fixed on the way: a stopped station froze the air; sample jumps; turn order after rejoin in half duplex; chat stuck behind files (scheduler); half-duplex blocks built two turns ahead; a file reported failed though it arrived; a station waiting forever after a one-way outage; messages on one-way links never failing.

**7 Dec, Mac (macOS 27, RadioConda)**
- `build.sh` works with Apple's compiler and linker against RadioConda's C++ library; 7/7 suites pass.
- 5-station simulation in real time: chat 37 ms median, 99.97% of game messages delivered.
- Fixed: the MAC test suite picked up the installed copy instead of the build.

## Step 2 results

**12 Dec, Mac**
- PySide6 6.8.2 with Qt Multimedia installed into RadioConda (29 packages added, none changed).
- App smoke test passes on macOS (51 s).
- Unit tests on the Mac: wire 3/3, engine 11/11, calls 8/8.
- End to end with the real MAC over Fake Air: 3 stations chat 45 ms median; 5 stations pass.
- Slow messages seen earlier were the simulated air running at 0.3 times real time on a busy Mac; the test now reports delays on the air clock.
- Voice notes: Ogg Opus about 13 kbit/s, checked with FFmpeg.
- Calls: 86 ms mouth-to-ear on a clean link; call quality measure fixed; jitter buffer sheds stall delay in about 3 s (was 10 s).
- MAC real-time backoff (`rt_mcs_backoff = 2`): voice loss on a weak link 7.6% down to 0.6%; MAC 26/26 plus 100 storm seeds; Mac ctest 7/7.
- Final 5-station run: call rang in 0.1 s, quality 0.95/0.97, 86 ms mouth-to-ear, nothing lost, chat median 47 ms (max 185 ms).
- Weak link (28 dB loss): call quality 0.93/0.96, about 200 ms mouth-to-ear, chat median 72 to 78 ms.

**13 Dec, cloud (Linux, Python 3.13, no GNU Radio or PySide6)**
- Chat tests from the 12 Dec snapshot still pass: wire 3/3, engine 11/11, calls 8/8.

## Step 3 results

**13 Dec, cloud (Linux, Python 3.13, PySide6 6.12.1, no GNU Radio)**
- C++ game cores build with CMake and g++; core tests 3/3 (Ludo, arena, snapshots).
- Ludo: 10 house rules, AI at three levels; the careful AI wins 527 of 600 games against random play.
- Arena: integer physics, drift, ricochets, crates, power-ups, shrinking zone, AI; 20 of 20 AI matches replay bit for bit.
- Snapshots: 919 bytes full, 68 bytes per one-tick delta on average; the host's arena traffic is about 22 kbit/s.
- Python tests: wire 3/3, engine 11/11, calls 8/8, game bindings 3/3, game protocol 6/6 (rerun in a fresh copy after the spectator work).
- Game protocol: 5-station Ludo and arena matches with a spectator joining mid-match finish with no desyncs, also at 10% and 20% loss; the spectator is in step within 0.2 s.
- App smoke test, now with Ludo, arena, replays and the Game Hub, passes offscreen (69 s; 94 s with the spectator steps added later). Screenshots in `docs/screens/`.
- Arena spectator views (13 Dec evening): follow, free and whole-arena camera, minimap, kill list, scoreboard and knockout replays that play by themselves while watching. Every knockout clip frame matches the host's state, also at 20% loss. App smoke test with the spectator steps passes offscreen (94 s). Screenshots `7-watch-follow.png` and `8-knockout-replay.png`.
- Details and what differs from the design: `design/game-hub.md`, "As built, 13 Dec".

## Modern UI refresh

**13 Dec late evening, cloud**
- Left navigation rail on wide windows: Chats (unread count), Games (dot while a match is live), Network (link state dot), New chat, Settings and your own picture. Narrow windows keep the old top-bar buttons.
- Midnight theme retuned: deeper background, violet accent with a sky-blue second accent, violet-to-purple outgoing bubbles, rounder corners, softer wallpaper.
- Game Hub redrawn: big Ludo and Arena battle tiles with drawn art and a New match button, an "On the air" list with game icon, pulsing LIVE tag, seat dots, Join and Watch, an empty state card, and replays as tiles. The Game Hub panel is wider (620 px) than other panels (440 px).
- Game lobby redrawn: seats as coloured tiles in a 2 by 2 grid with status chips, bigger Start, Ready and Invite buttons, and house rules as one grouped list with switches and minus and plus steppers.
- New message banners sit below the chat header and move left of an open side panel instead of covering it.
- Settings' Game Hub row now opens the Game Hub (it still said "Soon").
- Tests in a fresh copy after the change: wire, engine, calls, game bindings and game protocol all pass; app smoke test passes offscreen (93 s), no QML warnings.
- Screenshots: `screens/ui-before-after.png`, `9-modern-chat.png`, `10-modern-gamehub.png`, `11-modern-lobby.png`, `12-modern-arena-watch.png`. Screens 1 to 8 show the earlier look.

## 3D look

**14 Dec morning, cloud**
- Ludo is a tilted wooden board in perspective: raised squares, sunken yards with token cups, a lit centre pyramid, and upright shaded pawns that hop square by square when they move, arc home when captured, and bob with a glowing ring when you can move them.
- The die is a real 3D cube (`render3d.py`, `Dice3D`) that tumbles and bounces when it is rolled.
- The arena is 2.5D: walls and crates stand up with a lit top and darker sides and cast shadows; tanks have shadows, moving treads, a shaded hull and dome turret and a boost flame; shots glow; pickups are spinning gems; knockouts are a fireball with a shock ring, sparks and smoke; the camera shakes when the vehicle you follow is hit.
- Chat screens have depth: buttons are raised keys that press down, avatars are lit balls, bubbles have a side lip and gloss and flip in when they arrive, the open chat row lifts off the list, the active nav button is a raised gradient pill, the message field is sunk into the bar, and side panels swing open like a door.
- Game Hub tiles are raised slabs that tilt toward the pointer with a moving glare; the Ludo tile has a spinning 3D die over circling pawns, the Arena tile a vehicle driving round the zone. Lobby seats stand up off the page in their colour and pop in when someone sits; empty seats breathe.
- No shader effects are used (they draw nothing in the offscreen renderer), so shadows are stacked translucent shapes (`Shadow.qml`). Settings > Appearance > Animations still turns the motion down or off.
- Tests in a fresh copy after the change: wire, engine, calls, game bindings and game protocol all pass; app smoke test passes offscreen (95 s), no QML warnings. Narrow window checked.
- Screenshots: `screens/3d-before-after.png`, `13-3d-chat.png` to `20-3d-network.png`.

## Radio stats

**17 Dec, cloud**
- New **Radio stats** page, opened from Network (a row at the top, or tap a station's link card to jump to its card). It shows:
  - this station: sync state, coordinator, full or half duplex, frequency offset and loop delay;
  - **Received band**: the spectrum across all 128 bins with the five sub-bands marked, averaged over a quarter second;
  - **SNR per subcarrier** across the whole band;
  - one card per station heard: its **constellation** (the station's own QAM), **EVM** (% and dB), SINR, MCS in and out, residual frequency offset, timing offset, rx and tx rate, block error rate, **per-subcarrier SNR** with the channel gain drawn over it, and a 30 s SINR history.
- Where the numbers come from: the PHY (`phy_core`) measures them while it receives and the `mesh_phy` block posts them on a new `stats` message port 4 times a second. The MAC passes them to apps that ask for them (`"radio": true` in hello), as a `radio` event with the constellation points packed as int8. Stats never go over the air.
- The MAC sends chat text at the lowest MCS that fits, so short messages are QPSK even on a strong link. The constellation therefore keeps the highest-order QAM heard from that station in the last 5 s, and its header names the MCS those points came from.
- The page refreshes at most 5 times a second while open and once a second otherwise; cards are kept per station so the plots don't flicker.
- Fake Air check, 5 stations, station 3 put behind 66 dB of path loss (the hub's `loss` command sets the whole loss, it does not add to it): station 0 hears 1 at 29 dB SINR and EVM 3.7%, 2 at 27 dB, 4 at 33 dB, and the weak station 3 at 18 dB with EVM 12.9% and a visibly noisy 16-QAM picture at MCS 6.
- Tests, all passing in the cloud: ctest 8/8 (new `qa_mac_radio`: message packing and that only apps that ask get radio events; `qa_phy` also checks the stats), chat tests wire, engine, calls, new `test_radio` (9 tests), game cores and games, `test_app_smoke` offscreen with the new page (50 s), and `e2e_fake_air.py` with 5 stations (266 messages, no problems, voice call fine).
- Fixed on the way: the app's `--script` steps used coarse timers, so two steps a second apart could run together late in a script; they now use precise timers.
- Screenshots: `screens/21-radio-network.png`, `22-radio-stats.png`, `23-radio-stations.png`, `24-radio-weak-link.png`. `tests/radio_screens.py` makes them again.
- Still to check on real radios: the spectrum and EVM with the E200's own gain control and real noise, and the page on the Mac screen.

## First radio run: one-way link

**17 Dec, cloud** (from screenshots of the first E200 run: MacBook = station 1, coordinator, `--buffer 32768`; Ubuntu PC = station 0, default buffer)
- What was seen: Ubuntu heard the Mac at 25 dB SINR and 256-QAM, but the Mac never decoded Ubuntu (station 0 "not heard", MCS in "–") although Ubuntu's sub-band stood about 30 dB above the noise on the Mac's spectrum. Chat from Ubuntu had reached the Mac a few minutes before, so the link worked and then went one-way.
- Most likely cause, reproduced over Fake Air: samples lost or added between the Ubuntu PC and its E200 (an IIO overflow or underflow) moved Ubuntu's loop delay. Ubuntu re-locked to the Mac's sync but kept transmitting with the old loop delay, so its frames reached the Mac hundreds of samples off the frame grid: energy on the spectrum, nothing decodable. Two checks that should have caught it could not fire: a noise-level pilot estimate (-7 dB) counted as "own echo found", and in half duplex the echo was only compared with the coordinator in frames where the coordinator was readable, which is never in the follower's own turn. With the Mac in half duplex and hearing no one, it also gave itself every frame, so a returning station could only be heard under the Mac's own transmission.
- Fixes (PHY): own echo counts as found only above 10 dB SINR; a follower checks its echo against the coordinator's last good timing when the coordinator is not readable; half duplex has a join frame every 8th frame where scheduled stations stay quiet and an unlisted station says hello. Over Fake Air with a 72 ms coordinator loop delay, a 1000-sample slip at the follower in half duplex went from 0 of 238 blocks decoded to 100% (it re-measures its loop delay within 0.4 s); a 37-sample slip in full duplex went from 15 of 472 to 100%.
- Also fixed: the spectrum read about 21 dB too high (averaged per frame instead of per symbol; the app's axis is now -100 to -10 dBFS), and starting a station with `--duplex on` or `off` crashed in the MAC's first log line.
- The 72.65 ms loop delay on the Mac is the 32768-sample IIO buffers (about 4 TX buffers plus one RX buffer at 1.92 MS/s). It is within the 102 ms limit and harmless by itself; with the default 8192 it is about 20 ms. Different loop delays on the two stations are fine (each measures its own).
- New `qa_phy` options for these cases: `--rx-delay`, `--rx-jump`, `--late`, `--cut`, `--hd-on`; new ctests `qa_phy_slip_hd` and `qa_phy_slip`, and a MAC start test in `qa_mac_radio`.
- Tests, all passing in the cloud: ctest 10/10, chat tests wire, engine, calls, radio, `test_app_smoke` offscreen, `e2e_fake_air.py` with 5 stations (264 messages, no problems), and a 2-station half-duplex MAC run with station 0 killed and restarted (no problems). Game tests were not rerun (no game code changed).
- Still to check on radios: rebuild both stations, run them again and watch for the PHY lines `own echo lost` / `own echo is N samples off` followed by `loop delay measured`, which show a slip being caught.

## Lessons from WaveLink: buffers and slip watch

**17 Dec, cloud** (from the WaveLink CDMA project, which ran on the same E200s and computers)
- What WaveLink found: underruns on the transmit side were the main cause of sudden loop delay jumps; a 65536-sample TX buffer at 4 MS/s (16 ms) gave zero underruns where 16k and 32k did not; the MacBook had real underruns at 32k; an Ubuntu laptop on battery lost RX buffers; a delay jump could also come with no flag at all; very close range (0.5 m) at rx-gain 40 / tx-att 10 overloaded the receiver and dropped the SNR by about 3 dB.
- Adopted here: separate IIO buffers, TX 32768 (17 ms at 1.92 MS/s) and RX 16384, with `--tx-buffer` and `--rx-buffer` (`--buffer N` still sets both); a `slip_watch` block that reads the radio's underflow and overflow flags ten times a second and tells the PHY at once (TX underflow: measure the loop delay again after one more full-power segment; RX overflow on a follower: find the coordinator's timing again); `--realtime` asks the OS for real-time scheduling; the station's status lines show `radio slips N, re-measured M`.
- Over Fake Air with a 130000-sample coordinator delay, a reported 15000-sample jump at the coordinator brought its own loop delay back in 0.18 s instead of 0.30 s through the echo-lost check; a follower's reported jump in 0.18 s instead of 0.45 s.
- Not adopted yet: excusing frame losses next to a slip in link adaptation, timing feedback from the coordinator, and requiring two agreeing measurements before trusting a new loop delay.
- New tests: ctests `qa_phy_slip_report` and `qa_phy_slip_report_hd` (`qa_phy --slip-report`), and `qa_slip_watch` (fake register: flags become reports and are cleared, stale flags at start are ignored, no radio turns the watch off with a log line).
- Tests, all passing in the cloud: ctest 13/13, chat tests wire, engine, calls, radio, `test_app_smoke` offscreen, `e2e_fake_air.py` with 5 stations (262 messages, no problems), and a 2-station half-duplex MAC run with station 0 killed and restarted (no problems). Game tests were not rerun (no game code changed). The slip watch could not be tried against a real E200 register in the cloud.
- Still to check on radios: rebuild on both PCs, run with the new defaults (no `--buffer`), keep the Ubuntu laptop plugged in, and watch for `radio TX underflow` / `radio RX overflow` lines followed by `loop delay measured`. If the SNR still drops at close range, try `--rx-gain 30 --tx-att 20`.

## Fixes from the December review

**24 Dec, cloud** (from a review of main on 23 Dec: every problem was reproduced first, and each fix has a test that fails without it)
- Arena: the host sent its snapshots to every station in range, and the MAC sends at the speed of the weakest station addressed. One bystander with a poor link (about 5 dB) took a match from 30 pictures a second to between 0 and 4. They now go only to the match's players and watchers.
- Finished matches: announced every 2 s until the host closed the app (six of them: 3 packets a second, half an hour later). Now for one more minute; they leave the lists ten minutes after that. Closing an arena lobby before the start no longer fails.
- Replays shared into a chat can be played by everyone who gets them, from the message. A damaged file is refused, or stops at its last good board.
- Files up to 64 kB are sent along with their message, but receivers threw them away, or asked for pictures and voice notes a second time at once. They now keep them: a 30 kB picture to four stations now puts 30 kB on the air instead of 151 kB.
- Phone photos arrive the right way up, and see-through pictures stay PNGs instead of getting a black background.
- Groups keep their colour when the app starts again.
- IIO buffers of 65536 samples work: the PHY's history follows from the loop delay search range. Before, the loop delay was measured wrong from about 200000 samples on.
- The RX buffer defaults to 32768 samples, like TX. Receiving on the MacBook for a minute at each size lost 3 s of signal with 8192, 1.2 s with 16384, 0.08 s with 32768 and nothing with 65536.
- `ofdma-chat/requirements.txt`: the README's install line left out numpy, so the app did not start.
- Games over Fake Air with the real modem and MAC, four stations (host, player, watcher, bystander; a script outside the repo): arena 30.0 pictures a second at the player and the watcher with strong links, and 20.8 with the bystander at the edge of reach, which switches the network to half duplex (3.6 before the fix). Ludo: 71 moves in 12 s, every board the same.
- Tests, all passing in the cloud: ctest 15/15 (new `qa_phy_big_buffers` and `qa_buffers`), chat tests wire 3/3, engine 12/12, calls 8/8, radio 9/9, game bindings 3/3, games 10/10, new `test_app_files` 4/4 and `test_requirements`, 50 more random storms, `test_app_smoke` offscreen (97 s), and `e2e_fake_air.py` with 5 stations (269 messages, no problems, voice call 86 ms mouth to ear).
- Still to check on radios: rebuild on both PCs, start them without `--buffer` and watch the loop delay and the `radio RX overflow` lines.

## Known gaps

- On real E200s only two radios have run so far, in half duplex (17 Dec). Three or more, full duplex, calls, files and games are still to try.
- Game Hub not yet run on radios.
- The arena screen draws the newest snapshot; smoothing other vehicles 100 ms behind is written but not used on screen.
- Group calls not built, so the 5-way call check is open; also push-to-talk and video.
- Chat folders and end-to-end encryption not built.
- The MAC is Python, not C++ as first planned (fast enough in every test so far).
- zlib, not zstd, in the wire format.
- Measured throughput range 24 to 730 kbit/s depending on links and MCS.

## Next steps

1. On both PCs: rebuild the radio module and run the two E200s again with the default buffers.
2. On the Mac: build the game cores (`games/core/build.sh`) and run the game tests and app there.
3. Add Ludo and arena matches with 5 stations and a mid-match spectator to `tests/e2e_fake_air.py` (so far a script outside the repo runs them with 4).
4. On the Mac: watch a match on one station while others play, to check the spectator views and the 3D look (and its speed) on a real screen.
5. On E200s: three or more radios, full duplex, calls, files and games. Then group calls, then Step 4.

## How to build and test

On the Mac, in a terminal:

```
source ~/radioconda/bin/activate     # wherever RadioConda is installed
cd gr-ofdma_mesh
./build.sh                      # builds, installs into RadioConda, runs the tests
```

On Ubuntu with RadioConda:

```
source /path/to/radioconda/bin/activate
cd gr-ofdma_mesh
cmake -B build -G Ninja -DCMAKE_INSTALL_PREFIX=$CONDA_PREFIX -DCMAKE_PREFIX_PATH=$CONDA_PREFIX -DLIB_SUFFIX=""
cmake --build build && cmake --install build
cd build && ctest --output-on-failure
```

Simulated mesh, no radios:

```
ofdma_sim.py --stations 5 --duration 60 --mac
ofdma_sim.py --stations 5 --duration 90 --mac --loss 28     # weak links, half duplex
ofdma_sim.py --stations 5 --duration 115 --mac --event "20 kill 3" --event "32 start 3"
```

Chat tests and app:

```
cd ofdma-chat
python3 tests/test_wire.py
python3 tests/test_engine.py
python3 tests/test_calls.py
python3 tests/test_radio.py
python3 tests/test_requirements.py
python3 tests/test_app_files.py      # needs PySide6
python3 tests/test_app_smoke.py      # needs PySide6
python3 tests/e2e_fake_air.py        # real MAC over Fake Air (needs the built module)
```

Game cores and game tests:

```
BUILD_DIR=/tmp/ogb sh games/core/build.sh          # builds libofdma_games and runs the C++ tests
export OFDMA_GAMES_LIB=/tmp/ogb/libofdma_games.so  # on the Mac: libofdma_games.dylib
cd ofdma-chat
python3 -m unittest tests.test_game_cores tests.test_games
GAME_LOSS=0.2 python3 -m unittest tests.test_games # with 20% of packets lost
python3 tests/test_app_smoke.py                    # includes the games when the library loads
python3 -m ofdma_chat.app.main --demo        # app with four bot stations, no radio
python3 -m ofdma_chat.app.main --station 0   # app on station 0 (start the station first)
```

Real E200s: `ofdma_station.py --id 0 --radio real --uri ip:192.168.1.10 --mac`, one per radio (see gr-ofdma_mesh/README.md).
