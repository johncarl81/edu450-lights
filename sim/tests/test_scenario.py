"""The full scripted flight through the lights simulator (sim/scenario.py), about
85 s in real time. Skip it with: uv run --with pytest python -m pytest -m "not slow"."""

import shutil
import tempfile
import unittest
from pathlib import Path

import pytest


from scenario import run_flight  # noqa: E402

from edu450_lights.scenes import NavScheme  # noqa: E402

if shutil.which("make") is None or shutil.which("g++") is None:
    raise unittest.SkipTest("the host build needs make and g++")


@pytest.mark.slow
class ScenarioTest(unittest.TestCase):

    def testScriptedFlight(self):
        run_dir = Path(tempfile.mkdtemp(prefix="lights-scenario-"))
        try:
            checks = run_flight(run_dir, NavScheme.FREEFLY)["checks"]
        finally:
            shutil.rmtree(run_dir)

        self.assertTrue(checks["exact"]["ok"], checks["exact"])
        failed_steps = [step for step in checks["status"]["steps"] if not step["ok"]]
        self.assertEqual(failed_steps, [])
        self.assertTrue(checks["hold"]["ok"], checks["hold"])
        self.assertTrue(checks["noise"]["ok"], checks["noise"])
        self.assertTrue(checks["reboot"]["ok"], checks["reboot"])


if __name__ == "__main__":
    unittest.main()
