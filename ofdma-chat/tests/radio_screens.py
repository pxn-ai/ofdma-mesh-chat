#!/usr/bin/env python3
"""The Radio stats page over the real radio stack, in simulation, with pictures.

Starts the Fake Air hub and five fake E200 stations (PHY + MAC, each in its own
process), chat engines for stations 1..4 (Nova, Kai, Mira, Orion) that keep
chatting, and the chat app itself, off screen, on station 0. After the network
settles, the link between station 0 and station 3 (Mira) gets extra path loss,
so one constellation is noisy. The app's script opens Network and the Radio
stats page and saves pictures; this program checks that the stats reached the
app and look right (EVM tracks SINR, the weak link is weak).

Needs gr-ofdma_mesh installed (run it with the Python that has GNU Radio) and
PySide6 for the app (APP_PYTHON, default python3).

    python3 tests/radio_screens.py --out docs/screens
"""

import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import e2e_fake_air as e2e  # noqa: E402
from ofdma_chat.engine import ALL  # noqa: E402
from ofdma_chat.mac_client import MacClient  # noqa: E402

LINES = ["Loud and clear on my side", "Anyone near the window?", "Testing the new antenna",
         "Who is coordinator now?", "Moving to the lab", "Signal looks clean here",
         "Did the file come through?", "Lunch after the test?", "Half duplex never kicked in"]


class Run(e2e.Run):
    """The e2e run with station 0's chat engine left to the app."""

    def start(self):
        hub_cmd = [sys.executable, self.hub_py, "--stations", str(self.n), "--base-port", str(self.air_port),
                   "--bind", "127.0.0.1", "--seed", str(self.args.seed), "--stdin-commands", "--verbose",
                   "--status-interval", "1"]
        self.hub = e2e.Proc("hub", hub_cmd, os.path.join(self.dir, "hub.log"), stdin=True, on_line=self._hub_line)
        end = time.time() + 30
        while not any("Fake Air running" in ln for ln in self.hub.lines):
            if not self.hub.alive() or time.time() > end:
                raise SystemExit("the Fake Air hub did not start; see %s" % self.hub.logpath)
            time.sleep(0.05)
        for s in self.st:
            s.start_radio()
            time.sleep(0.3)
        for s in self.st[1:]:
            s.start_app()
        self.t0 = time.time()
        self.say("logs in %s" % self.dir)
        ok = self.pump_until(self.bots_see_each_other, 90)
        if not ok:
            raise SystemExit("the stations did not find each other within 90 s; see %s" % self.dir)
        self.say("stations 1..%d connected and see each other" % (self.n - 1))

    def bots_see_each_other(self):
        bots = self.st[1:]
        for s in bots:
            e = s.engine
            if e is None or not e.connected or e.station is None:
                return False
            for o in bots:
                if o is not s and not e.is_present(o.engine.iid):
                    return False
        return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=os.path.join(ROOT, "..", "docs", "screens"))
    ap.add_argument("--weak", type=int, default=3, help="station whose link to station 0 is weak")
    ap.add_argument("--weak-loss", type=float, default=66.0,
                    help="path loss on that link (dB). The hub's loss command sets the whole path loss, "
                         "not an extra; the default room puts neighbours at about 45 to 50 dB")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--air-port", type=int, default=55700)
    ap.add_argument("--app-port", type=int, default=56300)
    ap.add_argument("--logdir", default=None)
    args = ap.parse_args(argv)
    args.stations = 5
    args.loss = 0.0
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    app_python = os.environ.get("APP_PYTHON", "python3")

    run = Run(args)
    problems = []
    app = None
    probe = None
    try:
        run.start()
        # a probe like the app, to check the stats themselves
        probe = MacClient(port=args.app_port, ports=[], name="probe", radio=True)
        # the app on station 0
        data = os.path.join(run.dir, "app")
        steps = [
            [14, "sheet", "Network"],
            [15.5, "shot", os.path.join(out, "21-radio-network.png")],
            [16, "push", "RadioStats"],
            [27, "shot", os.path.join(out, "22-radio-stats.png")],
            [27.5, "scroll", "660"],
            [29, "shot", os.path.join(out, "23-radio-stations.png")],
            [29.5, "closeSheet", ""],
            [30.5, "sheet", "Network"],
            [31, "pushSet", "RadioStats|{\"focusStation\": %d}" % args.weak],
            [39, "scroll", "660"],
            [41, "shot", os.path.join(out, "24-radio-weak-link.png")],
            [42, "quit", ""],
        ]
        script = os.path.join(run.dir, "script.json")
        with open(script, "w") as f:
            json.dump(steps, f)
        saved = dict(os.environ)
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.pop("PYTHONPATH", None)  # the app may run on another Python than GNU Radio
        try:
            app = e2e.Proc("app", [app_python, "-m", "ofdma_chat.app.main", "--station", "0",
                                    "--port", str(args.app_port), "--name", "Pasan", "--data", data,
                                    "--theme", "Midnight", "--size", "1280x860", "--script", script],
                           os.path.join(run.dir, "app.log"))
        finally:
            os.environ.clear()
            os.environ.update(saved)
        # keep the bots chatting while the app runs; the weak link after the app said hello
        weak_set = False
        radio = []
        t_app = time.time()
        k = 0
        while app.alive() and time.time() - t_app < 90:
            if not weak_set and time.time() - t_app > 4:
                run.hub.send("loss 0 %d %.1f" % (args.weak, args.weak_loss))
                run.hub.send("loss %d 0 %.1f" % (args.weak, args.weak_loss))
                run.say("path loss between station 0 and station %d set to %.0f dB" % (args.weak, args.weak_loss))
                weak_set = True
            # bots write to each other (1 <-> 2, 3 <-> 4): station 0 hears those frames at the
            # link's own MCS without a banner over every picture. A few lines go to everyone
            # before the stats page opens, so the chat list is not empty.
            i = 1 + k % (run.n - 1)
            if time.time() - t_app < 8:
                run.e(i).send_text(ALL, LINES[k % len(LINES)])
            else:
                j = i + 1 if i % 2 == 1 else i - 1
                if j >= run.n:
                    j = 1
                cid = run.e(i).open_direct(run.iid(j))
                run.e(i).send_text(cid, LINES[k % len(LINES)])
                # and a photo now and then: the MAC sends short texts at the lowest MCS that
                # fits, so only bulk data shows the link's own 64- or 256-QAM
                if (k // 4) % 2 == 0:
                    blob = bytes((n * 37 + k) & 0xFF for n in range(96000))
                    run.e(i).send_file(cid, blob, kind="file", name="scan%d.bin" % k)
            k += 1
            run.pump(0.6)
            for ev in probe.events():
                if ev.get("op") == "radio":
                    radio.append((time.time() - t_app, ev))
        if os.environ.get("RADIO_DEBUG"):
            seen = {}
            for _, ev in radio:
                for lk in ev.get("links", []):
                    key = (lk["src"], lk.get("mcs"), lk.get("qm"))
                    seen[key] = seen.get(key, 0) + 1
                    seen[("df", lk["src"])] = seen.get(("df", lk["src"]), 0) + lk.get("data_frames", 0)
            run.say("debug: %s" % sorted(seen.items(), key=str))
        if app.alive():
            problems.append("the app did not finish its script")
        # checks on what the app was sent
        late = [ev for t, ev in radio if t > 20]
        if not late:
            problems.append("no radio stats reached the apps")
        else:
            last = late[-1]
            if len(last.get("psd_dbfs") or []) != 128:
                problems.append("the spectrum does not have 128 bins")
            heard = {lk["src"]: lk for lk in last["links"]}
            for st in range(1, run.n):
                if st not in heard:
                    problems.append("station %d not in the radio stats" % st)
            for lk in last["links"]:
                if len(lk.get("points") or []) < 32:
                    problems.append("station %d: only %d constellation points" % (lk["src"], len(lk["points"])))
                if lk["sinr_db"] is not None and 8 < lk["sinr_db"] < 22 and abs(-lk["evm_db"] - lk["sinr_db"]) > 6:
                    problems.append("station %d: EVM %.1f dB does not match SINR %.1f dB" % (
                        lk["src"], lk["evm_db"], lk["sinr_db"]))
            if args.weak in heard:
                w = heard[args.weak]["sinr_db"]
                others = [lk["sinr_db"] for lk in last["links"] if lk["src"] != args.weak and lk["sinr_db"] is not None]
                if others and w is not None and w > min(others) - 8:
                    problems.append("the weak link (%.1f dB) is not weaker than the others (%s)" % (w, others))
            for lk in sorted(last["links"], key=lambda x: x["src"]):
                run.say("station 0 hears %d: SINR %s dB, EVM %s%% (%s dB), %s, %d points" % (
                    lk["src"], lk["sinr_db"], lk["evm_pct"], lk["evm_db"],
                    {2: "QPSK", 4: "16-QAM", 6: "64-QAM", 8: "256-QAM"}.get(lk["qm"]), len(lk["points"])))
            run.say("%d radio messages in %.0f s" % (len(radio), radio[-1][0] - radio[0][0]))
        bad = [ln for ln in (app.lines if app else []) if "qml:" in ln or "Traceback" in ln or "Error" in ln]
        problems += ["app: " + ln for ln in bad[:10]]
    finally:
        if probe is not None:
            probe.close()
        if app is not None:
            app.stop()
        run.stop()
    for p in problems:
        print("PROBLEM:", p)
    print("pictures in", out)
    print("logs in", run.dir)
    return 1 if problems else 0


if __name__ == "__main__":
    os.chdir(ROOT)
    sys.exit(main())
