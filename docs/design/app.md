# Chat app design

Code: `ofdma-chat/ofdma_chat/app/` (PySide6 + QML).

## Structure

- `main.py`: starts Qt, the engine and the backend; command line options for station, demo mode, `--script` automation.
- `backend.py`: the bridge from engine to QML (properties, signals, slots); runs `engine.tick()` on a timer.
- `models.py`: list models for chats, messages, contacts.
- `theme.py`: theme tokens in a `QQmlPropertyMap`, so every QML item reads colours, radii and fonts from one place.
- `sounds.py`: sound packs synthesized in code (no audio files), including message, call, "win" and "dice" sounds ready for games.
- `audio.py`: microphone and speaker with Qt Multimedia, for calls and voice notes.
- `demo.py`: demo mode with bot stations on loopnet, so the app runs with no radio.
- `prefs.py`: saved preferences.
- `../radio.py`: turns the MAC's `radio` events into what the stats page draws (history, rates, block errors); `demo.py` makes up matching stats.

## Pages (qml/pages)

Onboarding, ChatList, ChatView, ChatSettings, ContactInfo, GroupInfo, NewGroup, Profile, Settings, Appearance, ThemeEditor, Sounds, Network (mesh graph and link quality), RadioStats (spectrum, constellations, EVM, per-subcarrier SNR per station; see PROGRESS.md "Radio stats").

## Components (qml/components)

Avatar, Badge, CallScreen, Composer, EmojiPicker, ReactionPicker, PollDialog, ImageViewer, MessageDelegate, MeshGraph, the radio plots (Scope, Constellation, SpectrumPlot, BandSnr, ChannelBars), ColorPicker, Effects, menus, buttons and fields.

## Pictures

- Photos are turned the right way up (their EXIF note), made at most 1600 pixels wide or high and sent as JPEG.
- Pictures with see-through parts are sent as PNG up to 1 MB, else as JPEG on white. The app shows PNGs on a mid grey, so dark and light lines are both visible in every theme.
- The small preview inside the message and people's own pictures are JPEGs on white.

## Themes

8 built in: Daylight, Aurora, Sunset, Ocean, Terminal, Rose, Mono, Midnight, plus the theme editor for custom ones.

## Testing

- `tests/test_app_smoke.py` starts the app offscreen, drives it with a script and checks pages and actions (51 s on the Mac).
- `--script` lets tests click and type through the app (steps run on precise timers).
- `tests/test_app_files.py` checks pictures (turned photos, see-through PNGs), shared replays and group colours through the backend, without a window; `tests/test_requirements.py` checks that `requirements.txt` lists every package the app imports.
- `tests/test_radio.py` checks the stats view; `tests/radio_screens.py` takes the stats screenshots over Fake Air.

## Game Hub (Step 3)

The Game Hub is a page, a full-window room and a chat card type (invite and Watch live), using the same theme tokens and sound packs. See game-hub.md.
