# Chat engine design

Code: `ofdma-chat/ofdma_chat/` (engine.py, wire.py, store.py, mac_client.py, loopnet.py). No Qt in here: the app and the tests drive the same engine.

## Model

- Every user action (message, edit, delete, reaction, pin, poll vote, group change) is an **event** in a replicated log.
- Events are keyed `(chat, origin, n)`: `origin` is the install id of the app that made it, `n` counts 1, 2, 3... per origin within each chat. A station knows exactly what it misses from its high-water marks (`hwm` table).
- Events go straight to the chat's members over the MAC, reliable, on **port 1**.
- Order-independent apply: edits, reactions, pins and settings are last-writer-wins by timestamp, so every station ends with the same history whatever order events arrive in.
- Hybrid clock: our stamps are always after everything we've seen (`hlc`), but a stamp more than 300 s ahead of our clock (`CLOCK_SKEW_MAX`) doesn't move it.

## Catch-up

- A station that was away **pulls**: it sends a peer its high-water marks and gets back what it misses.
- Pulls start when a peer appears or reappears; a **digest** exchanged every 30 s catches anything else; after catching up from one peer it hints others at most once a second.
- Live chat SDUs are short (1500 bytes) so they go first in the MAC; catch-up SDUs are long (6000 bytes) and go after.

## Ports and traffic

| Port | Use | Delivery |
|---|---|---|
| 1 chat | events, receipts, read marks, pulls, digests, call signalling | reliable |
| 2 live | presence every 3 s (gone after 10 s), typing every 2 s (shown 5 s) | unreliable |
| 3 file | blobs in 16 kB chunks, 8 asked at once, resumable, from the sender or any member that has them | reliable |
| 4 voice | call audio (see voice-calls.md) | unreliable, 150 ms lifetime |
| 5 game | matches of the Game Hub (see game-hub.md) | both |

- Attachments up to 64 kB are pushed with the message, and receivers keep them, also when a chunk comes before its message; they ask only for chunks that have not come after 5 s. Images and voice notes up to 2 MB download by themselves; bigger files on request.
- Files are content addressed (`fid` = hash), so any member that has one can serve it.

## Wire format

MessagePack + zlib (not zstd, which wasn't available everywhere). Record kinds: `call`, `dig` (digest), `dlv` (delivered), `ev` (event), `fch` (file chunk), `fget` (file request), `pres` (presence), `rd` (read), `sev` (events sent for a pull), `sreq` (pull request), `typ` (typing).

## Chats and groups

- Direct chat ids come from the two install ids (`direct_id(a, b)`), so both sides agree without asking.
- Groups: the creator's first event makes the group and the creator is admin for good. Any member changes name, picture and description; admins add and remove members and name admins; anyone leaves. A group left with no admins gets its lowest member as admin. Each change shows as a system line. Group text up to 512 characters in names/descriptions.
- Message features: replies, mentions, forwards, stickers, polls (single/multi), edit, delete, reactions, pins, scheduled messages, drafts, per-chat settings (mute, pin, archive, wallpaper).
- Ticks: delivered and read marks per member; `receipt_detail()` shows who has what.

## Store (SQLite, one per station)

Tables: `meta`, `contacts`, `chats`, `events` (the log), `hwm`, `messages` (what the UI shows, kept from the log), `marks`, `delivered`, `blobs`, `scheduled`.

## Running model

Single-threaded: call `tick()` every 20 to 50 ms. Listeners get `(kind, *args)` notifications: chat, message, typing, contact, receipts, file, incoming, link.

## Transports

- `mac_client.py`: talks to the MAC's ZeroMQ app bridge (port 56100 + station), see mac.md.
- `loopnet.py`: an in-process network for tests and demo mode, with loss and delay knobs. Protocol work (including the Step 3 game protocol) can be tested on loopnet with no GNU Radio.

## Tests

`ofdma-chat/tests`: wire 3/3, engine 12/12 (offline catch-up, edits in any order, groups, files from any member...), calls 8/8, app smoke test, `e2e_fake_air.py` (real MAC + Fake Air, 3 or 5 stations).
