import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

output = Path(sys.argv[1])
mode = sys.argv[2]
probe = json.loads((output / "ffprobe.json").read_text())
encoded = Counter(int(float(frame["best_effort_timestamp_time"])) for frame in probe["frames"])
kept = Counter(
    int(float(timestamp))
    for timestamp in re.findall(r"\bpts_time:([\d.]+)", (output / "mpdecimate.log").read_text())
)
source = json.loads((output / "source-frames.json").read_text())
hashes = defaultdict(set)
for elapsed_ms, digest, _ in source:
    hashes[int(elapsed_ms / 1000)].add(digest)

start_ms = source[0][2]
pallet_positions = defaultdict(list)
with (output / "controls.csv").open() as stream:
    controls = []
    pallet_x = []
    idle_before = idle_after = False
    for row in csv.DictReader(stream):
        wall_ms = int(row["wall_ns"]) / 1e6
        if wall_ms < start_ms or wall_ms > source[-1][2]:
            continue
        if float(row["left_ctrl"]) or float(row["right_ctrl"]):
            idle_after = False
            controls.append((wall_ms, float(row["sim_s"])))
            position = float(row["pallet_x"])
            pallet_positions[int((wall_ms - start_ms) / 1000)].append(position)
            pallet_x.append(position)
        elif controls:
            idle_after = True
        else:
            idle_before = True
assert len(controls) > 1, "The recording has no sustained ROS-driven wheel motion"
assert idle_before and idle_after, "Recording does not bracket the wheel drive"
assert all(next_sample[0] - sample[0] < 250 for sample, next_sample in zip(controls, controls[1:])), (
    "Wheel drive was interrupted or the control trace dropped samples")
motion_start, first_sim = controls[0]
motion_end, last_sim = controls[-1]
ratio = (last_sim - first_sim) / ((motion_end - motion_start) / 1000)
travel = {second: max(positions) - min(positions) for second, positions in pallet_positions.items()}
rows = [
    {
        "second": second,
        "source_unique": len(hashes[second]),
        "recorded": encoded[second],
        "mpdecimate_kept": kept[second],
        "pallet_travel_m": travel.get(second, 0),
        "driven_full_second": (
            motion_start <= start_ms + second * 1000
            and start_ms + (second + 1) * 1000 <= motion_end
            and (second + 1) * 1000 <= source[-1][0]
        ),
    }
    for second in range(max(max(hashes), max(encoded)) + 1)
]
push = max(pallet_x) - pallet_x[0]
report = {"mode": mode, "sim_seconds_per_wall_second": ratio,
          "pallet_displacement_m": push, "seconds": rows}
(output / "video-metrics.json").write_text(json.dumps(report, indent=2) + "\n")
moving = [row for row in rows if row["driven_full_second"]]
assert len(moving) >= 7, "Fewer than seven complete seconds of recorded wheel drive"
assert push >= 0.5, f"Pallet moved only {push:.3f} m"
assert 0.95 <= ratio <= 1.05, f"Real-time ratio was {ratio:.3f}"
for row in moving:
    assert row["source_unique"] >= 55, f"Too few unique source frames: {row}"
    assert row["recorded"] >= 55, f"Too few recorded frames: {row}"
    assert row["mpdecimate_kept"] >= 55, f"Too few frames after mpdecimate: {row}"
