#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run a whole simulated OFDMA mesh: the Fake Air hub plus N fake stations,
each in its own process, exactly as they would run on separate computers.

    ofdma_sim.py --stations 5 --duration 30
    ofdma_sim.py --stations 3 --duration 40 --event "15 kill 1" --event "25 start 1"
    ofdma_sim.py --stations 4 --duration 30 --event "12 off 0"     # coordinator's antenna off
    ofdma_sim.py --stations 5 --duration 60 --mac                  # MAC with app traffic

Events (seconds after the start):
    T kill I        stop station I's process        T start I   start it again
    T off I         antenna of station I off        T on I      antenna back on
    T loss I J DB   path loss between I and J

At the end it prints, for every pair of stations, the share of test blocks
sent in the measurement window that arrived intact, and exits with status 1
if any pair is below --expect.

With --mac the stations run the MAC instead of the link test, and this
program connects to every station's app port like the chat app would, sends
chat, group, file and game messages (see traffic.py) and checks each one:
intact, at most once, acked only when it arrived, and every reliable message
acked or failed for a reason that matches the events. It exits with status 1
on any problem.
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def script(name):
    return os.path.join(HERE, name)


class proc:
    """A child process whose output goes to a log file (and optionally the console)."""

    def __init__(self, name, cmd, logpath, echo, stdin=False):
        self.name = name
        self.logpath = logpath
        self.log = open(logpath, "a", buffering=1)
        self.p = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.PIPE if stdin else subprocess.DEVNULL,
            text=True,
            bufsize=1,
            env=os.environ.copy(),
        )
        self.lines = []
        self.echo = echo
        self.t = threading.Thread(target=self._pump, daemon=True)
        self.t.start()

    def _pump(self):
        for line in self.p.stdout:
            self.log.write(line)
            self.lines.append(line.rstrip("\n"))
            if self.echo:
                sys.stdout.write(line)
                sys.stdout.flush()

    def send(self, text):
        if self.p.stdin:
            self.p.stdin.write(text + "\n")
            self.p.stdin.flush()

    def alive(self):
        return self.p.poll() is None

    def terminate(self, timeout=10.0, signal_it=True):
        if self.alive() and signal_it:
            self.p.send_signal(signal.SIGTERM)
            try:
                self.p.wait(timeout)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()
        self.t.join(2.0)
        self.log.close()
        return self.p.returncode


def parse_events(evs):
    out = []
    for e in evs:
        w = e.split()
        if len(w) < 3:
            raise SystemExit("bad event %r" % e)
        out.append((float(w[0]), w[1], w[2:]))
    return sorted(out, key=lambda x: x[0])


def blackouts(events, t0, t_end, settle):
    """Times when a pair cannot be expected to work, from the scripted events.

    Any kill or antenna-off disturbs the whole network for `settle` seconds (it may have
    been the coordinator); the station itself counts as down until it is back and has
    had `settle` seconds to find the network again. A station coming back must not
    disturb the others, so that has no blackout.
    """
    glob = []
    per = {}
    down = {}
    for t, what, w in events:
        ta = t0 + t
        if what in ("kill", "off"):
            i = int(w[0])
            glob.append((ta - 0.2, ta + settle))
            down.setdefault(i, ta - 0.2)
        elif what in ("start", "on"):
            i = int(w[0])
            if i in down:
                per.setdefault(i, []).append((down.pop(i), ta + settle))
    for i, ta in down.items():
        per.setdefault(i, []).append((ta, t_end + 1))
    return glob, per


def delivery(reports, n, t_from, t_to, glob=(), per=None, settle=8.0):
    """Share of blocks sent by s in [t_from, t_to] that r received, for every pair.

    A block counts for receiver r only if r's process was running (and had `settle`
    seconds to sync) when it was sent, and neither station was in a blackout.
    """
    per = per or {}
    runs = {r: [] for r in range(n)}
    for rep in reports:
        runs[rep["station"]].append((rep["start_wall"] + settle, rep["end_wall"] - 1.0))

    def quiet(t, i):
        return not any(a <= t <= b for a, b in glob) and not any(a <= t <= b for a, b in per.get(i, ()))

    sent = {s: [] for s in range(n)}
    got = {r: {s: set() for s in range(n)} for r in range(n)}
    for rep in reports:
        s = rep["station"]
        rec = rep["records"]
        for seq, t in rec["sent"]:
            if t_from <= t <= t_to and quiet(t, s):
                sent[s].append(((rec["run"], seq), t))
        for src, lst in rec["received"].items():
            for run, seq, _t in lst:
                got[s][int(src)].add((run, seq))
    m = {}
    for s in range(n):
        for r in range(n):
            if r == s:
                continue
            exp = [k for k, t in sent[s] if quiet(t, r) and any(a <= t <= b for a, b in runs[r])]
            if exp:
                m[(s, r)] = (sum(1 for k in exp if k in got[r][s]), len(exp))
    return m


def outages(reports, n, events, t0, after=15.0):
    """For each event, the longest stretch (seconds) in which some pair of stations that
    were running throughout exchanged no blocks, from 1 s before to `after` s after it."""
    got_t = {r: {s: [] for s in range(n)} for r in range(n)}
    alive = {s: [] for s in range(n)}
    sent_t = {s: {} for s in range(n)}
    for rep in reports:
        s = rep["station"]
        alive[s].append((rep["start_wall"], rep["end_wall"]))
        rec = rep["records"]
        for q, t in rec["sent"]:
            sent_t[s][(rec["run"], q)] = t
    for rep in reports:
        r = rep["station"]
        for src, lst in rep["records"]["received"].items():
            s = int(src)
            for run, q, _t in lst:
                t = sent_t[s].get((run, q))
                if t is not None:
                    got_t[r][s].append(t)
    out = []
    for t, what, w in events:
        a, b = t0 + t - 1.0, t0 + t + after
        worst, pair = 0.0, None
        for s in range(n):
            for r in range(n):
                if r == s:
                    continue
                if not any(x <= a and b <= y for x, y in alive[s]) or not any(
                    x <= a and b <= y for x, y in alive[r]
                ):
                    continue
                ts = sorted(x for x in got_t[r][s] if a <= x <= b)
                edges = [a] + ts + [b]
                gap = max(edges[k + 1] - edges[k] for k in range(len(edges) - 1))
                if gap > worst:
                    worst, pair = gap, (s, r)
        out.append((t, what, w, worst, pair))
    return out


def mac_summary(traffic, reports, hub, died, logdir):
    """Results of a --mac run; returns the exit status."""
    print()
    print("Stations (each run):")
    errors = 0
    for rep in reports:
        st, m = rep["status"], rep.get("mac") or {}
        c = m.get("stats") or {}
        errors += int(m.get("errors", 0))
        links = " ".join(
            "%d:%s/%s" % (l["station"], l["mcs_in"], l["mcs_out"]) for l in m.get("links", []) if l.get("up"))
        print(
            "  %d: %-11s coord %d sync losses %d | TBs sent %d rx %d failed %d | SDUs done %d failed %d rx %d | "
            "resent %d kB | polls %d | half duplex %s | MCS in/out %s | errors %d"
            % (
                rep["station"], st["state"], st["coord_id"], st["sync_losses"],
                c.get("tb_sent", 0), c.get("rx_tb", 0), c.get("rx_tb_fail", 0),
                c.get("sdu_done", 0), c.get("sdu_failed", 0), c.get("rx_sdu", 0),
                c.get("retx_bytes", 0) // 1000, c.get("polls", 0),
                "yes" if m.get("half_duplex") else "no", links or "-", int(m.get("errors", 0)),
            )
        )
    hub_waits = [l for l in hub.lines if "waited" in l]
    print("  hub: %d slow-station waits over 0.25 s" % len(hub_waits))
    traffic.dump(os.path.join(logdir, "traffic.json"))
    lines, problems, summary = traffic.report()
    print()
    print("App traffic through the MAC:")
    for l in lines:
        print(l)
    for i in died:
        problems.append("station %d died" % i)
    if errors:
        problems.append("%d internal MAC errors (see the station logs)" % errors)
    summary["mac_errors"] = errors
    with open(os.path.join(logdir, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1)
    if problems:
        print()
        print("PROBLEMS (%d):" % len(problems))
        for p in problems[:40]:
            print("  " + p)
        return 1
    print("  no problems")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stations", type=int, default=3)
    ap.add_argument("--duration", type=float, default=30.0, help="seconds")
    ap.add_argument("--mcs", type=int, default=9)
    ap.add_argument("--half-duplex", action="store_true")
    ap.add_argument("--loss", type=float, default=0.0, help="extra path loss on every link (dB)")
    ap.add_argument("--taps", type=int, default=2)
    ap.add_argument("--self-isolation", type=float, default=30.0)
    ap.add_argument("--no-impairments", action="store_true")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--fast", action="store_true", help="air not paced to real time")
    ap.add_argument("--base-port", type=int, default=55500)
    ap.add_argument("--start-gap", type=float, default=0.3, help="seconds between station starts")
    ap.add_argument("--event", action="append", default=[], help='e.g. "15 kill 2" (see above)')
    ap.add_argument("--late", action="append", default=[], help='start station I at T seconds: "I@T"')
    ap.add_argument("--settle", type=float, default=8.0, help="seconds before measuring")
    ap.add_argument("--window", help="measure between A:B seconds instead")
    ap.add_argument("--expect", type=float, default=0.0, help="minimum delivery per pair (0..1)")
    ap.add_argument("--logdir", help="keep logs and reports here (default: a temp dir)")
    ap.add_argument("--show", action="store_true", help="show every station's output")
    ap.add_argument("--mac", action="store_true", help="run the MAC with app traffic (see above)")
    ap.add_argument("--load", type=float, default=1.0, help="traffic multiplier (--mac)")
    ap.add_argument("--kinds", default="chat,group,file,game", help="traffic kinds (--mac)")
    ap.add_argument("--drain", type=float, default=40.0,
                    help="seconds to wait for open messages after the traffic stops (--mac)")
    ap.add_argument("--app-base-port", type=int, default=56100)
    ap.add_argument("--traffic-seed", type=int, default=1)
    args = ap.parse_args(argv)
    if args.mac:
        try:
            from gnuradio.ofdma_mesh.traffic import TrafficTest
        except ImportError as e:
            raise SystemExit("gr-ofdma_mesh is not installed or not on PYTHONPATH: %s" % e)

    n = args.stations
    logdir = args.logdir or tempfile.mkdtemp(prefix="ofdma_sim_")
    os.makedirs(logdir, exist_ok=True)
    print("logs and reports in", logdir, flush=True)

    hub_cmd = [
        sys.executable,
        script("ofdma_fake_air.py"),
        "--stations", str(n),
        "--base-port", str(args.base_port),
        "--bind", "127.0.0.1",
        "--taps", str(args.taps),
        "--loss", str(args.loss),
        "--self-isolation", str(args.self_isolation),
        "--seed", str(args.seed),
        "--stdin-commands",
        "--verbose",
        "--status-interval", "5",
    ]
    if args.no_impairments:
        hub_cmd.append("--no-impairments")
    if args.fast:
        hub_cmd.append("--fast")
    hub = proc("hub", hub_cmd, os.path.join(logdir, "hub.log"), echo=True, stdin=True)
    t_wait = time.time()
    while not any("Fake Air running" in l for l in hub.lines):
        if not hub.alive() or time.time() - t_wait > 20:
            print("the Fake Air hub did not start; see", hub.logpath)
            hub.terminate()
            return 2
        time.sleep(0.05)

    runs = {}  # station -> number of runs started
    stations = {}  # station -> proc
    traffic = None
    if args.mac:
        traffic = TrafficTest(n, args.app_base_port, seed=args.traffic_seed, load=args.load,
                              kinds=args.kinds.split(","))

    def start_station(i):
        k = runs.get(i, 0)
        runs[i] = k + 1
        cmd = [
            sys.executable,
            script("ofdma_station.py"),
            "--id", str(i),
            "--radio", "fake",
            "--base-port", str(args.base_port),
            "--print-interval", "5",
            "--report", os.path.join(logdir, "station%d_run%d.json" % (i, k)),
        ]
        if args.mac:
            cmd += ["--mac", "--app-port", str(args.app_base_port + i)]
        else:
            cmd += ["--link-test", "--mcs", str(args.mcs)]
        if args.half_duplex:
            cmd.append("--half-duplex")
        stations[i] = proc("station %d" % i, cmd, os.path.join(logdir, "station%d.log" % i), echo=args.show)
        if traffic is not None:
            traffic.start_station(i)

    def stop_station(i, signal_it=True):
        if traffic is not None:
            traffic.stop_station(i)
        p = stations.pop(i, None)
        if p is not None:
            rc = p.terminate(signal_it=signal_it)
            if rc not in (0, None):
                print("station %d exited with status %s; see %s" % (i, rc, p.logpath))

    late = {}
    for x in args.late:
        i, t = x.split("@")
        late[int(i)] = float(t)
    events = parse_events(args.event + ["%g start %d" % (t, i) for i, t in late.items()])
    all_events = list(events)

    died = []
    t0 = time.time()
    for i in range(n):
        if i not in late:
            start_station(i)
            time.sleep(args.start_gap)

    try:
        while True:
            el = time.time() - t0
            if el >= args.duration:
                break
            while events and events[0][0] <= el:
                _, what, w = events.pop(0)
                print("[sim %6.1fs] event: %s %s" % (el, what, " ".join(w)), flush=True)
                if what == "kill":
                    stop_station(int(w[0]))
                elif what == "start":
                    start_station(int(w[0]))
                elif what in ("off", "on"):
                    hub.send("%s %s" % (what, w[0]))
                    if traffic is not None:
                        traffic.antenna(int(w[0]), what == "on")
                elif what == "loss":
                    hub.send("loss %s %s %s" % (w[0], w[1], w[2]))
                else:
                    print("unknown event", what)
            for i, p in list(stations.items()):
                if not p.alive():
                    print("[sim] station %d died (status %s); last lines:" % (i, p.p.returncode))
                    for l in p.lines[-15:]:
                        print("   ", l)
                    stations.pop(i)
                    died.append(i)
                    if traffic is not None:
                        traffic.stop_station(i)
            if traffic is not None:
                traffic.tick()
                time.sleep(0.02)
            else:
                time.sleep(0.05)
        if traffic is not None:
            # no new messages; wait for the open ones
            traffic.generating = False
            t_drain = time.time()
            left = traffic.unresolved()
            print("[sim %6.1fs] traffic stopped, %d reliable messages still open" % (
                time.time() - t0, len(left)), flush=True)
            while left and time.time() - t_drain < args.drain:
                time.sleep(0.5)
                left = traffic.unresolved()
            print("[sim %6.1fs] %d still open after %.1f s" % (time.time() - t0, len(left), time.time() - t_drain),
                  flush=True)
    except KeyboardInterrupt:
        pass
    t_end = time.time()
    # stop every station at once, so none reports the others' departure
    for p in stations.values():
        if p.alive():
            p.p.send_signal(signal.SIGTERM)
    for i in list(stations):
        stop_station(i, signal_it=False)
    hub.send("status")
    time.sleep(0.3)
    hub.terminate()

    reports = []
    for name in sorted(os.listdir(logdir)):
        if name.startswith("station") and name.endswith(".json"):
            with open(os.path.join(logdir, name)) as f:
                reports.append(json.load(f))
    if not reports:
        print("no station reports")
        return 2
    if traffic is not None:
        traffic.close()
        return mac_summary(traffic, reports, hub, died, logdir)

    if args.window:
        a, b = (float(x) for x in args.window.split(":"))
        w_from, w_to = t0 + a, t0 + b
    else:
        w_from, w_to = t0 + args.settle, t_end - 1.0
    glob, per = blackouts([e for e in all_events if e[1] != "start" or e[2][0] not in map(str, late)], t0, t_end, args.settle)
    m = delivery(reports, n, w_from, w_to, glob, per, args.settle)

    print()
    print("Stations (last run of each):")
    last = {}
    for rep in reports:
        last[rep["station"]] = rep
    for i in sorted(last):
        r = last[i]
        st, c = r["status"], r["stats"]["counters"]
        print(
            "  %d: %-11s coord %d  D=%d  cfo %+6.0f Hz  sync losses %d  slips %d  ctrl ok/fail %d/%d  "
            "blocks sent %d  received %d  decoder failures %d  damaged %d  rejected %d"
            % (
                i,
                st["state"],
                st["coord_id"],
                st["echo_delay"],
                st["cfo_hz"],
                st["sync_losses"],
                st["sync_slips"],
                st["ctrl_ok"],
                st["ctrl_fail"],
                c["sent"],
                c["received"],
                c["failed"],
                c["corrupt"],
                c["rejected"],
            )
        )
    hub_waits = [l for l in hub.lines if "waited" in l]
    print("  hub: %d slow-station waits over 0.25 s" % len(hub_waits))

    print()
    print(
        "Delivery of test blocks (MCS %d) sent between %.1f s and %.1f s, sender -> receiver:"
        % (args.mcs, w_from - t0, w_to - t0)
    )
    if glob or per:
        print(
            "  (not counted: %s)"
            % ", ".join(
                ["everyone %.1f-%.1f s" % (a - t0, b - t0) for a, b in glob]
                + ["station %d %.1f-%.1f s" % (i, a - t0, min(b, t_end) - t0) for i, l in per.items() for a, b in l]
            )
        )
    print("        " + "".join("   to %d  " % r for r in range(n)))
    worst = 1.0
    for s in range(n):
        row = "  from %d" % s
        for r in range(n):
            if (s, r) in m:
                ok, tot = m[(s, r)]
                frac = ok / tot
                worst = min(worst, frac)
                row += " %7.2f%% " % (100.0 * frac)
            else:
                row += "     -    "
        print(row)
    outs = outages(reports, n, all_events, t0)
    if outs:
        print("  longest outage around each event (pairs of stations that kept running):")
        for t, what, w, worst, pair in outs:
            print(
                "    %5.1f s %-5s %-8s %s"
                % (t, what, " ".join(w), "%.2f s (%d -> %d)" % (worst, pair[0], pair[1]) if pair else "-")
            )
    total_ok = sum(v[0] for v in m.values())
    total = sum(v[1] for v in m.values())
    print("  overall %d / %d (%.2f%%)" % (total_ok, total, 100.0 * total_ok / max(1, total)))
    with open(os.path.join(logdir, "summary.json"), "w") as f:
        json.dump(
            {
                "delivery": {"%d->%d" % k: v for k, v in m.items()},
                "window": [w_from - t0, w_to - t0],
                "worst": worst,
            },
            f,
            indent=1,
        )
    if args.expect > 0 and (not m or worst < args.expect):
        print("FAILED: worst pair %.2f%% is below %.2f%%" % (100 * worst, 100 * args.expect))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
