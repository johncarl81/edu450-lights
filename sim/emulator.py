"""Run the real RP2040 firmware (firmware.uf2) in rp2040js (../emu/run_firmware.mjs) and decode its pins.

The emulator records, at each rising edge of GP15, the four data pins; ArmDecoder turns those bits into
colours exactly as it does for the host build's PIO words. Times are simulated milliseconds since reset.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from profiled_decoder import ARMS, ArmDecoder, Rgb

FIRMWARE_DIR = Path(__file__).resolve().parent.parent / "firmware"
EMULATOR_DIR = FIRMWARE_DIR / "emu"
EMULATOR_SCRIPT = EMULATOR_DIR / "run_firmware.mjs"
FIRMWARE_UF2 = FIRMWARE_DIR / ".pio" / "build" / "lights_board" / "firmware.uf2"
EMULATOR_TIMEOUT_S = 900


def emulator_available() -> bool:
    return shutil.which("node") is not None and (EMULATOR_DIR / "node_modules" / "rp2040js").is_dir() \
        and FIRMWARE_UF2.is_file()


@dataclass
class EmulatedFrame:
    start_ms: float
    bit_ns: float
    arms: dict[str, list[Rgb]]


def run_emulator(duration_ms: int, sends: list[tuple[float, bytes]]) -> dict:
    """sends: (at_ms, line without newline). Returns the emulator's output, frames decoded."""
    script = {"duration_ms": duration_ms,
              "send": [{"at_ms": at_ms, "line": line.decode("latin-1")} for at_ms, line in sends]}
    with tempfile.TemporaryDirectory(prefix="lights-emu-") as work:
        script_path = Path(work) / "script.json"
        output_path = Path(work) / "output.json"
        script_path.write_text(json.dumps(script))
        subprocess.run(["node", str(EMULATOR_SCRIPT), str(FIRMWARE_UF2), str(script_path), str(output_path)],
                       check=True, timeout=EMULATOR_TIMEOUT_S, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        output = json.loads(output_path.read_text())
    decoders = {arm: ArmDecoder() for arm in ARMS}
    frames = []
    for frame in output["frames"]:
        for nibble in frame["nibbles"]:
            for index, arm in enumerate(ARMS):
                decoders[arm].clock_bit((nibble >> index) & 1)
        frames.append(EmulatedFrame(frame["start_ms"], frame["bit_ns"],
                                    {arm: list(decoder.leds) for arm, decoder in decoders.items()}))
    output["decoded"] = frames
    return output
