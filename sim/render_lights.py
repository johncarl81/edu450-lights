"""Render a lights simulator run (scenario.py) as the EDU-450 seen from above: a video and an image strip.

Every LED colour drawn comes from the decoded bitstream, not from what the Pi meant to send. Each video
frame shows the brightest colour each LED had during that frame's 40 ms, the way a camera exposure would,
so a 40 ms strobe flash is never skipped. Colours are gamma-encoded for the screen (40 % PWM looks a lot
brighter than 40 % to the eye, and the LEDs run at L 40).

  uv run --with pillow sim/render_lights.py sim/runs/flight
"""

from __future__ import annotations

import argparse
import bisect
import json
import math
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from board import read_board_log

DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[1] / "docs" / "renders"
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")

VIDEO_SIZE = (1280, 720)
VIDEO_FPS = 25
GIF_FPS = 10
GIF_SPEEDUP = 2
GIF_WIDTH = 560
STRIP_PANEL = 360
STRIP_COLUMNS = 6
STRIP_WINDOW_S = 2.0
DISPLAY_GAMMA = 1 / 2.2

ARM_ANGLES_DEG = {"FR": 45, "FL": 135, "BL": 225, "BR": 315}  # from +x, counter-clockwise; +y forward = up
LED_ALONG_ARM = (0.42, 0.74)
BACKGROUND = (16, 18, 22)
FRAME_GREY = (70, 74, 82)
TEXT = (225, 228, 232)
DIM_TEXT = (140, 146, 156)

STATUS_COLOURS = {
    "LINK_LOST": (200, 60, 200), "EMERGENCY_STOP": (230, 40, 40), "FAILSAFE": (230, 40, 40),
    "BATTERY_LOW": (240, 160, 20), "NAVIGATION_BAD": (230, 220, 40), "RETURNING": (200, 200, 200),
    "AUTONOMOUS": (90, 170, 240), "ARMED": (60, 200, 90), "READY": (40, 140, 70), "NOT_READY": (70, 90, 120),
    "SILENT": (60, 60, 60), "OFF": (35, 35, 35),
}


def font(size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    name = "DejaVuSansMono" if mono else "DejaVuSans"
    return ImageFont.truetype(str(FONT_DIR / f"{name}{'-Bold' if bold else ''}.ttf"), size)


def display(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    return tuple(int(round(255 * (channel / 255) ** DISPLAY_GAMMA)) for channel in rgb)


def brightness(rgb: tuple[int, int, int]) -> int:
    return sum(rgb)


class Run:
    """A finished scenario run: decoded frames, status LED and the Pi's decisions on one clock."""

    def __init__(self, run_dir: Path):
        self.record = json.loads((run_dir / "run.json").read_text())
        log = read_board_log(sorted(run_dir.glob("board-*.log"), key=lambda path: int(path.stem.split("-")[1])))
        self.start = self.record["start"]
        self.end = self.record["end"]
        self.frames = log.frames
        self.frame_times = [frame.time_s for frame in self.frames]
        self.status = log.status
        self.status_times = [at for at, _, _ in self.status]
        self.received = log.received
        self.received_times = [at for at, _, _, _ in self.received]
        self.steps = self.record["steps"]
        self.boots = log.boots
        self.power_cuts = [step["at"] for step in self.steps if step["event"] == "reboot"]

    def peak_leds(self, start: float, end: float) -> dict[str, list[tuple[int, int, int]]]:
        """The brightest colour of each LED over [start, end), or the last frame before it if none fell inside."""
        first = bisect.bisect_left(self.frame_times, start)
        last = bisect.bisect_left(self.frame_times, end)
        frames = self.frames[first:last] or self.frames[max(first - 1, 0):first]
        peaks = {arm: list(leds) for arm, leds in frames[0].arms.items()}
        for frame in frames[1:]:
            for arm, leds in frame.arms.items():
                peaks[arm] = [max(old, new, key=brightness) for old, new in zip(peaks[arm], leds)]
        return peaks

    def base_and_flash(self, start: float, end: float) -> dict[str, list[tuple[tuple, tuple]]]:
        """Per LED over a window: (resting colour, brightest colour it reached)."""
        first = bisect.bisect_left(self.frame_times, start)
        last = bisect.bisect_left(self.frame_times, end)
        frames = self.frames[first:last]
        summary = {}
        for arm in frames[0].arms:
            summary[arm] = []
            for index in range(len(frames[0].arms[arm])):
                seen = [frame.arms[arm][index] for frame in frames]
                brightest = max(seen, key=brightness)
                rest = [color for color in seen if brightness(color) < brightness(brightest) - 30]
                # A strobe or blink shows as its resting colour with the flash colour as the ring; a 50/50 blink
                # rests on the dimmer of its two colours.
                base = max(set(rest), key=rest.count) if rest else brightest
                summary[arm].append((base, brightest))
        return summary

    def board_status(self, when: float) -> tuple[int, int, int]:
        index = bisect.bisect_right(self.status_times, when) - 1
        return self.status[index][2] if index >= 0 else (0, 0, 0)

    def board_alive(self, when: float) -> bool:
        """Off from each power cut until the next boot record."""
        return not any(cut <= when < next((boot for boot in self.boots if boot > cut), self.end)
                       for cut in self.power_cuts)

    def current_boot(self, when: float) -> int:
        return max(0, bisect.bisect_right(self.boots, when) - 1)

    def last_line(self, when: float) -> str:
        """The last line this boot of the board received, with non-printing bytes escaped."""
        index = bisect.bisect_right(self.received_times, when) - 1
        if index < 0 or self.received[index][1] != self.current_boot(when) or not self.board_alive(when):
            return "(nothing since power-up)"
        return "".join(chr(byte) if 0x20 <= byte <= 0x7E else f"\\x{byte:02x}" for byte in self.received[index][3])

    def step_at(self, when: float) -> dict:
        current = self.steps[0]
        for step in self.steps:
            if step["at"] <= when:
                current = step
        return current

    def pi_status(self, when: float) -> str:
        silent = [step["at"] for step in self.steps if step["event"] == "pi_stop"]
        restarts = [step["at"] for step in self.steps if step["event"] == "pi_start"]
        last_start = max((at for at in restarts if at <= when), default=None)
        last_stop = max((at for at in silent if at <= when), default=None)
        if last_start is None:
            return "OFF"
        if last_stop is not None and last_stop > last_start:
            return "SILENT"
        current = "OFF"
        for changed_at, status in self.record["pi_status"]:
            if changed_at <= when:
                current = status
        return current


def draw_drone(image: Image.Image, centre: tuple[int, int], radius: int, leds: dict, status_rgb: tuple,
               flashes: dict | None = None) -> None:
    """Top view: +y (forward) up. LEDs as glowing dots; with flashes, a ring in the LED's flash colour."""
    draw = ImageDraw.Draw(image)
    cx, cy = centre
    led_radius = max(4, radius // 16)
    arm_width = max(3, radius // 22)
    glow = Image.new("RGB", image.size, (0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    for arm, angle in ARM_ANGLES_DEG.items():
        dx, dy = math.cos(math.radians(angle)), -math.sin(math.radians(angle))
        draw.line([(cx + dx * radius * 0.18, cy + dy * radius * 0.18), (cx + dx * radius, cy + dy * radius)],
                  fill=FRAME_GREY, width=arm_width)
        mx, my = cx + dx * radius, cy + dy * radius
        prop = radius * 0.34
        draw.ellipse([mx - prop, my - prop, mx + prop, my + prop], outline=(48, 52, 58), width=2)
        draw.ellipse([mx - radius * 0.07, my - radius * 0.07, mx + radius * 0.07, my + radius * 0.07],
                     fill=(55, 58, 64))
        for index, along in enumerate(LED_ALONG_ARM):
            if index < len(leds[arm]):
                x, y = cx + dx * radius * along, cy + dy * radius * along
                color = display(leds[arm][index])
                glow_draw.ellipse([x - led_radius * 3, y - led_radius * 3, x + led_radius * 3, y + led_radius * 3],
                                  fill=color)
                if flashes is not None and flashes[arm][index] != leds[arm][index]:
                    ring = display(flashes[arm][index])
                    outer = led_radius * 2.1
                    draw.ellipse([x - outer, y - outer, x + outer, y + outer], outline=ring, width=max(2, led_radius // 2))
                draw.ellipse([x - led_radius, y - led_radius, x + led_radius, y + led_radius],
                             fill=color if sum(color) else (30, 32, 36), outline=(90, 94, 100))
    body = radius * 0.2
    draw.rounded_rectangle([cx - body, cy - body * 1.2, cx + body, cy + body * 1.2], radius=body * 0.3,
                           fill=(36, 39, 45), outline=FRAME_GREY, width=2)
    draw.polygon([(cx, cy - body * 1.05), (cx - body * 0.35, cy - body * 0.6), (cx + body * 0.35, cy - body * 0.6)],
                 fill=(90, 94, 100))
    status = display(status_rgb) if sum(status_rgb) else (30, 32, 36)
    dot = max(3, radius // 30)
    glow_draw.ellipse([cx - dot * 2.5, cy + body * 0.5 - dot * 2.5, cx + dot * 2.5, cy + body * 0.5 + dot * 2.5],
                      fill=display(tuple(min(255, channel * 6) for channel in status_rgb)))
    draw.ellipse([cx - dot, cy + body * 0.5 - dot, cx + dot, cy + body * 0.5 + dot], fill=status)
    image.paste(ImageChops.add(image, glow.filter(ImageFilter.GaussianBlur(radius=led_radius * 1.6))))
    draw = ImageDraw.Draw(image)
    for arm, angle in ARM_ANGLES_DEG.items():
        dx, dy = math.cos(math.radians(angle)), -math.sin(math.radians(angle))
        draw.text((cx + dx * radius * 1.22, cy + dy * radius * 1.22), arm, fill=DIM_TEXT, anchor="mm",
                  font=font(max(12, radius // 11), bold=True))


def wrap(text: str, width: int) -> list[str]:
    return [text[index:index + width] for index in range(0, len(text), width)] or [""]


def draw_timeline(draw: ImageDraw.ImageDraw, run: Run, box: tuple[int, int, int, int], when: float) -> None:
    left, top, right, bottom = box
    span = run.end - run.start
    samples = 400
    for sample in range(samples):
        at = run.start + span * sample / samples
        x0 = left + (right - left) * sample / samples
        x1 = left + (right - left) * (sample + 1) / samples
        draw.rectangle([x0, top, x1, bottom], fill=STATUS_COLOURS[run.pi_status(at)])
    for step in run.steps:
        x = left + (right - left) * (step["at"] - run.start) / span
        draw.line([(x, top - 4), (x, bottom)], fill=(10, 10, 10), width=1)
    x = left + (right - left) * (when - run.start) / span
    draw.polygon([(x, top - 2), (x - 6, top - 12), (x + 6, top - 12)], fill=TEXT)


def video_frame(run: Run, when: float) -> Image.Image:
    image = Image.new("RGB", VIDEO_SIZE, BACKGROUND)
    leds = run.peak_leds(when - 1 / VIDEO_FPS, when)
    draw_drone(image, (370, 340), 250, leds, run.board_status(when))
    draw = ImageDraw.Draw(image)
    draw.text((370, 40), "FRONT", fill=DIM_TEXT, anchor="mm", font=font(16, bold=True))
    x = 740
    draw.text((x, 40), "EDU-450 arm lights: simulation", fill=TEXT, font=font(26, bold=True))
    draw.text((x, 76), f"t = {when - run.start:5.1f} s     scheme {run.record['scheme']}, L {run.record['brightness']}",
              fill=DIM_TEXT, font=font(17))
    step = run.step_at(when)
    draw.text((x, 120), "Scenario", fill=DIM_TEXT, font=font(15))
    draw.text((x, 140), step["label"], fill=TEXT, font=font(20, bold=True))
    status = run.pi_status(when)
    draw.text((x, 186), "Pi decides", fill=DIM_TEXT, font=font(15))
    draw.rectangle([x, 210, x + 18, 228], fill=STATUS_COLOURS[status])
    draw.text((x + 28, 207), status.replace("_", " ").lower(), fill=TEXT, font=font(20, bold=True))
    draw.text((x, 254), "Last line the board received", fill=DIM_TEXT, font=font(15))
    for row, text in enumerate(wrap(run.last_line(when), 44)[:5]):
        draw.text((x, 276 + row * 20), text, fill=(170, 210, 170), font=font(14, mono=True))
    alive = run.board_alive(when)
    draw.text((x, 392), "Board", fill=DIM_TEXT, font=font(15))
    draw.text((x, 412), "rendering" if alive else "power off", fill=TEXT if alive else (230, 90, 90),
              font=font(18, bold=True))
    draw.text((x, 440), "status LED (centre dot): blue breath = no orders yet,", fill=DIM_TEXT, font=font(13))
    draw.text((x, 458), "green blink = has orders", fill=DIM_TEXT, font=font(13))
    draw.text((x, 500), "LED colours are decoded from the firmware's clock/data", fill=DIM_TEXT, font=font(13))
    draw.text((x, 518), "bitstream, not taken from the Pi's commands.", fill=DIM_TEXT, font=font(13))
    draw_timeline(draw, run, (60, 660, 1220, 680), when)
    draw.text((60, 690), "Pi status over the run", fill=DIM_TEXT, font=font(13))
    return image


def render_video(run: Run, output_dir: Path, name: str) -> list[Path]:
    with tempfile.TemporaryDirectory(prefix="lights-render-") as frame_dir:
        frame_count = int((run.end - run.start) * VIDEO_FPS)
        for index in range(frame_count):
            video_frame(run, run.start + (index + 1) / VIDEO_FPS).save(f"{frame_dir}/frame_{index:05d}.png")
        mp4 = output_dir / f"{name}.mp4"
        gif = output_dir / f"{name}.gif"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(VIDEO_FPS), "-i",
                        f"{frame_dir}/frame_%05d.png", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
                        str(mp4)], check=True)
        gif_filter = (f"setpts=PTS/{GIF_SPEEDUP},fps={GIF_FPS},scale={GIF_WIDTH}:-1:flags=lanczos,split[a][b];"
                      "[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-vf", gif_filter, str(gif)],
                       check=True)
    return [mp4, gif]


def render_strip(run: Run, output_dir: Path, name: str) -> Path:
    """One panel per scenario step, over the last STRIP_WINDOW_S of it: each LED's usual colour as the dot,
    and the colour it flashes or blinks to as a ring."""
    ends = [step["at"] for step in run.steps[1:]] + [run.end]
    panels = list(zip(run.steps, ends))
    rows = math.ceil(len(panels) / STRIP_COLUMNS)
    caption = 64
    strip = Image.new("RGB", (STRIP_PANEL * STRIP_COLUMNS, (STRIP_PANEL + caption) * rows + 50), BACKGROUND)
    draw = ImageDraw.Draw(strip)
    draw.text((16, 14), "EDU-450 arm lights, simulated flight: dot = usual colour, ring = what it flashes or blinks to "
              f"(last {STRIP_WINDOW_S:.0f} s of each step, decoded from the firmware's bitstream)",
              fill=TEXT, font=font(17, bold=True))
    for number, (step, end) in enumerate(panels):
        column, row = number % STRIP_COLUMNS, number // STRIP_COLUMNS
        panel = Image.new("RGB", (STRIP_PANEL, STRIP_PANEL), BACKGROUND)
        window_start = max(step["at"] + 0.2, end - STRIP_WINDOW_S)
        summary = run.base_and_flash(window_start, end - 0.05)
        base = {arm: [pair[0] for pair in leds] for arm, leds in summary.items()}
        flash = {arm: [pair[1] for pair in leds] for arm, leds in summary.items()}
        draw_drone(panel, (STRIP_PANEL // 2, STRIP_PANEL // 2), int(STRIP_PANEL * 0.36), base,
                   run.board_status(end - 0.3), flash)
        left, top = column * STRIP_PANEL, 50 + row * (STRIP_PANEL + caption)
        strip.paste(panel, (left, top))
        status = run.pi_status(end - 0.1)
        draw.text((left + 12, top + STRIP_PANEL + 4), f"{number + 1}. {step['label']}"[:44], fill=TEXT,
                  font=font(14, bold=True))
        draw.rectangle([left + 12, top + STRIP_PANEL + 28, left + 24, top + STRIP_PANEL + 40],
                       fill=STATUS_COLOURS[status])
        draw.text((left + 32, top + STRIP_PANEL + 25), f"Pi: {status.replace('_', ' ').lower()}", fill=DIM_TEXT,
                  font=font(13))
    path = output_dir / f"{name}_strip.png"
    strip.save(path)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Render a lights simulator run as video and an image strip.")
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--name", default="lights_sim_flight")
    parser.add_argument("--strip-only", action="store_true")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    run = Run(args.run_dir)
    outputs = [render_strip(run, args.output_dir, args.name)]
    if not args.strip_only:
        outputs += render_video(run, args.output_dir, args.name)
    for path in outputs:
        print(path)


if __name__ == "__main__":
    main()
