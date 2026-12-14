# OFDMA chat and games: project plan

Exported 13 Dec 2026 from the project plan (revision 22, first written 6 Dec 2026). Each "done when" check is marked:

- `[x]` done and tested
- `[ ]` not done yet
- *Note* lines say where the build differs from the plan.

## Goal and core design

Five stations chat, call and play two games over a 5-radio OFDMA network in which every station transmits and receives at the same time. Each step below ends with something usable, so the project stays useful even if a later step slips.

OFDMA lets several stations transmit at once by giving each its own subcarriers. Full duplex comes from the AD9361 running its transmitter and receiver at the same time; in this mesh both sit on 2.45 GHz.

The network is a mesh with no hub. Each station owns one sub-band of subcarriers and transmits only there, while receiving the whole band, so it hears all four others in every frame. One station, the coordinator, also sends a short sync symbol each frame for the others to lock to; if it leaves, the next station takes over.

The cost of same-band full duplex is self-interference: each radio hears its own transmitter far louder than its peers. The modem fights it with exact time alignment, guard subcarriers, digital cancellation of its own signal and per-link adaptive modulation. A time-slotted half-duplex schedule is the fallback when a link cannot cope.

Every station runs the same software stack:

| Layer | Language | What it does |
|---|---|---|
| UI | QML (Qt Quick) through PySide6 | Chat, calls, games, themes, animations, sounds |
| App and protocol | Python | Messages, presence, history sync, game lobby, encryption |
| Game cores | C++ | Deterministic rules and physics, shared by server and clients |
| Modem MAC | C++ | Selective-repeat ARQ, link adaptation, traffic classes; ZeroMQ API to the app |
| Modem PHY | C++ blocks for GNU Radio 3.10 | OFDMA, sync, self-interference cancellation, 5G NR LDPC |
| Radio | E200 with IIO firmware | Real E200 over gigabit Ethernet, or a Fake E200 in Fake Air |

*Note:* the MAC was built in Python (`mac_core.py`), not C++. It keeps up with 100 frames per second easily, and the PHY and LDPC decoder, where the heavy work is, are C++.

## Step 1: Build the OFDMA mesh radio link

Step 1 delivers a mesh modem in which all five stations transmit and receive in the same band at the same time. The same GNU Radio flowgraph runs on the real E200s or on Fake E200s connected through a simulated Fake Air.

| Parameter | Starting value | Reason |
|---|---|---|
| Centre frequency | 2.45 GHz, transmitter and receiver on the same frequency | One shared band for the whole mesh |
| Sample rate | 1.92 MS/s, later 3.84 MS/s | Light load on hosts and Ethernet |
| FFT size and subcarrier spacing | 128 points, 15 kHz | Wide spacing tolerates leftover frequency error |
| Cyclic prefix | 32 samples (16.7 µs) | Room for timing error between stations |
| Sub-bands | 5 × 12 subcarriers, 2 guard subcarriers between them | One sub-band per station, fixed by station ID |
| Frame | 10 ms: a sync symbol, then 119 symbols with a pilot symbol every 6 | One transport block per station per frame |
| Modulation | QPSK, 16-QAM, 64-QAM, 256-QAM | Chosen per link from measured SINR |
| Coding | 5G NR LDPC, both base graphs, with NR rate matching and CRC | Code rate adapts per link along an NR-style MCS table |
| Retransmission | Selective-repeat ARQ per station pair | Reliable chat and files without stalling voice or games |

Each station's sub-band carries from about 26 kbps at the most robust setting to about 830 kbps at 256-QAM, before retransmissions. *Note:* measured as built, 30 to 912 bytes per frame, which is 24 to 730 kb/s.

- **Sync and coordinator:** the lowest-numbered station on air sends a sync symbol at the start of every frame. The others lock their timing and frequency to it, and the next station takes over if it disappears.
- **Frequency and clock:** each station measures its offset from the coordinator, pre-corrects its transmitter, and slips single samples to follow the ±2 ppm clock drift.
- **Alignment from its own echo:** every station hears its own transmission, so it measures where its own frames land and shifts its transmitter until they line up with the coordinator's frames. All five then arrive aligned at every receiver.
- **Self-interference:** the receiver subtracts a model of its own transmission, guard subcarriers keep leakage out of neighbouring sub-bands, and adaptive modulation steps down when SINR falls. A half-duplex schedule, where each station gets frames to listen without transmitting, is the fallback.
- **Receiver:** one FFT over the whole band, per-station channel estimation from pilots, equalization and soft bits, then LDPC decoding in its own thread.
- **MAC:** per-destination queues in four classes (voice, game, chat, bulk), selective-repeat ARQ with acknowledgements in every frame, and link adaptation from SINR reports and ACK history.
- **One flowgraph, two modes:** the station flowgraph has a radio mode setting. Real mode uses the E200 through IIO; fake mode swaps in Fake E200 blocks that stream to the Fake Air flowgraph.
- **Fake Air:** a GNU Radio flowgraph that joins up to five Fake E200s and models per-radio frequency and clock errors, path loss, self-interference isolation, multipath, phase noise, transmitter non-linearity, noise and 12-bit converters.
- **App API:** a ZeroMQ socket per station for sending and receiving messages and reading link statistics.

Step 1 is done when these tests pass:

- [x] LDPC, rate matching and QAM pass known-answer and error-rate tests for every MCS
- [x] Five Fake E200s form a mesh in Fake Air and every pair exchanges data in both directions at once
- [x] Adaptive modulation reaches 256-QAM on clean links and steps down as SINR drops
- [x] Selective-repeat ARQ delivers every message with 10% random block loss. *Note:* the MAC delivers out of order on purpose (no head-of-line blocking); the chat engine puts messages in order.
- [x] The station flowgraph builds and runs in fake mode on your Mac (7 Dec, again 12 Dec)
- [ ] Two to five real E200s form the mesh on air, which needs your radios

## Step 2: Build the app shell and the chat app

Step 2 delivers the shared app shell with its theme engine, plus a chat app with WhatsApp- and Telegram-class features running over the modem API.

- **App shell and design system:** one PySide6 and Qt Quick app with chats, calls and games. Every screen takes its look from theme tokens (colours, fonts, corner radius, bubble style, wallpaper, sound pack, animation intensity), so later screens inherit customization for free. Qt Multimedia plays sounds, and Qt Quick particles and shaders drive effects such as reaction bursts.
- **Protocol:** compact binary messages (MessagePack or Protocol Buffers, compressed with zstd) with unique IDs and reliable delivery over the modem's chat class. Each station keeps its own history, so a station that was offline catches up from its peers when it rejoins. *Note:* built with MessagePack and zlib (zlib ships with Python).

| Area | Features |
|---|---|
| Chats | One-to-one, groups and an all-stations channel; replies, forwards, edits, delete for everyone, reactions, @mentions, pins, polls, drafts, scheduled messages, search |
| Status | Sent, delivered and read ticks; typing and recording indicators; online and last seen; live link quality per contact as SNR and signal bars |
| Media | Images auto-compressed to fit the link; files with progress and resume; voice notes; stickers and animated emoji sent as IDs from locally installed packs |
| Calls | Full-duplex voice calls, one-to-one and group, using Opus at about 12 to 24 kbps; push-to-talk walkie-talkie mode; low-resolution video calls as a stretch goal at 7.68 MS/s |
| Profiles and organization | Avatars, bios, chat folders, pin, mute and archive, per-chat wallpaper and notification sound, desktop notifications |
| Privacy | Optional end-to-end encryption with libsodium (X25519 and ChaCha20-Poly1305), only where the chosen band allows encryption |

*Note:* built so far: everything in the Chats, Status and Media rows, one-to-one voice calls, profiles, pin, mute and archive, per-chat wallpaper and sounds. Not built yet: group calls, push-to-talk, video calls, chat folders and end-to-end encryption.

Step 2 is done when:

- [x] All five stations chat in a group with ticks, typing indicators and reactions working (5-station end-to-end run over Fake Air, 12 Dec)
- [ ] A 5-way voice call runs while a 1 MB file transfers in the background. *Note:* one-to-one calls pass over Fake Air alongside a 300 kB file; group calls are not built yet.
- [x] A station that was offline catches up on missed messages within a minute of rejoining (antenna off for 20 s, all stations agree 0.2 s after it returns)

## Step 3: Build two games with spectator mode

Step 3 delivers a turn-based and a real-time game on one shared game framework, with spectator mode open to players and non-players alike. Both open from a separate Game Hub that lists the games, open lobbies and live matches.

- **Hosting:** the station that opens a match hosts its game server, and in the mesh every player is one radio hop from it. Rules and physics live in deterministic C++ cores shared by server and clients.
- **Lobby:** invite from any chat, ready check, seat swapping, and AI players to fill empty seats.
- **Spectator mode:** a Watch live card in chat and a list of running matches in the Game Hub. Anyone can join or leave at any time, and late joiners catch up from a snapshot plus the action log. Eliminated players drop straight into spectating.
- **Spectator extras:** a spectator chat, emoji reactions that float over the game, and a live viewer count. Spectating costs no extra radio capacity, because every transmission in the mesh already reaches every station.
- **Replays:** every match is saved as its action log, so it can be replayed or shared later.

**Turn-based: Ludo** (2 to 4 players, everyone else can watch)

- Classic rules with house-rule options such as a six to enter, safe squares, team play and a move timer.
- Animated dice and tokens, with AI players to fill empty seats.
- Spectators watch the board live with the move history and can follow any player.
- Radio load is tiny: each roll and move is a few bytes, rolled by the host and replayed by every station on the shared rules core.

**Real-time: top-down arena battle** (2 to 5 players, free-for-all or teams)

- Vehicle combat with drifting physics, collisions, ricocheting shots, destructible walls, power-ups and a shrinking arena.
- The host simulates 30 ticks per second and sends delta-compressed snapshots that every station hears at once. Clients predict their own movement, reconcile with the server, interpolate others, and hits use lag compensation.
- Spectators get a follow or free camera, minimap, kill feed, live scoreboard and instant replays of each knockout.
- Each player sends only its inputs, and players and spectators share the host's one snapshot stream.

Step 3 is done when:

- [ ] A full 5-station match of each game finishes without a desync while at least one spectator watches
- [ ] A spectator who joins mid-match is in sync within 5 seconds
- [ ] The arena battle feels responsive at the latency measured in step 1

## Step 4: Finish customization, harden and package

Step 4 makes the working system pleasant to customize and safe to leave running, then packages it for Ubuntu and macOS.

- **Theme editor:** live preview of colours, fonts, bubble shapes, wallpapers (animated ones too), sound packs, animation speed and layout density, plus skins for both games. Themes export as small files that stations can send each other over the radio. *Note:* a theme editor with 8 built-in themes already ships with the chat app.
- **Motion and sound pass:** consistent transitions and micro-interactions on every screen, sound cues for key events, and a reduced-motion option.
- **Reliability:** soak tests with all five stations chatting, calling and playing at once for hours, automatic reconnect, and coordinator hand-over when the sync station leaves.
- **Packaging:** a one-command install on top of RadioConda for Ubuntu and macOS, built from a conda recipe for the C++ module and the app. A setup wizard covers radio IPs, role and frequencies, backed by a short user guide.

Step 4 is done when:

- [ ] A new user installs, picks a theme and joins the network on Ubuntu and on macOS using only the guide
- [ ] Five stations run chat, a call and a game together for 3 hours without a crash or a resync

## Assumptions and risks

The plan rests on four assumptions; if one is wrong, step 1 changes first.

- The E200s are the AD9361 version, which covers 2.45 GHz and up to 56 MHz of bandwidth.
- The radios stay on the IIO firmware used in BPSK_Local_RX_TX.grc, with no shared 10 MHz or PPS reference, so all sync happens over the air.
- The target is GNU Radio 3.10.12 from RadioConda. GNU Radio 4 reached release candidate 3 in October 2026 and is not targeted yet.
- The mesh runs at 2.45 GHz in the 2.4 GHz ISM band at low power, with generic antennas on TX1 and RX1 of each E200.

| Risk | Why it matters | Fallback |
|---|---|---|
| Self-interference in same-band full duplex | Each radio hears itself far louder than its peers, which can cap the modulation | Digital cancellation, guard subcarriers, TX and RX antennas spaced apart, lower TX gain; half-duplex schedule as the last resort |
| Alignment without hardware timestamps | OFDMA reception breaks if a station drifts outside the cyclic prefix | Own-echo alignment and continuous tracking first; then the E200's UHD firmware for timed transmission, or a shared 10 MHz and PPS reference |
| Wi-Fi and Bluetooth at 2.4 GHz | Interference raises block errors | ARQ and adaptive modulation absorb it; the setup wizard can move to a quieter frequency |
| Host load, especially on macOS | A dropped transmit buffer shifts the timing | Start at 1.92 MS/s, keep the signal path in C++, count underruns in the debug view |
| Coordinator loss | The timing reference disappears | The next station takes over the sync symbol |
| Scope | An OFDMA modem, chat, calls and two games add up to a lot of work | Each step ends usable, and Fake Air lets app work start before the radios are ready |

## Sources

- [AntSDR E200 on Crowd Supply](https://www.crowdsupply.com/microphase-technology/antsdr-e200): AD9361 and AD9363 versions, ±2 ppm oscillator, libiio and UHD support
- [E200 Getting Started Guide](https://antsdr-doc-en.readthedocs.io/en/latest/device_and_usage_manual/E200_Getting_Started_Guide.html): external PPS and 10 MHz reference input, IIO and UHD firmware
- [GNU Radio news](https://www.gnuradio.org/news/): GNU Radio 4.0.0-RC3, dated October 13, 2026
- [RadioConda installer releases](https://github.com/radioconda/radioconda-installer/releases): latest installer ships GNU Radio 3.10.12.0
