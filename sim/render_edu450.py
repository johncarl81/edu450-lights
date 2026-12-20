"""The simulated flight's arm lights drawn on the EDU-450 itself, seen from above: a GIF and a per-step strip.

  uv run --with pillow sim/render_edu450.py
  # reads  docs/renders/lights_sim_timeline.csv + .json   (export_timeline.py)
  #        sim/edu450_topview.json           (make_edu450_topview.py, from the kit CAD)
  # writes docs/renders/lights_sim_edu450.gif and lights_sim_edu450_strip.png

The airframe is the kit's real top view (plates, carbon arms, orange joints and motor holders, motors, LED
lamps, Here3, 10" prop discs), flat and schematic. LED colours are the decoded ones from the timeline,
gamma-encoded for the screen. Each GIF frame shows the brightest colour each LED had during the stretch of
flight it covers (2x speed), so 40 ms strobe flashes are never skipped.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

RENDERS = Path(__file__).resolve().parents[1] / "docs" / "renders"
TOPVIEW = Path(__file__).resolve().parent / "edu450_topview.json"
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")

GIF_WIDTH = 900
GIF_HEIGHT = 640
GIF_FPS = 10
GIF_SPEEDUP = 2
DRONE_PANEL = 640
VIEW_RADIUS_MM = 365
STRIP_PANEL = 380
STRIP_COLUMNS = 6
STRIP_WINDOW_S = 2.0
DISPLAY_GAMMA = 1 / 2.2

ARMS = ("FR", "FL", "BL", "BR")
QUADRANT_OF_ARM = {"FR": "A", "BR": "B", "BL": "C", "FL": "D"}
BACKGROUND = (16, 18, 22)
TEXT = (225, 228, 232)
DIM_TEXT = (140, 146, 156)

# Kit colours, muted for a dark schematic: carbon, the orange printed/anodised joints and holders, motors.
PART_STYLE = {
    "landing_leg": ((44, 46, 52), None),
    "leg_lock": ((60, 62, 68), None),
    "landing_gear_mount": ((70, 72, 78), None),
    "bottom_plate": ((34, 36, 41), (64, 67, 74)),
    "arm": ((40, 42, 47), (78, 82, 90)),
    "top_plate": ((38, 40, 46), (84, 88, 96)),
    "joint_bottom": ((196, 98, 38), None),
    "joint_top": ((228, 118, 46), (255, 160, 90)),
    "motor_holder_bottom": ((196, 98, 38), None),
    "motor_holder_top": ((228, 118, 46), (255, 160, 90)),
    "motor_base": ((90, 94, 102), None),
    "motor": ((58, 60, 66), (150, 155, 165)),
    "led_lamp": ((205, 210, 218), (240, 242, 246)),
    "here3": ((30, 31, 35), (120, 124, 132)),
    "prop": ((44, 46, 52), (58, 61, 68)),
}
PROP_DIAMETER_MM = 254.0
STATUS_COLOURS = {
    "CUBE_LINK_LOST": (200, 60, 200), "EMERGENCY_STOP": (230, 40, 40), "FAILSAFE": (230, 40, 40),
    "BATTERY_LOW": (240, 160, 20), "NAVIGATION_BAD": (230, 220, 40), "RETURNING": (200, 200, 200),
    "AUTONOMOUS": (60, 200, 230), "ARMED": (60, 200, 90), "READY": (40, 140, 70), "NOT_READY": (70, 90, 120),
    "SILENT": (60, 60, 60), "OFF": (35, 35, 35),
}


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / f"DejaVuSans{'-Bold' if bold else ''}.ttf"), size)


def display(rgb) -> tuple[int, int, int]:
    return tuple(int(round(255 * (channel / 255) ** DISPLAY_GAMMA)) for channel in rgb)


class Airframe:
    """The kit outline, drawn once per size; LEDs drawn on top per frame."""

    def __init__(self, topview: dict, size: int):
        self.topview = topview
        self.size = size
        self.scale = size / (2 * VIEW_RADIUS_MM)

    def to_pixels(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        return self.size / 2 + x_mm * self.scale, self.size / 2 - y_mm * self.scale

    def base(self, labels: bool = True) -> Image.Image:
        image = Image.new("RGB", (self.size, self.size), BACKGROUND)
        draw = ImageDraw.Draw(image)
        outline_width = max(1, round(self.size / 450))
        for part in self.topview["parts"]:
            fill, edge = PART_STYLE.get(part["kind"], ((60, 60, 60), None))
            rings = part["polygons"]
            # Outer rings first, holes (rings inside another) cut back to the background.
            for ring in sorted(rings, key=lambda ring: -abs(ring_area(ring))):
                points = [self.to_pixels(x, y) for x, y in ring]
                if len(points) >= 3:
                    is_hole = any(ring is not other and contains(other, ring[0]) for other in rings
                                  if abs(ring_area(other)) > abs(ring_area(ring)))
                    draw.polygon(points, fill=BACKGROUND if is_hole else fill,
                                 outline=edge if edge and not is_hole else None)
        self.draw_props(image)
        draw = ImageDraw.Draw(image)
        self.draw_nose(draw)
        if labels:
            self.draw_labels(draw, outline_width)
        return image

    def draw_props(self, image: Image.Image) -> None:
        overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        radius = PROP_DIAMETER_MM / 2 * self.scale
        for x, y in self.topview["motor_centres"].values():
            cx, cy = self.to_pixels(x, y)
            draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=(255, 255, 255, 12),
                         outline=(200, 205, 215, 70), width=max(1, round(self.size / 400)))
        image.paste(Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB"))

    def draw_nose(self, draw: ImageDraw.ImageDraw) -> None:
        tip_x, tip_y = self.to_pixels(0, 128)
        size = 16 * self.scale
        draw.polygon([(tip_x, tip_y), (tip_x - size * 0.7, tip_y + size), (tip_x + size * 0.7, tip_y + size)],
                     fill=(235, 238, 242))

    def draw_labels(self, draw: ImageDraw.ImageDraw, outline_width: int) -> None:
        label_font = font(max(11, round(self.size / 38)), bold=True)
        for arm in ARMS:
            x, y = self.topview["motor_centres"][QUADRANT_OF_ARM[arm]]
            distance = math.hypot(x, y)
            lx, ly = self.to_pixels(x / distance * (distance + 168), y / distance * (distance + 168))
            draw.text((lx, ly), f"{arm} · {QUADRANT_OF_ARM[arm]}", fill=DIM_TEXT, anchor="mm", font=label_font)
        fx, fy = self.to_pixels(0, VIEW_RADIUS_MM - 14)
        draw.text((fx, fy), "FRONT", fill=DIM_TEXT, anchor="mm", font=font(max(10, round(self.size / 48)), bold=True))

    def leds(self, image: Image.Image, colours: dict, rings: dict | None = None) -> Image.Image:
        """colours[(arm, led)] = rgb as decoded; rings likewise for the strip's flash colour."""
        glow = Image.new("RGB", image.size, (0, 0, 0))
        glow_draw = ImageDraw.Draw(glow)
        draw = ImageDraw.Draw(image)
        core = max(2, round(4.0 * self.scale))
        for arm in ARMS:
            for led, (x, y) in enumerate(self.topview["led_positions"][QUADRANT_OF_ARM[arm]]):
                cx, cy = self.to_pixels(x, y)
                colour = display(colours[(arm, led)])
                halo = core * 3.2
                glow_draw.ellipse([cx - halo, cy - halo, cx + halo, cy + halo], fill=colour)
                if rings is not None and rings[(arm, led)] != colours[(arm, led)]:
                    outer = core * 2.2
                    draw.ellipse([cx - outer, cy - outer, cx + outer, cy + outer], outline=display(rings[(arm, led)]),
                                 width=max(2, core // 2))
                draw.ellipse([cx - core, cy - core, cx + core, cy + core],
                             fill=colour if sum(colour) else (34, 36, 40), outline=(110, 114, 122))
        return ImageChops.add(image, glow.filter(ImageFilter.GaussianBlur(radius=core * 1.7)))


def ring_area(ring) -> float:
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1])) / 2


def contains(ring, point) -> bool:
    x, y = point
    inside = False
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
            inside = not inside
    return inside


class Timeline:

    def __init__(self, csv_path: Path, json_path: Path):
        self.meta = json.loads(json_path.read_text())
        self.fps = self.meta["fps"]
        samples = defaultdict(dict)
        self.step_of_sample = {}
        with csv_path.open() as file:
            for row in csv.DictReader(file):
                index = round(float(row["t_s"]) * self.fps)
                samples[index][(row["arm"], int(row["led"]))] = (int(row["r"]), int(row["g"]), int(row["b"]))
                self.step_of_sample[index] = int(row["step_index"])
        self.samples = [samples[index] for index in range(len(samples))]
        self.steps = self.meta["steps"]

    @property
    def duration_s(self) -> float:
        return (len(self.samples) - 1) / self.fps

    def peak(self, start_s: float, end_s: float) -> dict:
        first = max(0, round(start_s * self.fps) + 1)
        last = min(len(self.samples) - 1, round(end_s * self.fps))
        window = self.samples[first:last + 1] or [self.samples[last]]
        return {key: max((sample[key] for sample in window), key=sum) for key in window[0]}

    def resting_and_flash(self, start_s: float, end_s: float) -> tuple[dict, dict]:
        window = self.samples[round(start_s * self.fps):round(end_s * self.fps)]
        resting, flash = {}, {}
        for key in window[0]:
            seen = [sample[key] for sample in window]
            brightest = max(seen, key=sum)
            rest = [colour for colour in seen if sum(colour) < sum(brightest) - 30]
            resting[key] = max(set(rest), key=rest.count) if rest else brightest
            flash[key] = brightest
        return resting, flash

    def step_at(self, when_s: float) -> int:
        return self.step_of_sample[min(len(self.samples) - 1, round(when_s * self.fps))]

    def status_at(self, when_s: float) -> str:
        current = "OFF"
        for change in self.meta["pi_status"]:
            if change["start_s"] <= when_s:
                current = change["status"]
        step = self.steps[self.step_at(when_s)]
        silent = any(s["label"].startswith(("Pi goes silent", "noise", "board power cycle")) for s in [step])
        return "SILENT" if silent else current


def gif_frame(airframe: Airframe, base: Image.Image, timeline: Timeline, when_s: float, span_s: float) -> Image.Image:
    frame = Image.new("RGB", (GIF_WIDTH, GIF_HEIGHT), BACKGROUND)
    frame.paste(airframe.leds(base.copy(), timeline.peak(when_s - span_s, when_s)), (0, 0))
    draw = ImageDraw.Draw(frame)
    x = DRONE_PANEL + 8
    step_index = timeline.step_at(when_s)
    draw.text((x, 28), "EDU-450 arm lights", fill=TEXT, font=font(21, bold=True))
    draw.text((x, 56), f"simulated flight · t = {when_s:4.1f} s", fill=DIM_TEXT, font=font(14))
    draw.text((x, 100), f"step {step_index + 1} / {len(timeline.steps)}", fill=DIM_TEXT, font=font(13))
    label = timeline.steps[step_index]["label"]
    lines = wrap(label, 23)
    for row, text in enumerate(lines[:3]):
        draw.text((x, 120 + row * 22), text, fill=TEXT, font=font(16, bold=True))
    status = timeline.status_at(when_s)
    top = 132 + 22 * min(3, len(lines))
    draw.text((x, top), "Pi decides", fill=DIM_TEXT, font=font(13))
    draw.rectangle([x, top + 24, x + 14, top + 38], fill=STATUS_COLOURS[status])
    draw.text((x + 22, top + 21), status.replace("_", " ").lower(), fill=TEXT, font=font(16, bold=True))
    notes = ["freefly scheme: front green, rear red", "outer LEDs: white strobe = pilot,",
             "cyan = computer, amber = battery", f"{GIF_SPEEDUP}x speed · decoded from the firmware"]
    for row, text in enumerate(notes):
        draw.text((x, GIF_HEIGHT - 96 + row * 19), text, fill=DIM_TEXT, font=font(12))
    progress = when_s / timeline.duration_s
    draw.rectangle([x, GIF_HEIGHT - 16, GIF_WIDTH - 16, GIF_HEIGHT - 12], fill=(50, 52, 58))
    draw.rectangle([x, GIF_HEIGHT - 16, x + (GIF_WIDTH - 16 - x) * progress, GIF_HEIGHT - 12], fill=(150, 155, 165))
    return frame


def wrap(text: str, width: int) -> list[str]:
    lines, current = [], ""
    for word in text.split(" "):
        candidate = f"{current} {word}".strip()
        if len(candidate) > width and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    return lines + [current]


def render_gif(topview: dict, timeline: Timeline, path: Path) -> None:
    airframe = Airframe(topview, DRONE_PANEL)
    base = airframe.base()
    span_s = GIF_SPEEDUP / GIF_FPS
    with tempfile.TemporaryDirectory(prefix="edu450-gif-") as frames:
        count = int(timeline.duration_s / span_s)
        for index in range(count):
            gif_frame(airframe, base, timeline, (index + 1) * span_s, span_s).save(f"{frames}/f_{index:05d}.png")
        palette = (f"fps={GIF_FPS},split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];"
                   "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(GIF_FPS), "-i",
                        f"{frames}/f_%05d.png", "-vf", palette, str(path)], check=True)


def render_strip(topview: dict, timeline: Timeline, path: Path) -> None:
    airframe = Airframe(topview, STRIP_PANEL)
    base = airframe.base(labels=False)
    steps = timeline.steps
    caption = 62
    rows = math.ceil(len(steps) / STRIP_COLUMNS)
    strip = Image.new("RGB", (STRIP_PANEL * STRIP_COLUMNS, 50 + rows * (STRIP_PANEL + caption)), BACKGROUND)
    draw = ImageDraw.Draw(strip)
    draw.text((16, 14), "EDU-450 arm lights, simulated flight. Dot = usual colour, ring = what it flashes or blinks "
              f"to (last {STRIP_WINDOW_S:.0f} s of each step, decoded from the firmware's bitstream)",
              fill=TEXT, font=font(17, bold=True))
    ends = [step["start_s"] for step in steps[1:]] + [timeline.duration_s]
    for number, (step, end) in enumerate(zip(steps, ends)):
        start = max(step["start_s"] + 0.2, end - STRIP_WINDOW_S)
        resting, flash = timeline.resting_and_flash(start, end - 0.05)
        panel = airframe.leds(base.copy(), resting, flash)
        column, row = number % STRIP_COLUMNS, number // STRIP_COLUMNS
        left, top = column * STRIP_PANEL, 50 + row * (STRIP_PANEL + caption)
        strip.paste(panel, (left, top))
        status = timeline.status_at(end - 0.1)
        draw.text((left + 12, top + STRIP_PANEL + 4), f"{number + 1}. {step['label']}"[:46], fill=TEXT,
                  font=font(14, bold=True))
        draw.rectangle([left + 12, top + STRIP_PANEL + 28, left + 24, top + STRIP_PANEL + 40],
                       fill=STATUS_COLOURS[status])
        draw.text((left + 32, top + STRIP_PANEL + 25), f"Pi: {status.replace('_', ' ').lower()}", fill=DIM_TEXT,
                  font=font(13))
    strip.save(path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Render the simulated flight's lights on the EDU-450 top view.")
    parser.add_argument("--timeline", type=Path, default=RENDERS / "lights_sim_timeline")
    parser.add_argument("--output", type=Path, default=RENDERS / "lights_sim_edu450")
    parser.add_argument("--strip-only", action="store_true")
    args = parser.parse_args()

    topview = json.loads(TOPVIEW.read_text())
    timeline = Timeline(args.timeline.with_suffix(".csv"), args.timeline.with_suffix(".json"))
    render_strip(topview, timeline, Path(f"{args.output}_strip.png"))
    print(f"{args.output}_strip.png")
    if not args.strip_only:
        render_gif(topview, timeline, args.output.with_suffix(".gif"))
        print(args.output.with_suffix(".gif"))


if __name__ == "__main__":
    main()
