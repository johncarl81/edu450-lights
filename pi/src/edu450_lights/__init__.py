"""Drive the EDU-450 lights + power board from a companion computer.

MAVLink 2 is selected here, before anything imports pymavlink: BATTERY_STATUS's charge_state, which carries the
autopilot's battery failsafe level, is a MAVLink 2 extension field.
"""

import os

os.environ.setdefault("MAVLINK20", "1")

__version__ = "0.1.0"
