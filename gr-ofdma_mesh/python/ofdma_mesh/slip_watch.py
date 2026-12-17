#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Watches the E200's own sample-loss flags and tells the PHY at once.

When the host is late the AD9361's DMA cores lose samples: the TX core
underflows (it ran out of samples to send) and the RX core overflows (it had
nowhere to put received samples). Either moves the station's loop delay, so its
frames land off the network's timing until the PHY measures the delay again.
The PHY notices this from its own echo too, but only after a few hundred
milliseconds; the radio knows straight away.

This block reads the DMA status register of both cores (0x80000088: bit 0 TX
underflow, bit 2 RX overflow) ten times a second through its own libiio
context, clears what it saw, and sends {"slip": "tx"} or {"slip": "rx"} to the
PHY's control port plus a line for the log. WaveLink, built on the same radios,
does the same and found that a slip moved its loop delay by up to 15 000
samples (a whole buffer).

gr-iio's own blocks read and clear the same bits once a second (they print "U"
and "O"), so now and then one of them sees a flag first and this block misses
it; the PHY's echo checks still catch those. It needs only libiio (installed
with gr-iio); without it, or with a radio that does not answer, the block says
so once and does nothing.
"""

import ctypes
import ctypes.util
import os
import sys
import threading
import time

import pmt
from gnuradio import gr

STATUS_REG = 0x80000088
TX_UNDERFLOW = 0x1
RX_OVERFLOW = 0x4
TX_DEVICE = "cf-ad9361-dds-core-lpc"
RX_DEVICE = "cf-ad9361-lpc"


def _load_libiio():
    names = []
    found = ctypes.util.find_library("iio")
    if found:
        names.append(found)
    for d in (os.path.join(sys.prefix, "lib"), os.path.join(sys.prefix, "Library", "lib")):
        names += [os.path.join(d, n) for n in ("libiio.dylib", "libiio.so.0", "libiio.so.1", "libiio.so", "libiio.dll")]
    names += ["libiio.so.0", "libiio.so.1", "libiio.dylib", "/Library/Frameworks/iio.framework/iio", "libiio.dll"]
    for n in names:
        try:
            return ctypes.CDLL(n)
        except OSError:
            continue
    return None


class iio_status_reader:
    """Reads and clears the DMA status register of the radio's TX and RX cores."""

    def __init__(self, uri):
        self.lib = _load_libiio()
        if self.lib is None:
            raise RuntimeError("libiio not found")
        lib = self.lib
        lib.iio_context_find_device.restype = ctypes.c_void_p
        lib.iio_context_find_device.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.iio_device_reg_read.restype = ctypes.c_int
        lib.iio_device_reg_read.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        lib.iio_device_reg_write.restype = ctypes.c_int
        lib.iio_device_reg_write.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
        lib.iio_context_destroy.restype = None
        lib.iio_context_destroy.argtypes = [ctypes.c_void_p]
        if hasattr(lib, "iio_create_context_from_uri"):  # libiio 0.x
            lib.iio_create_context_from_uri.restype = ctypes.c_void_p
            lib.iio_create_context_from_uri.argtypes = [ctypes.c_char_p]
            ctx = lib.iio_create_context_from_uri(uri.encode())
        else:  # libiio 1.x
            lib.iio_create_context.restype = ctypes.c_void_p
            lib.iio_create_context.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
            ctx = lib.iio_create_context(None, uri.encode())
            if ctx and hasattr(lib, "iio_err"):
                lib.iio_err.restype = ctypes.c_int
                lib.iio_err.argtypes = [ctypes.c_void_p]
                if lib.iio_err(ctx):
                    ctx = None
        if not ctx:
            raise RuntimeError("cannot open the radio at %s" % uri)
        self.ctx = ctx
        self.dev = {}
        for side, name in (("tx", TX_DEVICE), ("rx", RX_DEVICE)):
            d = lib.iio_context_find_device(ctx, name.encode())
            if not d:
                self.close()
                raise RuntimeError("the radio has no %s device" % name)
            self.dev[side] = d

    def read(self, side):
        v = ctypes.c_uint32(0)
        if self.lib.iio_device_reg_read(self.dev[side], STATUS_REG, ctypes.byref(v)) < 0:
            return None
        return v.value

    def clear(self, side, bits):
        self.lib.iio_device_reg_write(self.dev[side], STATUS_REG, bits)

    def close(self):
        if self.ctx:
            self.lib.iio_context_destroy(self.ctx)
            self.ctx = None


class slip_watch(gr.basic_block):
    """Polls the radio's underflow/overflow flags; out: "control" (to mesh_phy) and "log".

    Args:
        uri: IIO context of the radio, e.g. "ip:192.168.1.10"
        interval: seconds between reads (0.1)
        enabled: False = do nothing (a fake radio has no flags to read)
        reader: for tests, an object with read(side) and clear(side, bits)
    """

    def __init__(self, uri="ip:192.168.1.10", interval=0.1, enabled=True, reader=None):
        gr.basic_block.__init__(self, name="slip_watch", in_sig=None, out_sig=None)
        self.uri = uri
        self.interval = float(interval)
        self.enabled = bool(enabled)
        self.reader = reader
        self._own_reader = reader is None
        self.counts = {"tx": 0, "rx": 0}
        self.active = False
        self._stop = threading.Event()
        self._thread = None
        self.message_port_register_out(pmt.intern("control"))
        self.message_port_register_out(pmt.intern("log"))

    def _log(self, line):
        self.message_port_pub(pmt.intern("log"), pmt.intern(line))

    def start(self):
        if not self.enabled:
            return True
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="slip_watch", daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(2.0)
            self._thread = None
        if self._own_reader and self.reader is not None:
            try:
                self.reader.close()
            except Exception:
                pass
            self.reader = None
        return True

    def _run(self):
        if self.reader is None:
            try:
                self.reader = iio_status_reader(self.uri)
            except Exception as e:  # no libiio, wrong radio, ...
                self._log("slip watch off: %s (the PHY's own echo checks still notice slips)" % e)
                return
        # flags from before we started (the radio starting up) are stale
        for side, bit in (("tx", TX_UNDERFLOW), ("rx", RX_OVERFLOW)):
            v = self.reader.read(side)
            if v is not None and v & bit:
                self.reader.clear(side, bit)
        self.active = True
        self._log("slip watch on: reading the radio's underflow/overflow flags every %.0f ms" % (self.interval * 1e3))
        failures = 0
        while not self._stop.wait(self.interval):
            self.poll_once()
            if self._failed_reads >= 50:
                if failures == 0:
                    self._log("slip watch: the radio stopped answering register reads, pausing")
                failures += 1
                self._stop.wait(5.0)
                self._failed_reads = 0

    _failed_reads = 0

    def poll_once(self):
        """Read both flags once; returns the sides that slipped."""
        slipped = []
        for side, bit in (("tx", TX_UNDERFLOW), ("rx", RX_OVERFLOW)):
            v = self.reader.read(side)
            if v is None:
                self._failed_reads += 1
                continue
            self._failed_reads = 0
            if v & bit:
                self.reader.clear(side, bit)
                self.counts[side] += 1
                slipped.append(side)
                self.message_port_pub(
                    pmt.intern("control"),
                    pmt.dict_add(pmt.make_dict(), pmt.intern("slip"), pmt.intern(side)),
                )
                self._log(
                    "radio %s (%d so far)"
                    % ("TX underflow: the host was late with samples to send" if side == "tx"
                       else "RX overflow: received samples were dropped", self.counts[side])
                )
        return slipped
