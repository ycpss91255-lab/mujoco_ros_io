import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

source, destination = map(Path, sys.argv[1:])
rates = json.loads((source.parent / "rates.json").read_text())
series = defaultdict(list)
with source.open() as stream:
    for sample in csv.DictReader(stream):
        series[sample["topic"]].append(sample)
for field, ylabel, name in (("publish_interval_hz", "Publish rate (Hz)", "rate"),
                            ("latency_ms", "DDS publish to ROS callback (ms)", "latency")):
    fig, axes = plt.subplots(3, 3, figsize=(13, 8), sharex=True, layout="constrained")
    for axis, (topic, samples) in zip(axes.flat, series.items()):
        bins = defaultdict(list)
        start_ns = int(samples[0]["publish_ns"])
        if name == "rate":
            for row in samples:
                second = (int(row["publish_ns"]) - start_ns) // 1_000_000_000
                bins[second].append(row)
            times = range(1, max(bins))
            readings = [len(bins[second]) for second in times]
            axis.axhline(rates[topic]["configured_hz"], linestyle="--", color="gray",
                         label="configured")
        else:
            for row in samples:
                second = math.floor(float(row["elapsed_s"]))
                bins[second].append(float(row[field]))
            times = sorted(bins)
            readings = [sum(bins[second]) / len(bins[second]) for second in times]
        axis.plot(times, readings, marker=".", label="1 s count" if name == "rate" else "1 s mean")
        axis.set_title(topic.replace("/camera_bot/camera/", "/camera/"), fontsize=9)
        axis.grid(alpha=.25)
        axis.legend(loc="best", fontsize=7)
    fig.supxlabel("Elapsed wall time (s)")
    fig.supylabel(ylabel)
    fig.savefig(destination / f"nuc-integration-{name}.png", dpi=140)
    plt.close(fig)
