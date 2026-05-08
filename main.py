"""
main.py
-------
Simplified HRC cycle:
  1. Wait for operator OK gesture → start cycle
  2. Move to part pick position → pick part
  3. Move to home
  4. Move to inspection position
  5. OK gesture → drop at OK zone → home → wait for next cycle
     NG gesture → drop at NOK zone → home → wait for next cycle
"""

import time
import logging

from cobot_controller import CobotController
from control_camera  import ControlCamera, GESTURE_OK, GESTURE_NG, GESTURE_NONE

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [MAIN] %(message)s",
    datefmt="%H:%M:%S"
)

OPERATOR_TIMEOUT = 60.0   # Seconds to wait for any gesture


class HRCSystem:
    def __init__(self):
        self.cobot    = CobotController()
        self.ctrl_cam = ControlCamera()
        self.cycle_count = 0

    # ──────────────── Startup / Shutdown ────────────────

    def start(self):
        logging.info("=== Starting HRC System ===")
        self.ctrl_cam.start()
        self.cobot.connect()
        self.cobot.go_home()
        logging.info("System ready. Waiting for operator OK to begin...")

    def stop(self):
        logging.info("=== Shutting down HRC System ===")
        self.cobot.go_home()
        self.cobot.disconnect()
        self.ctrl_cam.stop()

    # ──────────────── Main run loop ────────────────

    def run(self):
        try:
            self.start()
            while True:
                # Wait for operator OK to start the cycle
                logging.info("Waiting for OK gesture to start cycle...")
                gesture = self.ctrl_cam.wait_for_gesture(timeout=9999)  # Wait indefinitely

                if gesture == GESTURE_OK:
                    self.cycle_count += 1
                    logging.info(f"\n{'='*50}")
                    logging.info(f"CYCLE {self.cycle_count} — Starting")
                    logging.info(f"{'='*50}")
                    self._run_cycle()

        except KeyboardInterrupt:
            logging.info("Interrupted by user.")
        finally:
            self.stop()

    # ──────────────── Single cycle ────────────────

    def _run_cycle(self):
        # Step 1: Move to part 1 pick position and pick
        logging.info("Step 1: Moving to part 1 pick position...")
        self.cobot.move_to_pick_part1()
        self.cobot.pick_part(0)
        logging.info("Part 1 picked.")

        # Step 2: Return to home
        logging.info("Step 2: Returning to home position...")
        self.cobot.go_home()

        # Step 3: Move to inspection position
        logging.info("Step 3: Moving to inspection position...")
        self.cobot.move_to_inspect()

        # Step 4: Wait for operator inspection gesture
        logging.info("Waiting for operator inspection gesture (OK / NG)...")
        gesture = self.ctrl_cam.wait_for_gesture(timeout=OPERATOR_TIMEOUT)

        if gesture == GESTURE_OK:
            logging.info("OK gesture received → dropping part at OK zone.")
            self.cobot.move_to_ok_drop()
            self.cobot.gripper_open()

        elif gesture == GESTURE_NG:
            logging.info("NG gesture received → dropping part at NOK zone.")
            self.cobot.move_to_nok_drop()
            self.cobot.gripper_open()

        else:
            logging.warning("No gesture received within timeout → dropping part at NOK zone by default.")
            self.cobot.move_to_nok_drop()
            self.cobot.gripper_open()

        # Step 5: Return to home and wait for next cycle
        logging.info("Returning to home. Waiting for next OK gesture...")
        self.cobot.go_home()


# ──────────────── Entry point ────────────────

if __name__ == "__main__":
    system = HRCSystem()
    system.run()