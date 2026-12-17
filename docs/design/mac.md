# Design notes: the MAC

The MAC is plain Python (`gr-ofdma_mesh/python/ofdma_mesh/mac_core.py`), so it can be tested without GNU Radio. `mac.py` wraps it as a GNU Radio block and adds the ZeroMQ bridge for apps. Times are seconds of the station's own air clock.

Every station sends one TB per 10 ms frame in its own sub-band. The MAC decides what goes in it.

## TB format (big endian)

```
header     2 bytes: version (4 bits) | epoch (12 bits)
sub-PDUs   until the end, or a PAD (0x00) byte:
  CQI      0x01 n, n x [peer << 5 | mcs, sinr in 0.5 dB (int8)]
  STATUS   0x02 peer, epoch(2), n_nack << 12 | ack_sn (2),
           n_nack x [so_flag << 15 | sn (2), so_start(2) so_end(2) if so_flag]
  DATA     0x03 flags = si << 6 | am << 5 | poll << 4 | port, dests,
           reliable: rx_epoch << 12 | sn (3) per destination, in increasing order
           unreliable: sn(1), so(2) if si is "last" or "middle", length(2), payload
  WINDOW   0x04 peer, rx_epoch(2), low_sn(2): the sender will not send SNs below low_sn
```

The epoch changes when a station restarts, so peers notice a restart from any TB header, and a restarted station ignores reliable data and WINDOWs meant for its old self.

## Reliable traffic (chat, files, signalling)

- Selective-repeat ARQ per sender and receiver: 12-bit SNs per SDU, window 512, up to 15 NACKs per STATUS, poll bit to ask for a STATUS.
- Byte-range re-segmentation: an SDU first sent in big pieces at a high MCS is resent in smaller pieces when the MCS drops.
- Multicast: an SDU for several stations goes over the air once and carries one SN per destination.
- SDUs up to 64 kB (0xFFFE bytes). Delivery is out of order on purpose: a lost piece only delays its own message.
- Failure reasons reported to the app: station down (not heard for 10 s), station does not hear us (no feedback for 10 s), station restarted, too many retransmissions, no destination.

## Unreliable traffic (voice, game state)

Sent once, segmented and reassembled with an 8-bit SN, dropped from the queue when older than its lifetime (voice uses 150 ms). Failure reason "expired".

## Scheduling, most urgent first

1. Overdue control (CQI, STATUS, WINDOW)
2. Unreliable SDUs (voice, game)
3. Resends
4. Short reliable SDUs, up to 2 kB (chat)
5. Long reliable SDUs (files); one still gets a TB if none went out for 1 s
6. The rest of the control

This order fixed the 4 to 5 s chat delays on weak links: 94% of the slow messages had been stuck behind a file transfer from the same station.

## Link adaptation

- Each receiver measures every sender's SINR and tells it which MCS to use (CQI).
- Outer loop (OLLA): +0.05 dB for each good TB sent near the recommended MCS, -0.45 dB for each failed TB, which settles at about 10% block errors. Range -12 to +6 dB.
- Before any CQI arrives, a sender uses its own measurement of the peer minus a 3 dB reciprocity margin.
- A TB uses an MCS that every station it is meant for can decode.
- **Real-time backoff:** a TB led by voice or game data goes 2 MCS steps (about 1.5 dB) below the recommendation (`rt_mcs_backoff`). In the MAC simulation this cut voice loss on a busy link from 7.6% to 0.6%.
- Light traffic uses the most robust MCS that still carries everything queued.

## Half-duplex fallback

The MAC asks for half duplex when that gives its weakest link more bytes per frame than full duplex, and retries full duplex now and then with short trials. The duplex setting in the flowgraph is Auto (this rule), Half duplex (always ask) or Full duplex (never ask).

## App bridge (ZeroMQ)

A ROUTER socket on `tcp://127.0.0.1:56100 + station`. Each message is two frames: a JSON header and a payload.

| From the app | Meaning |
|---|---|
| `{"op":"hello","ports":[1,2],"name":"chat","radio":true}` | Register for MAC ports (repeat every 2 s; apps silent for 10 s are forgotten); `radio` asks for radio stats |
| `{"op":"send","dest":3 or [1,2] or "all","port":1,"reliable":true,"lifetime":0.5,"ref":...}` + payload | Queue an SDU |
| `{"op":"status"}`, `{"op":"half_duplex","mode":"auto"/"on"/"off"}`, `{"op":"bye"}` | Status, duplex mode, leave |

| To the app | Meaning |
|---|---|
| `hello` | Station id, epoch, protocol 1 |
| `queued` / `error` | SDU accepted (id, dests) or refused |
| `rx` + payload | Received SDU (src, port, reliable) |
| `acked`, `failed`, `done`, `sent` | Per-destination and overall outcome of an SDU |
| `peer_up`, `peer_down`, `peer_restart` | Peers come and go |
| `duplex`, `status` | Duplex mode changes, periodic link status (now with rx and tx bytes per peer) |
| `radio` + payload | Receive stats from the PHY's `stats` port, 4 times a second, only to apps that asked: spectrum, per-station SINR, EVM, offsets, per-subcarrier SNR and channel; the payload is every station's constellation as int8 I/Q (1.0 = 64) |

`mac_client.py` is a ready client. App ports in use: 1 chat (reliable), 2 live state such as presence and typing (unreliable), 3 file chunks, 4 voice. Step 3 adds port 5 for games.

## Tests

`qa_mac_radio.py`: packing of the radio event and that only apps that ask receive it.

`qa_mac_core.py`: 26 tests, plus random "storm" runs (outages, restarts, SINR swings) that check nothing is lost, duplicated or corrupted. The last runs were 300 storm seeds on 6 Dec and 100 more on 12 Dec, all clean. Each bug fixed came with a test that fails on the old code.
