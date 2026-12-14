# OFDMA mesh example flowgraphs

Open these in GNU Radio Companion after installing gr-ofdma_mesh. The blocks are
in the **[OFDMA Mesh]** category.

## fake_air_hub.grc

The simulated air between up to five fake ANTSDR E200s. Start it first when you
test without radios. Station *i* sends its TX samples to port `55500 + 2i` and
receives its RX samples from port `55500 + 2i + 1`. Set **Listen on** to
`127.0.0.1` when every station runs on this computer, or leave it at `*` for
stations on other computers.

## ofdma_mesh_station.grc

One station: the E200 (real or fake), the mesh PHY, the LDPC decoder, test
traffic and a console. The window shows the received band (five sub-bands, one
per station) and a waterfall. The controls change while it runs:

- **Test MCS**: modulation and code rate of the test blocks (0 to 27).
- **Send test blocks**: switch the test traffic on or off.
- **Ask for half duplex**: the whole network switches to half duplex while any
  station asks for it.
- **TX attenuation** and **RX gain**: the E200's gains (real radio only).

Run one copy per station, each with its own **Station ID** (0 to 4). From a
terminal you can start the generated script with options instead:

```
python3 ofdma_mesh_station.py --station-id 2 --radio fake
python3 ofdma_mesh_station.py --station-id 2 --radio real --uri ip:192.168.1.12
```

The console prints one line per second for each station, for example:

```
[st1 t=12.000s] synced to 0 | D=18257 cfo=-3055 Hz | hears 0:27.5dB 2:30.5dB | sent 1102 rx 0:1106 2:1098 fail 0 bad 0 0.77 Mb/s in
```

That reads: station 1 is synchronised to coordinator 0, its loop delay is 18257
samples, its clock is 3055 Hz off the coordinator's, it hears stations 0 and 2
at 27.5 and 30.5 dB SINR, and it has sent 1102 test blocks and received 1106
from station 0 and 1098 from station 2, with no failed or corrupted blocks.

## ofdma_mesh_chat_station.grc

One station with the MAC: the flowgraph the chat app and the Game Hub talk to.
Same radio, PHY and decoder as above, with the **OFDMA Mesh MAC** block in place
of the test traffic. Apps on this computer connect to
`tcp://127.0.0.1:56100 + Station ID` (see `mac_client.py`).

- **Duplex**: *Auto* lets the MAC switch the network to half duplex when that
  gives its weakest link more data; *Half duplex* always asks for it; *Full
  duplex* never does.
- **TX attenuation** and **RX gain**: as above.

From a terminal:

```
python3 ofdma_mesh_chat_station.py --station-id 1 --radio fake
python3 ofdma_mesh_chat_station.py --station-id 1 --radio real --uri ip:192.168.1.11
```

The console prints a MAC line every two seconds, for example:

```
[mac1 t=12.000s] synced to 0, full duplex | links 0:25.1dB mcs 27/25, 2:24.0dB mcs 26/27 | messages in 120, sent 80, failed 0 | TBs in 900, lost 2 | queued 0 B
```

`mcs 27/25` means: this station tells station 0 to send to it with MCS 27, and
station 0 told it to use MCS 25 the other way. *messages sent* counts messages
every receiver confirmed.

For longer automatic tests with several stations, use `ofdma_sim.py` instead
(see the main README).
