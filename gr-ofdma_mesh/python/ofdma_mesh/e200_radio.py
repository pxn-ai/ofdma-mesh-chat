#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""ANTSDR E200 front end for one OFDMA mesh station, real or fake.

The station flowgraph is the same in both modes:

    e200_radio (RX out) --> mesh_phy --> e200_radio (TX in)

mode "real": the AD9361 through gr-iio (the same calls as GRC's PlutoSDR
blocks), TX and RX on one radio at uri.
mode "fake": a fake E200 that sends its TX samples to the Fake Air hub and
receives its RX samples from it over ZeroMQ (gr-zeromq PUSH/PULL, sample exact).
"""

from gnuradio import gr


def hub_addresses(hub_host, base_port, station_id):
    """(tx_address, rx_address) a fake station uses to reach the Fake Air hub."""
    return (
        "tcp://%s:%d" % (hub_host, base_port + 2 * station_id),
        "tcp://%s:%d" % (hub_host, base_port + 2 * station_id + 1),
    )


def loop_delay_range(tx_buffer_size, buffer_size):
    """How many samples the PHY must search for its own echo with these IIO buffers
    (mesh_phy's max_echo_delay). The loop delay is up to about 4 TX buffers plus an RX
    buffer; one more of each is the margin."""
    tx = int(tx_buffer_size) if int(tx_buffer_size) > 0 else int(buffer_size)
    return 5 * tx + 2 * int(buffer_size)


class e200_radio(gr.hier_block2):
    """ANTSDR E200 (AD9361) front end: input = samples to transmit, output = received samples.

    Args:
        mode: "real" (AD9361 over IIO) or "fake" (Fake Air hub over ZeroMQ)
        station_id: 0..4, picks the hub ports in fake mode
        uri: IIO context of the radio, e.g. "ip:192.168.1.10" (real mode; "" = first Pluto found)
        fc: carrier frequency in Hz
        fs: sample rate in Hz (1.92e6 for the OFDMA mesh)
        rf_bandwidth: TX analog bandwidth in Hz
        tx_attenuation_db: AD9361 TX attenuation (0 = full power, up to 89.75)
        rx_gain_mode: "manual", "slow_attack", "fast_attack" or "hybrid"
        rx_gain_db: RX gain in manual mode
        buffer_size: RX IIO buffer size in samples. Smaller means less loop delay, but
            received samples are lost whenever the host is late: on a MacBook 16384 (9 ms)
            lost 1.2 s of signal per minute, 32768 (17 ms) 0.08 s and 65536 nothing.
        tx_buffer_size: TX IIO buffer size in samples (0 = same as buffer_size). The TX
            side runs dry when the host is late, so it gets the bigger buffer: 32768
            (17 ms) is what WaveLink found free of underflows on the same radios
            (65536 at 4 MS/s), while 8192 (4 ms) underflowed on a busy computer.
        hub_host: Fake Air hub address (fake mode)
        hub_base_port: Fake Air base port (fake mode)
    """

    def __init__(
        self,
        mode="fake",
        station_id=0,
        uri="ip:192.168.1.10",
        fc=2.45e9,
        fs=1.92e6,
        rf_bandwidth=2.0e6,
        tx_attenuation_db=10.0,
        rx_gain_mode="manual",
        rx_gain_db=40.0,
        buffer_size=32768,
        tx_buffer_size=32768,
        hub_host="127.0.0.1",
        hub_base_port=55500,
    ):
        gr.hier_block2.__init__(
            self,
            "e200_radio",
            gr.io_signature(1, 1, gr.sizeof_gr_complex),
            gr.io_signature(1, 1, gr.sizeof_gr_complex),
        )
        self.mode = mode
        self.station_id = int(station_id)
        self.uri = uri
        if mode == "real":
            from gnuradio import iio

            ctx = uri if uri else iio.get_pluto_uri()
            self.source = iio.fmcomms2_source_fc32(ctx, [True, True], int(buffer_size))
            self.source.set_len_tag_key("")
            self.source.set_frequency(int(fc))
            self.source.set_samplerate(int(fs))
            self.source.set_gain_mode(0, rx_gain_mode)
            self.source.set_gain(0, float(rx_gain_db))
            self.source.set_quadrature(True)
            self.source.set_rfdc(True)
            self.source.set_bbdc(True)
            self.source.set_filter_params("Auto", "", 0, 0)

            tx_buf = int(tx_buffer_size) if int(tx_buffer_size) > 0 else int(buffer_size)
            self.sink = iio.fmcomms2_sink_fc32(ctx, [True, True], tx_buf, False)
            self.sink.set_len_tag_key("")
            self.sink.set_bandwidth(int(rf_bandwidth))
            self.sink.set_frequency(int(fc))
            self.sink.set_samplerate(int(fs))
            self.sink.set_attenuation(0, float(tx_attenuation_db))
            self.sink.set_filter_params("Auto", "", 0, 0)
        elif mode == "fake":
            from gnuradio import zeromq

            tx_addr, rx_addr = hub_addresses(hub_host, int(hub_base_port), self.station_id)
            # PULL our receive samples, PUSH our transmit samples; both connect to the hub
            self.source = zeromq.pull_source(gr.sizeof_gr_complex, 1, rx_addr, 100, False, -1, False)
            self.sink = zeromq.push_sink(gr.sizeof_gr_complex, 1, tx_addr, 100, False, -1, False)
        else:
            raise ValueError("e200_radio: mode must be 'real' or 'fake', not %r" % (mode,))
        self.connect(self.source, self)
        self.connect(self, self.sink)

    # runtime controls, mirrored from GRC callbacks (real mode only)
    def set_tx_attenuation_db(self, db):
        if self.mode == "real":
            self.sink.set_attenuation(0, float(db))

    def set_rx_gain_db(self, db):
        if self.mode == "real":
            self.source.set_gain(0, float(db))

    def set_fc(self, fc):
        if self.mode == "real":
            self.source.set_frequency(int(fc))
            self.sink.set_frequency(int(fc))
