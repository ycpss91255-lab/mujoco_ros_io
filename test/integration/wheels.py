import csv
import sys


mode, path, *offset = sys.argv[1:]
with open(path) as stream:
    rows = list(csv.DictReader(stream))[int(offset[0]) if offset else 0:]
assert rows and float(rows[-1]["sim_s"]) > float(rows[0]["sim_s"]), "No simulation progress"
controls = ("left_ctrl", "right_ctrl")
wheels = ("left_rad_s", "right_rad_s")
peaks = {key: max(abs(float(row[key])) for row in rows) for key in controls + wheels}
print(mode, len(rows), peaks)
if mode == "isolate":
    assert all(float(row[key]) == 0 for row in rows for key in controls)
    assert all(abs(float(row[key])) < 0.01 for row in rows for key in wheels)
else:
    assert mode == "drive"
    assert any(all(float(row[key]) > 1 for key in controls + wheels) for row in rows)
