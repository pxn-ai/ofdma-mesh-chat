# OFDMA Chat

The chat app for the OFDMA mesh: chats with everyone nearby, direct chats and
groups, replies, reactions, edits, deletes, pins, polls, stickers, pictures,
files and voice notes, read receipts, typing, search, themes, wallpapers and
sounds. It talks to its station's MAC over ZeroMQ, so it runs next to the
GNU Radio flowgraph (or Fake Air) as its own program.

## Needs

- Python 3.10 or newer
- PySide6 6.8 or newer, pyzmq and numpy: `python3 -m pip install -r requirements.txt`
  (RadioConda already has the last two)

## Run it

Demo, no radio: you plus four bot stations on a pretend mesh.

```
python3 -m ofdma_chat.app.main --demo
```

With a station: start the station's flowgraph first (real E200 or Fake Air,
see `../gr-ofdma_mesh/README.md`), then

```
python3 -m ofdma_chat.app.main --station 0
```

Each station keeps its chats in `~/.ofdma-chat/station<N>`; `--data DIR`
picks another folder, so several app copies can run on one computer.

Keys: Ctrl/Cmd+F searches the open chat, Ctrl/Cmd+Shift+F all chats, Ctrl/Cmd+N
new group, Ctrl/Cmd+I chat info, Ctrl/Cmd+, settings, Esc closes the chat.

## Tests

```
python3 tests/test_wire.py        # message encoding
python3 tests/test_engine.py      # sync, groups, files, random storms
python3 tests/test_app_files.py   # pictures, shared replays, group colours (needs PySide6)
python3 tests/test_app_smoke.py   # every screen off screen, fails on any QML warning (needs PySide6)
```
