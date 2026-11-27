#!/usr/bin/env python3
import argparse
import csv
import math
import queue
import re
import shlex
import shutil
import subprocess
import threading
import time
import traceback
from collections import deque

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation


def generate_report(csv_path, output, package, device, balls):
    import html
    import statistics
    from datetime import datetime
    from pathlib import Path

    with open(csv_path, newline="") as f:
        rows = list(csv.DictReader(f))

    def val(r, k):
        try:
            return float(r.get(k, ""))
        except (ValueError, TypeError):
            return math.nan

    active = [r for r in rows if val(r, "fps") > 0]

    def values(k, rs=active):
        return [val(r, k) for r in rs if math.isfinite(val(r, k))]

    def fmt(x):
        return f"{x:,.2f}" if math.isfinite(x) else "N/A"

    def stat(k, fn=statistics.mean):
        v = values(k)
        return fn(v) if v else math.nan

    def peak(k):
        return stat(k, max)

    def esc(s):
        return html.escape(str(s))

    duration = (
        val(active[-1], "seconds") - val(active[0], "seconds") if len(active) > 1 else 0
    )
    missed = peak("missed")
    refresh = stat("refresh")
    fps = stat("fps")
    cards = [
        ("Average sampled FPS", fmt(fps)),
        ("CPU / all logical cores", fmt(stat("cpu_device")) + "%"),
        ("Average PSS", fmt(stat("pss")) + " MiB"),
        ("Estimated missed slots", fmt(missed)),
    ]

    def chart(title, ks, rs=rows):
        from io import StringIO

        from matplotlib.backends.backend_svg import FigureCanvasSVG
        from matplotlib.figure import Figure
        from matplotlib.ticker import MaxNLocator, ScalarFormatter

        labels = {
            "fps": "Presented FPS",
            "refresh": "Display refresh",
            "cpu": "Total process",
            "cpu_user": "User space",
            "cpu_kernel": "Kernel space",
            "cpu_device": "All-core normalized CPU",
            "pss": "PSS",
            "rss": "RSS",
            "native": "Native heap",
            "java": "Java heap",
            "graphics": "Graphics",
            "swap": "Swap PSS",
            "frame_avg": "Window mean",
            "frame_p95": "Window P95",
            "frame_p99": "Window P99",
            "frame_max": "Window maximum",
            "missed": "Estimated missed slots",
            "ring_gaps": "Discontinuities",
            "threads": "Threads",
            "minor_faults": "Minor faults",
            "major_faults": "Major faults",
        }
        colors = ["#174f91", "#b44b24", "#26734d", "#7953a2"]
        fig = Figure(figsize=(11, 3.5), facecolor="white", layout="constrained")
        ax = fig.subplots()
        times = [val(r, "seconds") for r in rs]
        if active:
            ax.axvspan(
                val(active[0], "seconds"),
                val(active[-1], "seconds"),
                color="#e8edf3",
                alpha=0.65,
                label="Active sample span",
                zorder=0,
            )
        missing = []
        for k, c in zip(ks, colors):
            if not values(k, rs):
                missing.append(labels[k])
                continue
            ys = [val(r, k) for r in rs]
            if k == "fps":
                ys = [v if v > 0 else math.nan for v in ys]
            ax.plot(
                times,
                ys,
                label=labels[k],
                color=c,
                lw=1.35,
                marker=".",
                markersize=2.5,
                drawstyle="steps-post"
                if k in ("missed", "ring_gaps", "threads")
                else "default",
            )
        ax.set_xlabel("Elapsed time (s)")
        ax.set_ylabel(title.split("[")[-1].rstrip("]") if "[" in title else "Count")
        ax.grid(True, color="#dce1e6", linewidth=0.65)
        ax.set_axisbelow(True)
        ax.xaxis.set_major_locator(MaxNLocator(12))
        ax.yaxis.set_major_locator(MaxNLocator(7))
        ax.yaxis.set_major_formatter(ScalarFormatter(useOffset=False))
        ax.spines[["top", "right"]].set_visible(False)
        if times:
            ax.set_xlim(0, max(times) or 1)
        if ks == ["fps", "refresh"]:
            ax.set_ylim(bottom=max(0, min(values("fps") or [0]) - 2))
        ax.legend(
            loc="upper center",
            bbox_to_anchor=(0.5, 1.17),
            ncol=min(4, len(ks) + 1),
            frameon=False,
            fontsize=8,
        )
        out = StringIO()
        FigureCanvasSVG(fig).print_svg(out)
        svg = out.getvalue()
        svg = svg[svg.index("<svg") :]
        return (
            '<section class="figure"><h2>'
            + esc(title)
            + "</h2>"
            + svg
            + ("<p>Unavailable: " + esc(", ".join(missing)) + "</p>" if missing else "")
            + "</section>"
        )

    metrics = [
        ("Presented FPS", "fps", "FPS"),
        ("Refresh rate", "refresh", "Hz"),
        ("Process CPU (one-core equivalent)", "cpu", "%"),
        ("User CPU", "cpu_user", "%"),
        ("Kernel CPU", "cpu_kernel", "%"),
        ("Normalized CPU", "cpu_device", "%"),
        ("PSS", "pss", "MiB"),
        ("RSS", "rss", "MiB"),
        ("Native heap", "native", "MiB"),
        ("Java heap", "java", "MiB"),
        ("Graphics", "graphics", "MiB"),
        ("Swap PSS", "swap", "MiB"),
        ("Presentation interval (window mean)", "frame_avg", "ms"),
        ("Window P95", "frame_p95", "ms"),
        ("Window P99", "frame_p99", "ms"),
        ("Window maximum interval", "frame_max", "ms"),
        ("Threads", "threads", ""),
        ("Minor faults", "minor_faults", "/s"),
        ("Major faults", "major_faults", "/s"),
    ]
    table = "".join(
        f"<tr><td>{esc(label)} ({esc(unit)})</td><td>{fmt(stat(k, min))}</td><td>{fmt(stat(k))}</td><td>{fmt(stat(k, statistics.median))}</td><td>{fmt(peak(k))}</td></tr>"
        for label, k, unit in metrics
    )
    growth = peak("pss") - values("pss")[0] if values("pss") else math.nan
    charts = "".join(
        chart(title, ks)
        for title, ks in [
            ("Presented FPS [FPS]", ["fps", "refresh"]),
            ("Process CPU [ % of one core ]", ["cpu", "cpu_user", "cpu_kernel"]),
            ("Normalized CPU [%]", ["cpu_device"]),
            ("Proportional set size (PSS) [MiB]", ["pss"]),
            ("Resident set size (RSS) [MiB]", ["rss"]),
            ("Native and Java heap [MiB]", ["native", "java"]),
            ("Graphics and swap memory [MiB]", ["graphics", "swap"]),
            (
                "Presentation intervals [ms]",
                ["frame_avg", "frame_p95", "frame_p99", "frame_max"],
            ),
            ("Cumulative estimated missed slots", ["missed"]),
            ("Timestamp discontinuities", ["ring_gaps"]),
            ("Process threads", ["threads"]),
            ("Minor page faults [faults/s]", ["minor_faults"]),
            ("Major page faults [faults/s]", ["major_faults"]),
        ]
    )
    doc = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Flutter Performance Report</title><style>body{background:white;color:#20252b;font:15px Arial,sans-serif;margin:0}main{max-width:1150px;margin:auto;padding:36px 28px}h1{font-size:30px;margin:12px 0}h2{font-size:19px;margin:0 0 16px}p{line-height:1.6;color:#49515a}.cards{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border-block:1px solid #b9c1ca;margin:24px 0}.tile{padding:16px 10px;font-size:13px}.tile strong{display:block;font-size:26px;margin-top:8px;font-weight:600;color:#172e49}section{padding:24px 0;border-bottom:1px solid #d7dce1}.figure svg{display:block;width:100%;height:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}td,th{padding:10px;border-bottom:1px solid #d7dce1;text-align:right}th{background:#f0f2f4}td:first-child,th:first-child{text-align:left}.scroll{overflow:auto}@media(max-width:700px){.cards{grid-template-columns:repeat(2,1fr)}main{padding:14px}}@media print{section,.tile{break-inside:avoid}main{padding:0}}</style><main>"""
    doc += f"<p>ANDROID / SURFACEFLINGER / PERFORMANCE TELEMETRY</p><h1>Flutter Performance Report</h1><p>{esc(package)} · Device {esc(device)} · {esc(datetime.now().isoformat(timespec='seconds'))}<br>Configured maximum balls: {esc(balls if balls else 'Not specified')} · {len(rows)} samples · {len(active)} positive-FPS samples · active sample span {duration:.2f}s</p>"
    doc += (
        '<div class="cards">'
        + "".join(
            f'<div class="tile">{esc(k)}<strong>{esc(v)}</strong></div>'
            for k, v in cards
        )
        + "</div>"
    )
    doc += f"<section><h2>Executive summary</h2><p>Peak process CPU: {fmt(peak('cpu'))}% of one core equivalent. Peak PSS: {fmt(peak('pss'))} MiB. PSS growth from first active sample to peak: {fmt(growth)} MiB. Maximum sampled presentation interval: {fmt(peak('frame_max'))} ms. Maximum observed discontinuity counter: {fmt(peak('ring_gaps'))}.</p></section>"
    doc += (
        '<section class="scroll"><h2>Active sample statistics</h2><table><thead><tr><th>Metric</th><th>Min</th><th>Mean</th><th>Median</th><th>Max</th></tr></thead><tbody>'
        + table
        + '</tbody></table></section><div class="charts">'
        + charts
        + "</div>"
    )
    doc += "<section><h2>Methodology and limitations</h2><p>Active samples are inferred from positive FPS; rolling windows can extend beyond animation boundaries. Charts include idle samples; FPS zero is omitted from the FPS chart to preserve active detail. Shading marks the first-to-last positive FPS sample span, not exact animation boundaries. Means are unweighted sample means; repeated snapshots may occur. Window percentiles are not whole-run frame percentiles. Presentation intervals are not GPU execution times. Missed slots are estimated, gaps over 500 ms are excluded and counted as discontinuities; counters may reset on process restart. CPU normalization divides by logical core count, not heterogeneous core performance. GPU utilization, actual jank and power are not measured. Ball count is user-supplied metadata, not independently verified. A short run cannot establish absence of memory leaks.</p></section></main></html>"
    Path(output).write_text(doc, encoding="utf-8")
    print("[REPORT]", Path(output).resolve(), flush=True)


p = argparse.ArgumentParser()
p.add_argument("--device", default="RF8M9392TAK")
p.add_argument("--package", default="com.example.flutter_render_bench")
p.add_argument("--interval", type=float, default=1)
p.add_argument("--frame-interval", type=float, default=0.4)
p.add_argument("--layer")
p.add_argument("--csv", default="benchmark.csv")
p.add_argument("--diagnose", action="store_true")
p.add_argument("--html")
p.add_argument("--balls", type=int)
p.add_argument("--report-only", action="store_true")
a = p.parse_args()
from pathlib import Path

report_path = a.html or str(Path(a.csv).with_suffix(".html"))
if Path(report_path).resolve() == Path(a.csv).resolve():
    p.error("CSV and HTML must be different files")
if a.report_only:
    generate_report(a.csv, report_path, a.package, a.device, a.balls)
    raise SystemExit
ADB = shutil.which("adb")
N = math.nan
if not ADB or min(a.interval, a.frame_interval) <= 0:
    p.error("ADB required and intervals must be positive")
base = [ADB, "-s", a.device]
subprocess.run(base + ["get-state"], check=True, timeout=10)
stop = threading.Event()
events = queue.Queue()
lock = threading.Lock()
state = {}
warned = set()


def shell(*args):
    try:
        return subprocess.check_output(
            base + ["shell", shlex.join(args)],
            text=True,
            stderr=subprocess.STDOUT,
            timeout=5,
        ).strip()
    except (OSError, subprocess.SubprocessError) as e:
        msg = f"{args}: {getattr(e, 'output', str(e))}"
        if msg not in warned:
            print("[ADB]", msg, flush=True)
            warned.add(msg)
        return ""


def number(s, pattern, scale=1):
    m = re.search(pattern, s, re.MULTILINE)
    return float(m[1].replace(",", "")) / scale if m else N


def normalize_layer(line):
    line = line.strip()
    if line.startswith("RequestedLayerState{"):
        line = line[len("RequestedLayerState{") :]
        line = re.split(r"\s+(?:parentId|relativeParentId|z)=", line, maxsplit=1)[
            0
        ].removesuffix("}")
    return line


def layers():
    ls = shell("dumpsys", "SurfaceFlinger", "--list").splitlines()
    return sorted(
        [normalize_layer(x) for x in ls if a.package in x],
        key=lambda x: ("SurfaceView" not in x, "BLAST" not in x, "Background" in x),
    )


def latency(name):
    lines = shell("dumpsys", "SurfaceFlinger", "--latency", name).splitlines()
    try:
        period = int(lines[0])
    except (IndexError, ValueError):
        return 0, []
    ts = []
    for line in lines[1:]:
        try:
            _, actual, _ = map(int, line.split())
            if 0 < actual < 9223372036854775807:
                ts.append(actual)
        except ValueError:
            pass
    return period, sorted(set(ts))


def diagnose():
    print(shell("getprop", "ro.build.version.release"))
    for name in layers():
        period, ts = latency(name)
        print(f"{name!r}: period={period}, valid timestamps={len(ts)}")
    print(shell("dumpsys", "gfxinfo", a.package)[:4000])


if a.diagnose:
    diagnose()
    raise SystemExit


def publish(**kw):
    with lock:
        state.update(kw)


def percentile(xs, p):
    return sorted(xs)[max(0, math.ceil(len(xs) * p) - 1)] if xs else N


def frame_worker():
    name = None
    last = None
    period0 = None
    retry = 0
    gaps = deque()
    missed = 0
    lost = 0
    last_new = 0
    active_pid = None
    while not stop.is_set():
        begin = time.monotonic()
        with lock:
            pid = state.get("pid")
        if pid != active_pid:
            name = None
            last = None
            gaps.clear()
            missed = lost = 0
            retry = 0
            active_pid = pid
        if not pid:
            stop.wait(0.3)
            continue
        if not name and begin >= retry:
            candidates = [normalize_layer(a.layer)] if a.layer else layers()
            print("[LAYERS]", candidates, flush=True)
            for candidate in candidates:
                period, ts = latency(candidate)
                print("[PROBE]", candidate, period, len(ts), flush=True)
                # Do not silently substitute an unrelated UI/window layer.
                if (
                    period > 0
                    and ts
                    and (
                        a.layer
                        or (
                            "SurfaceView" in candidate and "Background" not in candidate
                        )
                    )
                ):
                    name = candidate
                    last = None
                    last_new = begin
                    print("[SURFACE]", name, flush=True)
                    break
            retry = time.monotonic() + 10
        period, ts = latency(name) if name else (0, [])
        fps = avg = p95 = p99 = worst = rate = N
        if period > 0 and ts:
            rate = 1e9 / period
            if period0 != period:
                gaps.clear()
                last = None
                period0 = period
            if last is not None and last in ts:
                new = [t for t in ts if t > last]
                if new:
                    last_new = begin
                    for x, y in zip([last] + new, new):
                        d = y - x
                        if 0 < d <= 500_000_000:
                            gaps.append((y, d))
                            missed += max(0, round(d / period) - 1)
                        elif d > 500_000_000:
                            gaps.clear()
                            lost += 1
                while gaps and gaps[0][0] < ts[-1] - 1_000_000_000:
                    gaps.popleft()
            elif last is not None:
                lost += 1
                gaps.clear()
                last_new = begin
            last = ts[-1]
            if gaps and begin - last_new < 1.2:
                ds = [d / 1e6 for _, d in gaps]
                avg = sum(ds) / len(ds)
                fps = 1000 / avg
                p95 = percentile(ds, 0.95)
                p99 = percentile(ds, 0.99)
                worst = max(ds)
            elif begin - last_new >= 1.2:
                gaps.clear()
                fps = 0  # retain watermark to avoid replaying old frames
        else:
            name = None
            last = None
            gaps.clear()
            retry = time.monotonic() + 10
        publish(
            fps=fps,
            frame_avg=avg,
            frame_p95=p95,
            frame_p99=p99,
            frame_max=worst,
            refresh=rate,
            missed=missed if name else N,
            ring_gaps=lost,
            layer=name or "No valid Flutter Surface latency",
        )
        stop.wait(max(0, a.frame_interval - (time.monotonic() - begin)))


def proc_stat(pid):
    s = shell("cat", f"/proc/{pid}/stat")
    try:
        f = s.rsplit(")", 1)[1].split()
        return (
            int(f[11]),
            int(f[12]),
            int(f[17]),
            int(f[7]),
            int(f[9]),
            int(f[19]),
            time.monotonic(),
        )
    except (ValueError, IndexError):
        return None


def resources():
    hz = shell("getconf", "CLK_TCK")
    hz = int(hz) if hz.isdigit() else None
    cores = shell("getconf", "_NPROCESSORS_ONLN")
    cores = int(cores) if cores.isdigit() else None
    prev = None
    old = None
    while not stop.is_set():
        begin = time.monotonic()
        ids = shell("pidof", a.package).split()
        pid = ids[0] if ids and ids[0].isdigit() else None
        publish(pid=pid)
        if pid != old:
            prev = None
            old = pid
        if not pid:
            stop.wait(a.interval)
            continue
        cur = proc_stat(pid)
        cpu = user = kernel = minor = major = N
        if cur and prev and cur[5] == prev[5] and hz and cur[6] > prev[6]:
            dt = cur[6] - prev[6]
            user = (cur[0] - prev[0]) * 100 / hz / dt
            kernel = (cur[1] - prev[1]) * 100 / hz / dt
            cpu = user + kernel
            minor = (cur[3] - prev[3]) / dt
            major = (cur[4] - prev[4]) / dt
        prev = cur
        m = shell("dumpsys", "meminfo", pid)

        def mem(key):
            return number(m, r"TOTAL " + key + r":\s*([\d,]+)", 1024)

        def summary(key):
            return number(m, r"^\s*" + key + r":\s*([\d,]+)", 1024)

        publish(
            cpu=cpu,
            cpu_user=user,
            cpu_kernel=kernel,
            cpu_device=cpu / cores if cores else N,
            pss=mem("PSS"),
            rss=mem("RSS"),
            swap=mem("SWAP PSS"),
            native=summary("Native Heap"),
            java=summary("Java Heap"),
            graphics=summary("Graphics"),
            threads=cur[2] if cur else N,
            minor_faults=minor,
            major_faults=major,
        )
        stop.wait(max(0, a.interval - (time.monotonic() - begin)))


def guarded(fn):
    try:
        fn()
    except Exception:
        traceback.print_exc()
        events.put("Collector failed: " + fn.__name__)


panels = [
    ("CPU (% of one core)", ["cpu", "cpu_user", "cpu_kernel"]),
    ("Memory (MiB)", ["pss", "rss"]),
    ("Memory categories (MiB)", ["native", "java", "graphics", "swap"]),
    ("Presented cadence FPS / refresh Hz", ["fps", "refresh"]),
    (
        "Presentation intervals (ms)",
        ["frame_avg", "frame_p95", "frame_p99", "frame_max"],
    ),
    ("Estimated missed slots / discontinuities", ["missed", "ring_gaps"]),
    ("Process threads", ["threads"]),
    ("Page faults / sec", ["minor_faults", "major_faults"]),
    ("CPU (% of all logical cores)", ["cpu_device"]),
]
keys = list(dict.fromkeys(k for _, ks in panels for k in ks))
history = deque(maxlen=600)
fig, axes = plt.subplots(3, 3, figsize=(16, 9))
fig.patch.set_facecolor("#10151e")
fig.suptitle("FLUTTER | LIVE PERFORMANCE", color="white", fontsize=17)
lines = {}
palette = ["#38bdf8", "#4ade80", "#fbbf24", "#fb7185"]
for ax, (title, ks) in zip(axes.flat, panels):
    ax.set_facecolor("#192231")
    ax.set_title(title, color="white", fontsize=10)
    ax.tick_params(colors="#cbd5e1", labelsize=8)
    ax.grid(alpha=0.15)
    for i, k in enumerate(ks):
        (lines[k],) = ax.plot([], [], label=k, color=palette[i], lw=1.6)
    ax.legend(fontsize=7, loc="upper left")
status = fig.text(0.02, 0.015, "Waiting for data", color="white", fontsize=9)
fig.tight_layout(rect=(0, 0.05, 1, 0.95))
file = open(a.csv, "w", newline="")
writer = csv.DictWriter(file, fieldnames=["seconds", "pid", "layer"] + keys)
writer.writeheader()
start = time.monotonic()
last_log = -1
for fn in (resources, frame_worker):
    threading.Thread(target=guarded, args=(fn,), daemon=True).start()


def update(_):
    global last_log
    t = time.monotonic() - start
    if t - last_log < min(a.interval, a.frame_interval):
        return
    last_log = t
    with lock:
        row = {k: state.get(k, N) for k in keys}
        row.update(seconds=t, pid=state.get("pid"), layer=state.get("layer", "Probing"))
    history.append(row)
    writer.writerow(row)
    file.flush()
    times = [r["seconds"] for r in history]
    for ax, (_, ks) in zip(axes.flat, panels):
        for k in ks:
            lines[k].set_data(times, [r[k] for r in history])
            v = row[k]
            lines[k].set_label(f"{k}: {v:.2f}" if math.isfinite(v) else f"{k}: N/A")
        ax.relim()
        ax.autoscale_view()
        ax.set_xlim(max(0, t - 60), max(60, t))
        ax.legend(fontsize=7, loc="upper left")
    msg = f"PID {row['pid']} | {row['layer']} | N/A = unavailable; missed slots are estimates; gaps >500ms excluded"
    while not events.empty():
        msg = events.get_nowait()
    status.set_text(msg)


ani = FuncAnimation(fig, update, interval=200, cache_frame_data=False)
try:
    plt.show()
except KeyboardInterrupt:
    pass
finally:
    stop.set()
    file.close()
    generate_report(a.csv, report_path, a.package, a.device, a.balls)
