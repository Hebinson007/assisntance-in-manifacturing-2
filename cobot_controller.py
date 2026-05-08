"""
cobot_controller.py
-------------------
Communicates with UR10 cobot over TCP/IP (port 30002).
Sends URScript commands directly as plain text strings.
Robotiq 2F-85 gripper is controlled via URCap socket (port 63352).
"""

import socket
import time
import logging

logging.basicConfig(level=logging.INFO, format="[COBOT] %(message)s")

# ──────────────────────────────────────────────
# CONFIGURATION — update IP to match your robot
# ──────────────────────────────────────────────
ROBOT_IP   = "192.168.1.15"   # ← change to your UR10 IP
ROBOT_PORT = 30001             # UR primary interface (URScript)
GRIPPER_PORT = 63352           # Robotiq URCap socket server

# ──────────────────────────────────────────────
# WAYPOINTS  (joint angles in RADIANS)
# How to fill these in:
#   1. Move cobot to position using teach pendant
#   2. Read joint values from pendant → "Joint" tab
#   3. Convert degrees → radians: rad = deg * pi/180
#   4. Paste values below as [j1, j2, j3, j4, j5, j6]
# ──────────────────────────────────────────────
WAYPOINTS = {
    "home": [-1.058956, -1.656098, -1.680356, 0.15025, 1.024833, 0.140834],
    "part_1_pick": [-1.11023, -2.216426, -1.575199, -0.924383, 1.589099, 0.4141],
    "part_2_pick": [-1.159532, -2.340961, -1.349189, -0.985763, 1.591813, 0.408417],
    "part_3_pick": [-1.206613, -2.292242, -1.490112, -0.934862, 1.587519, 0.337743],
    "part_4_pick": [-1.069624, -2.332969, -1.434602, -0.916042, 1.561669, 0.5055],
    "inspect_pose": [-1.432688, -1.668678, -1.703482, -1.329864, 0.846271, 1.469394],
    "box_slot_1": [-1.381062, -2.113956, -1.693229, -0.90237, 1.570406, 0.186714],
    "box_slot_2": [-1.48578, -2.231801, -1.425221, -1.065199, 1.537562, 0.059027],
    "box_slot_3": [-1.395973, -2.245907, -1.389809, -1.102332, 1.561009, 0.159024],
    "box_slot_4": [-1.48382, -2.156347, -1.626971, -0.967348, 1.5041, 0.077176],
    "box_pick": [-1.40531, -2.067878, -1.461268, -1.191433, 1.5417, 0.181892],
    "ok_drop": [-1.40531, -2.067878, -1.461268, -1.191433, 1.5417, 0.181892],
    "nok_drop": [-1.40531, -2.067878, -1.461268, -1.191433, 1.5417, 0.181892],
    "box_ok_drop": [-0.771223, -1.400149, -2.299593, -1.034957, 1.498219, 0.703797],


    # Safe home position (cobot rests here between cycles)
    "home": [-1.058956, -1.656098, -1.680356, 0.15025, 1.024833, 0.140834],
}

MOVE_SPEED = 0.5   # m/s  (linear speed)
MOVE_ACCEL = 0.3   # m/s²


class CobotController:
    def __init__(self):
        self.robot_sock   = None
        self.gripper_sock = None

    # ──────────────── Connection ────────────────

    def connect(self):
        logging.info(f"Connecting to UR10 at {ROBOT_IP}:{ROBOT_PORT} ...")
        self.robot_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.robot_sock.connect((ROBOT_IP, ROBOT_PORT))
        self.robot_sock.settimeout(5.0)
        logging.info("Robot connected.")

        logging.info(f"Connecting to Robotiq gripper at {ROBOT_IP}:{GRIPPER_PORT} ...")
        self.gripper_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.gripper_sock.connect((ROBOT_IP, GRIPPER_PORT))
        self.gripper_sock.settimeout(5.0)
        logging.info("Gripper connected.")
        self._gripper_activate()

    def disconnect(self):
        if self.robot_sock:
            self.robot_sock.close()
        if self.gripper_sock:
            self.gripper_sock.close()
        logging.info("Disconnected.")

    # ──────────────── URScript sender ────────────────

    def _send_script(self, script: str):
        """Send a URScript program to the robot."""
        if not script.endswith("\n"):
            script += "\n"
        logging.info(f"Sending script:\n{script.strip()}")
        self.robot_sock.sendall(script.encode("utf-8"))
        time.sleep(0.1)

    def _movej(self, joints: list, speed=MOVE_SPEED, accel=MOVE_ACCEL, wait=True):
        """Move to joint angles (radians). Blocks until done if wait=True."""
        j = ", ".join(str(round(v, 6)) for v in joints)
        script = f"movej([{j}], a={accel}, v={speed})\n"
        self._send_script(script)
        if wait:
            time.sleep(0.5)
            self._wait_for_move_done()

    def _estimate_move_time(self, joints, base=3.0):
        return base

    def _wait_for_move_done(self, timeout=15.0, base=3.0):
        """
        Poll robot every 0.2s until it stops moving.
        Checks joint velocity via port 30003.
        """
        import struct
        start = time.time()
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(2.0)
            sock.connect((ROBOT_IP, 30003))
            while time.time() - start < timeout:
                try:
                    data = sock.recv(1116)
                    if len(data) >= 300:
                        # Joint velocities at offset 300 (6 doubles)
                        velocities = [
                            abs(struct.unpack_from("!d", data, 300 + i*8)[0])
                            for i in range(6)
                        ]
                        if max(velocities) < 0.01:  # robot stopped
                            break
                except:
                    pass
                time.sleep(0.2)
            sock.close()
        except:
            time.sleep(base)  # fallback to fixed wait

    # ──────────────── Gripper (Robotiq 2F-85) ────────────────

    def _gripper_send(self, cmd: str):
        self.gripper_sock.sendall((cmd + "\n").encode())
        time.sleep(0.1)

    def _gripper_activate(self):
        logging.info("Activating Robotiq gripper...")
        self._gripper_send("SET ACT 1")
        time.sleep(1.5)
        self._gripper_send("SET GTO 1")
        time.sleep(0.5)
        logging.info("Gripper ready.")

    def gripper_open(self):
        """Fully open gripper."""
        self._gripper_send("SET POS 0")
        time.sleep(1.0)
        print("gripper_open")

    def gripper_close(self):
        """Close gripper to grasp a part (position 200 = ~half close, adjust as needed)."""
        self._gripper_send("SET POS 100")
        time.sleep(1.0)
        print("griper_close")

    def gripper_close_box(self):
        """Wider grip for picking the assembled box."""
        self._gripper_send("SET POS 50")
        time.sleep(1.0)
        print("griper_close_box")

    # ──────────────── High-level cobot actions ────────────────

    def go_home(self):
        logging.info("Moving to home position.")
        self._movej(WAYPOINTS["home"])
    def move_to_pick_part1(self):
        logging.info("Moving to part 1 pick position.")
        self._movej(WAYPOINTS["part_1_pick"])

    def move_to_ok_drop(self):
        logging.info("Moving to OK drop position.")
        self._movej(WAYPOINTS["ok_drop"])
        self.gripper_open()
        time.sleep(0.3)

    def move_to_nok_drop(self):
        logging.info("Moving to NOK drop position.")
        self._movej(WAYPOINTS["nok_drop"])
        self.gripper_open()
        time.sleep(0.3)
    def pick_part(self, part_index: int):
        """
        Pick the part at the given slot (0-based index).
        part_index: 0, 1, 2, or 3
        If vision shuffles parts, pass the detected slot index.
        """
        key = f"part_{part_index + 1}_pick"
        logging.info(f"Picking part {part_index + 1} from waypoint '{key}'")
        self.gripper_open()
        self._movej(WAYPOINTS[key])
        self.gripper_close()
        time.sleep(0.5)

    def move_to_inspect(self):
        """Move to inspection pose in front of operator."""
        logging.info("Moving to inspection pose.")
        self._movej(WAYPOINTS["inspect_pose"])

    def place_part_in_box(self, part_index: int):
        """Place currently held part into the correct box slot."""
        key = f"box_slot_{part_index + 1}"
        logging.info(f"Placing part {part_index + 1} into box slot '{key}'")
        self._movej(WAYPOINTS[key])
        self.gripper_open()
        time.sleep(0.3)

    def pick_box(self):
        """Pick up the assembled box."""
        logging.info("Picking assembled box.")
        self.gripper_open()
        self._movej(WAYPOINTS["box_pick"])
        self.gripper_close_box()
        time.sleep(0.5)

    def deliver_box_to_ok(self):
        """Move box to OK delivery position."""
        logging.info("Delivering box to OK zone.")
        self._movej(WAYPOINTS["box_ok_drop"])
        self.gripper_open()
        time.sleep(0.3)

    def return_part_to_slot(self, part_index: int):
        """Return a rejected part back to its original pick location."""
        key = f"part_{part_index + 1}_pick"
        logging.info(f"Returning part {part_index + 1} to slot '{key}'")
        self._movej(WAYPOINTS[key])
        self.gripper_open()
        time.sleep(0.3)
