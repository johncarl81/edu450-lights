"""Export a scripted-flight run (scenario.py) as a per-LED colour timeline, for rendering on a 3D model.

  uv run sim/export_timeline.py sim/runs/flight
  # -> docs/renders/lights_sim_timeline.csv and lights_sim_timeline.json

CSV columns: t_s, step_index, step_label, arm (FR/FL/BL/BR), led (0 = arm root, 1 = outer), r, g, b.
- t_s runs from 0 at board power-up, sampled at FPS frames a second over the whole run.
- Colours are what the decoder read from the firmware's bitstream: 0-255, after the board's global
  brightness (L 40), linear PWM values with no gamma.
- Each sample is the brightest colour that LED had during the preceding 1/FPS s, as render_lights.py's video
  frames are, so 40 ms strobe flashes are never dropped between samples.
- While the board is powered off (the power-cycle step) every LED reads 0.

The JSON holds the step start times and labels for captions, and the Pi's status timeline.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import json
from pathlib import Path

from board import read_board_log
from profiled_decoder import ARMS

DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "renders" / "lights_sim_timeline"
FPS = 30
LEDS_PER_ARM = 2
OFF = (0, 0, 0)


def brightest(colors: list[tuple[int, int, int]]) -> tuple[int, int, int]:
    return max(colors, key=sum)


def export(run_dir: Path, output: Path) -> tuple[Path, Path]:
    record = json.loads((run_dir / "run.json").read_text())
    logs = sorted(run_dir.glob("board-*.log"), key=lambda path: int(path.stem.split("-")[1]))
    log = read_board_log(logs)
    start, end = record["start"], record["end"]
    steps = record["steps"]
    step_starts = [step["at"] for step in steps]
    frame_times = [frame.time_s for frame in log.frames]
    power_cuts = [(step["at"], next((boot for boot in log.boots if boot > step["at"]), end))
                  for step in steps if step["event"] == "reboot"]

    rows = []
    sample_count = int((end - start) * FPS)
    for sample in range(sample_count + 1):
        when = start + sample / FPS
        step_index = max(0, bisect.bisect_right(step_starts, when) - 1)
        first = bisect.bisect_left(frame_times, when - 1 / FPS)
        last = bisect.bisect_right(frame_times, when)
        frames = log.frames[first:last] or log.frames[max(0, last - 1):last]
        powered = not any(cut <= when < boot for cut, boot in power_cuts)
        for arm in ARMS:
            for led in range(LEDS_PER_ARM):
                seen = [frame.arms[arm][led] for frame in frames if len(frame.arms[arm]) > led]
                r, g, b = brightest(seen) if seen and powered else OFF
                rows.append((f"{sample / FPS:.4f}", step_index, steps[step_index]["label"], arm, led, r, g, b))

    csv_path = output.with_suffix(".csv")
    json_path = output.with_suffix(".json")
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["t_s", "step_index", "step_label", "arm", "led", "r", "g", "b"])
        writer.writerows(rows)
    json_path.write_text(json.dumps({
        "fps": FPS,
        "duration_s": round(end - start, 3),
        "scheme": record["scheme"],
        "brightness_percent": record["brightness"],
        "leds": "led 0 = arm root, led 1 = outer; arms FR/FL/BL/BR in the kit frame (+Y forward, +X right)",
        "colours": "decoded from the firmware bitstream, 0-255 after global brightness, linear (no gamma)",
        "steps": [{"index": index, "start_s": round(step["at"] - start, 3), "label": step["label"],
                   "expect": step["expect"]} for index, step in enumerate(steps)],
        "pi_status": [{"start_s": round(at - start, 3), "status": status} for at, status in record["pi_status"]],
    }, indent=1))
    return csv_path, json_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Export a lights simulator run as a per-LED colour timeline.")
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Path without suffix")
    args = parser.parse_args()
    for path in export(args.run_dir, args.output):
        print(path)


if __name__ == "__main__":
    main()
