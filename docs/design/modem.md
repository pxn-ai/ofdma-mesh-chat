# Design notes: the modem (PHY and Fake Air)

The modem is a GNU Radio 3.10 module, `gr-ofdma_mesh`. Its signal path is C++ (`lib/`), wrapped in GNU Radio blocks with Python bindings. It gives every station its own slice of one 2 MHz channel at 2.45 GHz, with every station sending and receiving at the same time and no hub.

## Numbers

| Item | Value | Where |
|---|---|---|
| Sample rate | 1.92 MS/s | `frame.h` `FS` |
| FFT, subcarrier spacing | 128 points, 15 kHz | `FFT` |
| Cyclic prefix | 32 samples (16.7 µs) | `CP` |
| Symbol | 160 samples | `SYM_LEN` |
| Frame | 120 symbols = 19,200 samples = 10 ms | `N_SYM`, `FRAME_LEN` |
| Used subcarriers | 72 (k = -36..-1, 1..36) | `N_USED` |
| Sub-bands | 5 × 12 subcarriers, stride 14 (2 guard subcarriers) | `SB_WIDTH`, `SB_STRIDE` |
| Symbol 0 | coordinator sync symbol (Zadoff-Chu on even subcarriers, 36 REs, 5 dB above a sub-band) | `sync_bins()` |
| Pilot symbols | 1, 7, ..., 115 (20 symbols) | `PILOT_FIRST`, `PILOT_STEP` |
| Data symbols | 99 per frame, 1,188 REs per sub-band | `N_DATA_SYM`, `N_RE` |
| Control | first 192 REs of each sub-band: a 32-bit control word, QPSK, rate 1/12 | `N_CTRL_RE`, `CTRL_BITS` |
| Data | 996 REs per sub-band per frame, one transport block (TB) | `N_DATA_RE` |
| Signal level | one sub-band at -12 dBFS RMS | `RE_AMP` |

Station *i* transmits only in sub-band *i* and receives all five. So one frame carries up to five TBs at once, one per station, and every station hears all of them. That is also why spectators cost no radio capacity: everything on air already reaches every station.

## Control word (32 bits, every frame, every station)

`src`, 10-bit frame number, MCS (0..27, 31 = no data), destination mask (one bit per station, 31 = broadcast), duplex mode (set by the coordinator), coordinator id, and the mask of stations the sender currently hears. It is scrambled per station and decoded before the data, so a receiver knows the MCS and destinations of each sub-band's TB before decoding it.

## Coding and modulation

- 5G NR LDPC, base graphs 1 and 2, all lifting sizes, with a structured encoder and a layered normalized min-sum decoder (`ldpc.cc`). Base graph tables come from Sionna (Apache 2.0), turned into `lib/ldpc_tables.cc` by `tools/gen_ldpc_tables.py`.
- Full NR transport-block chain (`tb.cc`, TS 38.212): TB CRC (CRC24A or CRC16), code block segmentation with CRC24B, rate matching (bit selection, interleaving), scrambling with the NR Gold sequence. CRCs match the published check values.
- MCS table: the 28 entries of TS 38.214 table 5.1.3.1-2 (QPSK, 16-, 64- and 256-QAM, code rate 0.12 to 0.93). TB sizes follow TS 38.214 5.1.3.2 for 996 REs: 30 to 912 bytes per frame (24 to 730 kb/s per station).
- The SINR at which each MCS reaches 10% block errors was measured on the final frame layout (AWGN) and is in `mac_core.py` as `MCS_THRESH_DB` (-5.0 dB for MCS 0 to 24.75 dB for MCS 27).
- Decoding runs in its own block (`tb_decoder`) and thread, about 0.1 to 0.6 ms per TB.

## Sync, coordinator and alignment (`phy_core.cc`)

1. **Listen.** A new station listens for a sync symbol for 1.0 s plus 0.5 s per station id. Hearing none, it becomes the coordinator. The stagger makes the lowest id on air win.
2. **Lock.** Others lock their timing and frequency to the coordinator's sync symbol. The frequency offset is turned into a clock offset (one oscillator drives LO and sample clock on the AD9361), and the transmitter is pre-corrected.
3. **Own-echo alignment.** Each station measures its loop delay D, the distance from a transmitted sample to its own echo in its receive stream, by correlating TX and RX history. While D is unknown it sends at -30 dB. It then transmits D samples ahead of the coordinator's frame boundary, so all five sub-bands arrive inside the cyclic prefix at every receiver. The FFT window starts 4 samples into the CP.
4. **Tracking.** Timing and frequency are tracked every frame; sample slips follow the ±2 ppm drift. After 30 missed sync symbols a station re-acquires.
   - **Loop delay jumps.** Samples lost or added between the host and the radio (an IIO buffer overflow or underflow) change D at once. A station that transmitted for 30 of its frames without finding its own echo (pilot SINR above 10 dB; an estimate just above the -8 dB presence threshold is noise), or whose echo sits more than CP/2 from the coordinator's timing for 8 frames, measures D again. A follower compares its echo with the coordinator's timing in the same frame when the coordinator is readable there, and otherwise with its last good timing: in half duplex the coordinator only sends its sync symbol in the follower's own frames, and a misaligned echo can hide the coordinator completely. (Before Dec 17 both checks could stall, leaving a follower sending at the wrong time for good: the coordinator saw its sub-band's energy but never decoded it, while the follower still heard the coordinator.)
   - **Radio slip reports.** On a real E200 the `slip_watch` block reads the radio's own underflow and overflow flags (the DMA status register gr-iio also uses) ten times a second and posts `{"slip": "tx"}` or `{"slip": "rx"}` to the PHY's control port. A synced station that hears of a TX underflow (or any slip while D is known) keeps transmitting at full power for one more measurement segment (16384 samples), then measures D again from that segment, without waiting for the echo checks; the coordinator's loop delay is back about 120 ms sooner than through the echo-lost path. A follower that hears of an RX overflow has also lost its frame timing, so it acquires the coordinator again and measures D afresh. gr-iio clears the same flags once a second, so some events are missed; the echo checks stay as the backstop, and D can also jump with no flag at all (seen in WaveLink).
   - **Buffers.** TX and RX IIO buffers are set apart: TX 32768 samples (17 ms at 1.92 MS/s, about the 65536 at 4 MS/s that gave WaveLink zero underruns on the same E200s), RX the same: on a MacBook, 16384 (9 ms) lost 1.2 s of signal a minute, 32768 lost 0.08 s and 65536 nothing. The loop delay is then up to about 4 TX buffers plus one RX buffer, 85 ms, inside the 119 ms search range (5 TX buffers plus 2 RX buffers, `loop_delay_range()`); a bigger setting raises the range to fit. The PHY keeps enough history for one measurement over the whole range (16384 samples plus the range). Before Dec 24 it always kept 136 ms, so with 65536-sample buffers a station could not find its echo once the loop delay passed about 100 ms.
5. **Failover and merge.** If the coordinator goes quiet, the next station takes over within a few seconds. A coordinator leaves short silent gaps to listen for other coordinators, so two separate networks merge into one (this also cut sync-search CPU by about 98%).

The transmit stream is clocked by the receive stream one sample for one, exactly like the AD9361, whose RX and TX share one clock. The core is independent of the GNU Radio scheduler, so the C++ tests run it directly.

## Self-interference

- Each station hears its own signal far louder than its peers. Guard subcarriers, exact alignment and per-link MCS handle most of it.
- **IQ image canceller:** the radio's IQ imbalance mirrors a station's own strong echo onto the opposite sub-band (pairs 0/4 and 1/3). The canceller removes that image using the station's known transmit signal. In the worst layout it lifted those links from 4 dB to 14 dB SINR.
- **Network half duplex:** when any station asks for it, the coordinator switches the whole network to half duplex, where stations take turns frame by frame. The MAC decides when to ask (see `mac.md`). The PHY tells the MAC when its next turn is, so TBs are not built stale.
  - Turns go round the stations in the coordinator's active mask (heard in the last 50 frames). Every 8th frame (`(f & 1023) % 8 == 7`) is a **join frame**: the coordinator and its members only send the sync symbol, and a station the coordinator does not list yet sends there and only there. Without it, a coordinator that had lost everyone (a fade, a follower's sample slip) took every frame for itself and could only hear a returning station under its own transmission. Half duplex now carries 7/8 of the frames.

## Receiver

One FFT over the whole band per symbol; per-station channel estimates from that station's pilots; equalization; soft bits (LLRs) per RE; control word first, then the data TB to the decoder thread. Each sub-band's SINR, timing offset and leftover frequency offset are reported to the MAC with the control word.

## Fake Air (`air_core.cc`, `air_hub.cc`, `fake_air_impl.cc`)

A simulated room for up to five fake E200s, sample by sample:

- TX side per station: IQ imbalance, 12-bit DAC, Rapp power amplifier, the station's own sample clock (fractional resampling into air time), its TX LO with frequency error and phase noise, and its transmit power.
- Channel: every receiver gets the sum of all transmitters, its own included through the self-isolation (default 30 dB), with path loss from station positions, Rician multipath (default 2 taps) and thermal noise.
- RX side per station: its own RX LO and sample clock, IQ imbalance, AGC and a 12-bit ADC.
- The hub is sample-conserving and multi-threaded (2.4× real time for 5 stations). Fake E200s connect over ZeroMQ: station *i* pushes TX samples to port `55500 + 2i` and pulls RX samples from `55500 + 2i + 1`.
- Fixed along the way: a stopped station used to freeze the air for everyone; sample-stream jumps are now re-measured.

## One flowgraph, two radios

`e200_radio` is a hierarchical block with a mode switch. Real mode uses gr-iio (the same calls as GRC's PlutoSDR blocks) with TX and RX on one radio at its IIO URI. Fake mode streams to Fake Air. The rest of the station (`mesh_phy`, `tb_decoder`, MAC) is identical.

| Flowgraph / app | Purpose |
|---|---|
| `examples/fake_air_hub.grc`, `apps/ofdma_fake_air.py` | The Fake Air hub |
| `examples/ofdma_mesh_station.grc` | One station with PHY test traffic and a spectrum view |
| `examples/ofdma_mesh_chat_station.grc`, `apps/ofdma_station.py --mac` | One station with the MAC, for the chat app and Game Hub |
| `apps/ofdma_sim.py` | Hub plus N stations as separate processes, scripted events, delivery report |

### Receive stats (`take_rx_stats`, `mesh_phy` port `stats`)

Measured while receiving, local only. Per report (every `stats_interval`, 0.25 s): the frame count, the power of every FFT bin in dBFS averaged over the symbols (one sub-band at -12 dBFS RMS shows about -33 dBFS per bin; before Dec 17 the average divided by frames instead of symbols and read about 21 dB too high), and for each station heard: frames and data frames, mean pilot SINR, decision-directed EVM, last timing and residual frequency offset, SNR after equalization per subcarrier of its sub-band, channel power per subcarrier from the pilots, and up to `stats_points` (256) equalized symbols. The symbol ring outlives a report: data of the highest modulation heard in the last 5 s wins over control REs and robust broadcasts, so the picture shows the link's own QAM, and `mcs`/`qm` name what the points are.

## Code map

| File | What it holds |
|---|---|
| `include/.../frame.h`, `lib/frame.cc` | Air interface constants, sub-band mapping, pilots, sync symbol, control word |
| `lib/ldpc.cc`, `lib/ldpc_tables.cc` | 5G NR LDPC encoder and decoder |
| `lib/tb.cc`, `lib/mcs.cc`, `lib/qam.cc` | TB chain, MCS and TBS, QAM mapping and LLRs |
| `lib/phy_core.cc` | The station PHY (sync, alignment, TX, RX, canceller, half duplex) |
| `lib/mesh_phy_impl.cc`, `lib/tb_decoder_impl.cc` | GNU Radio blocks around the core and the decoder |
| `lib/air_core.cc`, `lib/air_hub.cc`, `lib/fake_air_impl.cc` | Fake Air channel, real-time hub, GNU Radio block |
| `lib/qa_codec.cc`, `lib/qa_phy.cc` | C++ tests (codec; PHY with 3 to 5 stations, half duplex, failover, merge, rejoin, sample slips). `qa_phy` can also delay a station's receive stream (`--rx-delay I:N`, like a big IIO buffer), shift it mid-run (`--rx-jump I:T:N`), switch a station on late (`--late I:T`), cut a link for a while (`--cut A:B:T0:T1`), turn on half duplex later (`--hd-on I:T`), report a jump to the PHY like the radio would (`--slip-report S`) and widen the loop delay search (`--max-echo N`) |
| `python/ofdma_mesh/slip_watch.py` | Reads the E200's underflow/overflow flags through libiio and posts slip reports to the PHY (`qa_slip_watch.py` tests it with a fake register) |
| `python/ofdma_mesh/e200_radio.py` | The E200 block, real or fake, and `loop_delay_range()` (`qa_buffers.py` checks the buffer defaults and the range the station picks) |
