# Game Hub design (Step 3)

The design for Step 3, written before the build and kept as the reference. Built in the cloud on 13 Dec 2026; the section "As built, 13 Dec" at the end says where the build differs from the design below and what is still open.

## Parts

| Part | Where | Language |
|---|---|---|
| Ludo rules core and AI | `games/core/ludo.*` | C++17 |
| Arena physics core | `games/core/arena.*` | C++17, integer math only |
| Snapshot delta codec | `games/core/snap.*` | C++17 |
| C ABI + Python wrapper | `games/core/capi.*`, `ofdma_chat/games/cores.py` | C ABI + ctypes |
| Game protocol (host, lobby, seats, spectators, replays) | `ofdma_chat/games/` | Python |
| Game Hub page, cards, game screens | `ofdma_chat/app/games_ui.py`, `app/qml/pages/GameHub.qml`, `app/qml/components/GameRoom.qml` | Python + QML |

ctypes over a plain C ABI keeps the build to one shared library and needs no pybind11, so it builds the same way with RadioConda on the Mac and with plain g++ on Linux.

## Determinism rules (both cores)

- No floating point in game state. Positions and speeds are fixed point (16.16 in int32), angles are 0..65535 units per turn, sin/cos from a 1024-entry integer table.
- Randomness only from a seeded xorshift generator that is part of the state; the host owns the seed.
- State hashes (FNV-1a 64 over the serialised state) are sent with snapshots and checked by clients: a mismatch is a desync and the client resyncs from the next full snapshot. Tests count desyncs and require zero.

## Hosting

- The station that opens a match hosts it. In the mesh every station is one radio hop from the host, and every transmission reaches every station, so spectators cost no extra air time. A block is sent at the speed of the weakest station it is addressed to, though, so what goes out often is addressed only to those who need it (see `snap`).
- Host role moves nowhere: if the host leaves, the match ends and is saved as a replay (a later version could hand over to the next player using the last snapshot).

## Port 5 (game) records

MessagePack, same envelope style as the chat wire format. `g` names the record kind; every record carries the match id `m`.

| Kind | Delivery | From | Content |
|---|---|---|---|
| `ann` | unreliable, every 2 s until a minute after the end | host | match announcement: game, state (lobby, playing, ended), seats, viewers |
| `join` / `leave` | reliable | anyone | take a seat or watch; leave |
| `seat` | reliable | host | the seat table: who sits where, AI seats, ready flags |
| `rdy` | reliable | player | ready check |
| `opt` | reliable | host | house rules / arena options |
| `start` | reliable | host | seed, options, seat table |
| `act` | reliable | host | Ludo: roll and move, numbered |
| `in` | unreliable, 66 ms lifetime | player | arena inputs for a tick (with the last few ticks repeated) |
| `snap` | unreliable, only to the match's players and watchers | host | arena snapshot: full every 2 s, deltas against the last snapshot each client acknowledged in between |
| `ack` | unreliable | client | last snapshot tick received |
| `sync` | reliable | host | catch-up for a late joiner: last full state plus the action log since |
| `say` / `emo` | reliable / unreliable | anyone | spectator chat, floating emoji reactions |
| `end` | reliable | host | result, and the replay's action log id |

Arena inputs and snapshots use `rt_mcs_backoff` like voice, and the MAC's scheduling puts them with real-time traffic.

## Lobby

- Invite from any chat: a chat card with the game, the host and Join / Watch live buttons (a new chat record kind, so old apps show it as a plain line).
- Ready check, seat swapping, AI players fill empty seats (host runs them).
- Game Hub page lists the games, open lobbies (from `ann`) and live matches with viewer counts.

## Ludo

- Classic rules, 2 to 4 players. House-rule options: six to enter, safe squares, team play (seats 1+3 vs 2+4), move timer, capture bonus, three sixes forfeit.
- The host rolls with the seeded generator and sends each `act`; every station replays it on the shared core, so the board can't disagree.
- AI: scores each legal move (capture, reaching home, entering, leaving danger, blocking) with a small look-ahead on the opponents' next roll. Difficulty sets randomness in the pick.

## Arena battle

- 2 to 5 players, free-for-all or teams. Host simulates 30 ticks per second.
- Vehicles with drift (lateral grip), circle-vs-segment and circle-vs-circle collisions, ricocheting shots, destructible wall tiles, power-ups and a shrinking arena.
- Clients predict their own vehicle, reconcile with the host's snapshot, interpolate others about 100 ms behind; the host rewinds for hits (lag compensation, up to 200 ms).
- Snapshot delta codec: per-entity field masks against the acked baseline, zig-zag varints, then zlib for full snapshots.
- Spectators: follow or free camera, minimap, kill feed, scoreboard, instant replay of each knockout (from the snapshot history).

## Spectators and replays

- Anyone joins or leaves at any time. A late joiner gets `sync` (snapshot + action log) and must be in sync within 5 seconds.
- Eliminated players drop straight into spectating.
- Every match is saved as its action log (Ludo: seed + acts; arena: seed + all inputs per tick), so it replays exactly on the core and can be shared in chat as a file.

## Done when (from the plan)

- A full 5-station match of each game finishes without a desync while at least one spectator watches.
- A spectator who joins mid-match is in sync within 5 seconds.
- The arena battle feels responsive at the latency measured in step 1 (game messages: 41 ms median on strong links, 69 ms on weak).

## Test plan

1. C++ unit tests for each core (rules, AI legality, physics invariants, snapshot round trips, determinism across two runs).
2. Python protocol tests on loopnet with loss and delay: lobby, AI seats, 5-player matches, mid-match spectator, host leaving, replays.
3. 5-station matches over Fake Air with the real MAC (needs GNU Radio, on the Mac).
4. Game Hub smoke test offscreen with `--script`.

## As built, 13 Dec

**Files**
- Cores: `games/core/` (`ludo`, `arena`, `snap`, `capi`, `fixed.h`, `sin_table.h` from `tools/gen_sin_table.py`), unit tests in `games/core/tests/`, `build.sh` (CMake, any `BUILD_DIR`).
- Python: `ofdma_chat/games/cores.py` (ctypes; library from `$OFDMA_GAMES_LIB`, `cores.available()` says whether it loaded), `ofdma_chat/games/protocol.py` (GameManager, Host, Client, Replay).
- App: `ofdma_chat/app/games_ui.py` (`Games` object for QML, LudoBoard and ArenaView painted items, replay player), `GameHub.qml` sheet, `GameRoom.qml` overlay, a game card in `MessageDelegate.qml`, "Play Ludo" and "Arena battle" in the composer's attach menu, a Game Hub button in the chat list and Ctrl+G.
- Chat engine: port 5 records go to the GameManager; a new chat message kind `game` carries the invite card (`send_game_invite`).

**Where it differs from the design**
- Ludo dice: the host rolls with the system random source, not a seeded generator. Every roll is in the numbered `act` log, so replays are still exact.
- Ludo house rules built: enter on a one, safe stars, team play, move timer, capture bonus, three sixes forfeit, exact finish, blockades, bonus six, home bonus.
- Every record carries the sender's chat id `i`. A host may not yet know a new station's id from its presence beacon, and a join must not wait for it.
- The host numbers its seat tables and option sets (`sv`). Reliable records can arrive out of order, so receivers drop an older table.
- `ann` goes out reliably when a match is made, starts and ends, and unreliably every 2 s in between and for a minute after the end. Ended matches leave the list after 10 minutes, unless their room is open.
- Arena snapshots are addressed to the stations of the seated people and of the watchers heard from lately, not to everyone. Sent to everyone, they went at the speed of the weakest station in range: one weak bystander took the match from 30 pictures a second to between 0 and 4 (measured over Fake Air), and it now stays at 20.
- Arena snapshots: a full snapshot every 30 ticks (1 s), deltas against the oldest baseline any viewer acknowledged in the last second. The codec moves the baseline forward by straight-line flight before diffing, then codes changed 32-bit words as zig-zag varints with a word mask. No zlib.
- Lag compensation: each input carries how many ticks the player is behind the host (0 to 9, so up to 300 ms), and new shots catch up that far.
- The `end` record carries a last full arena snapshot, so a station that lost the final deltas still ends on the host's state.
- If a player leaves mid-match the computer takes the seat. If the host leaves, everyone ends the match after 10 s (`host left`).
- Replays: `OFR1` + MessagePack (game, options, seats, seed, result, Ludo acts or zlib-packed arena inputs). They play back in the room at 1x or 4x and can be shared into a chat as a file, which plays from its message (a click) at any station. A file that is no replay, or is damaged, is refused, or stops at its last good board.

**Measured (cloud, simulated mesh with 30 ms latency and jitter)**
- C++ tests 3/3. The careful Ludo AI beats random play in 527 of 600 games. 20 of 20 AI arena matches replay bit for bit.
- Snapshots: about 919 bytes full, 68 bytes per one-tick delta on average. The host sends about 91 bytes per tick with records and headers, about 22 kbit/s.
- Protocol tests (5 stations, a spectator joining mid-match, spectator chat and reactions, a player leaving, the host leaving): pass on seeds 1 to 6 with no loss and seeds 1 to 3 with 10% and 20% loss. No desyncs and no wrongly decoded snapshots. The late spectator is in step within 0.1 to 0.2 s.
- App smoke test with the games (Ludo lobby and moves, arena with keys, sharing and playing a replay, the Game Hub sheet) passes offscreen.
- Knockout replays (protocol tests 6/6): in the 5-station arena match the host cut 4 clips and the late spectator 4, and every frame of every clip has the same state hash as the saved replay at that tick. At 20% loss the clips have gaps (32 to 75 frames instead of 96) but every frame still matches. A new test has the host let the computer play every seat and watch; its clips match the ones cut from the saved replay.
- Spectator screens in the app smoke test: watching a demo station's all-computer match, follow, next vehicle, zoom, free camera with pan and a minimap press, whole arena, following a seat, the kill list and knockout list filling, a hand-played knockout replay and back to live. Passes offscreen (94 s) four runs in a row. Screenshots `docs/screens/7-watch-follow.png` and `8-knockout-replay.png`.

**Arena spectator views (built 13 Dec, evening)**
- Camera with three modes: follow a vehicle, free (pan and zoom 1x to 4x), or the whole arena. Watchers and knocked-out players start in follow mode on the leader (most knockouts, then most health). When the followed vehicle is knocked out the camera stays 1.6 s, then moves to whoever did it, or the leader. Players who are still in the match see the whole arena unless they pick another mode.
- Controls: a camera bar on the stage (Whole arena, Follow, Free, previous and next vehicle, zoom). Keys while watching: Tab or ] and [ for the next and previous vehicle, 1 to 5 for a seat, 0 or Home for the whole arena, F to follow, + and - to zoom, arrows or WASD to pan, Esc to leave a replay. Mouse: drag to pan, wheel to zoom, a press on a vehicle follows it.
- Minimap at the bottom right whenever the camera shows part of the arena: walls, crates, zone, every vehicle (a cross for knocked out), and the visible area. A press moves the camera there.
- Kill list at the top right: the last few knockouts for 10 s, fading out. A self-knockout reads "X knocked out themselves". Name labels over vehicles when zoomed in or watching, a dashed ring on the followed vehicle and a burst where a vehicle goes out.
- Scoreboard in the side panel: health bar or final place, knockouts, a press follows that vehicle.
- Knockout replays: every station cuts a clip from the snapshots it already has, 2.5 s before the knockout and 0.7 s after (`KnockoutRecorder` in `protocol.py`, on every `Client`), keeping the last 12. Nothing extra goes over the air. While watching, new knockouts replay by themselves at half speed with an amber frame and a "Back to live" button; two that come close together queue. A switch in the side panel turns that off, and any knockout in the list can be replayed by hand. Saved match replays get the same knockout list.
- A host can let the computer play its own seat and only watch (`set_ai` now allows seat 0). The demo mode uses this: a demo station can host an all-computer arena match (`Demo.bot_game`).

**Not built yet**
- Interpolating other vehicles 100 ms behind is in the client (`interpolated()`) but the arena screen draws the newest snapshot.
- Not yet run on radios. Over Fake Air with the real MAC see PROGRESS.md, "Fixes from the December review".

### Look, 13 Dec late evening

The Game Hub and lobby were redrawn in the modern UI refresh: Ludo and Arena battle tiles with a New match button, an "On the air" list with Join and Watch, replay tiles, a 2 by 2 seat grid in the lobby and house rules as switches and steppers. Nothing in the protocol changed. See PROGRESS.md, "Modern UI refresh", and `screens/10-modern-gamehub.png`, `11-modern-lobby.png`.

### 3D look, 14 Dec

Ludo board drawn once into an image, then mapped onto a perspective quad (`LudoCamera` in `app/render3d.py`); pawns are drawn upright on top, sorted back to front, and animated per square (0.15 s a step). The die is `Dice3D`, a lit cube. The arena tiles image gives walls and crates height (11 and 8 px) with lit tops, dark fronts and shadows; vehicles, shots, pickups and knockout blasts are drawn with gradients in `ArenaView.paint`. See PROGRESS.md "3D look".
