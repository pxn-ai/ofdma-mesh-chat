# Voice calls and voice notes design

Code: `ofdma-chat/ofdma_chat/calls.py`, `voice.py`, `opus.py`, app/audio.py.

## Calls (one to one)

- **Signalling** on the chat port (reliable): `{"k":"call","op":"inv",...}` with call id, caller, callee and codecs; then `ring` (callee's app is ringing), `acc` (answered, picks codec), `rej` (declined or busy), `end` (hangup, cancel, lost, noanswer).
- **Audio** on the voice port: one 20 ms frame per packet, unreliable with a 150 ms lifetime, since a late frame is worth nothing.
- Codec: Opus 10 to 24 kbit/s with in-band FEC when frames get lost; G.711 mu-law when libopus is missing.
- Every 25th packet carries a receiver report: loss, jitter, and an echo for the round trip time.
- 16 kHz mono int16 both ways: `feed_mic()` in, `pull()` out, 20 ms at a time.
- The caller adds the call (answered, missed, declined, length) to the direct chat when it ends.

## Jitter buffer

- Waits until about 2.5 times the measured jitter is buffered, between 40 and 300 ms.
- Conceals a lost frame with Opus PLC or the next packet's FEC copy.
- Stretches with concealment when it runs dry; drops a frame when it has more than it needs for a while. After a stall it sheds the extra delay in about 3 s (was 10 s).

## MAC side

- Voice and game traffic use `rt_mcs_backoff = 2` (two MCS steps safer than the link's normal pick). Voice loss on a weak link went from 7.6% to 0.6%.

## Measured (Fake Air, 12 Dec)

- 5 stations, strong links: call rang in 0.1 s, quality 0.95/0.97, mouth-to-ear 86 ms, nothing lost.
- Weak link (28 dB): quality 0.93/0.96, about 200 ms mouth-to-ear.
- Quality is measured by correlating sent and received test audio (narrow correlation peak fix on 12 Dec).

## Voice notes

- Recorded as Ogg Opus at 16 kbit/s (about 13 kbit/s measured), sent as a file blob, auto-downloaded up to 2 MB. Checked with FFmpeg.

## Testing without hardware

- `OFDMA_FAKE_MIC` feeds a test signal as the microphone; `OFDMA_FAKE_SPEAKER` captures what would play.

## Not built yet

Group calls (needed for the Step 2 "5-way call" check), push-to-talk, video.
