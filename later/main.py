"""
main.py
-------
Main state machine for the UR10 Human-Robot Collaboration (HRC) system.

Cycle:
  1. Process camera scans → detects position of all 4 parts (handles shuffled layouts)
  2. For each part (in order 1→4):
       a. Verify part position
       b. Cobot picks part
       c. Cobot moves to inspection pose
       d. Operator inspects → gives thumbs up (OK) or thumbs down (NG)
       e. OK → place part in box
          NG → return part, retry this part
  3. Once all 4 parts are in box:
       a. Operator gives final OK gesture to control camera
       b. Cobot picks box → delivers to OK zone
  4. Reset and repeat cycle.

Run:
    python main.py
"""

import time
import logging
import sys

from cobot_controller  import CobotController
from process_camera    import ProcessCamera
from control_camera    import ControlCamera, GESTURE_OK, GESTURE_NG, GESTURE_NONE

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [MAIN] %(message)s",
    datefmt="%H:%M:%S"
)

# ──────────────────────────────────────────────
# CONFIGURATION
# ──────────────────────────────────────────────
TOTAL_PARTS          = 4
MAX_RETRIES_PER_PART = 3      # How many times to retry a rejected part before pausing
OPERATOR_TIMEOUT     = 60.0   # Seconds to wait for operator gesture before timeout
FINAL_OK_TIMEOUT     = 120.0  # Seconds to wait for final box approval gesture


class HRCSystem:
    def __init__(self):
        self.cobot   = CobotController()
        self.proc_cam = ProcessCamera()
        self.ctrl_cam = ControlCamera()
        self.cycle_count = 0

    # ──────────────── Startup / Shutdown ────────────────

    def start(self):
        logging.info("=== Starting HRC System ===")
        self.proc_cam.start()
        self.ctrl_cam.start()
        self.cobot.connect()
        self.cobot.go_home()
        logging.info("System ready. Starting first cycle...")

    def stop(self):
        logging.info("=== Shutting down HRC System ===")
        self.cobot.go_home()
        self.cobot.disconnect()
        self.proc_cam.stop()
        self.ctrl_cam.stop()

    # ──────────────── Main run loop ────────────────

    def run(self):
        try:
            self.start()
            while True:
                self.cycle_count += 1
                logging.info(f"\n{'='*50}")
                logging.info(f"CYCLE {self.cycle_count} — Starting")
                logging.info(f"{'='*50}")
                success = self._run_cycle()
                if success:
                    logging.info(f"Cycle {self.cycle_count} COMPLETE. ✓")
                else:
                    logging.warning(f"Cycle {self.cycle_count} ended with issues. Review logs.")
                time.sleep(1.0)   # Brief pause between cycles

        except KeyboardInterrupt:
            logging.info("Interrupted by user.")
        finally:
            self.stop()

    # ──────────────── Single cycle ────────────────

    def _run_cycle(self) -> bool:
        # Step 1: Scan all part positions
        logging.info("Step 1: Scanning part positions with process camera...")
        part_positions = self._scan_parts()
        if len(part_positions) < TOTAL_PARTS:
            logging.error(f"Only detected {len(part_positions)}/{TOTAL_PARTS} parts. Aborting cycle.")
            return False
        logging.info(f"Part positions detected: {part_positions}")

        # Step 2: Process each part in order
        parts_placed = 0
        for part_number in range(1, TOTAL_PARTS + 1):
            part_name = f"part_{part_number}"
            slot_index = part_positions.get(part_name)

            if slot_index is None:
                logging.error(f"'{part_name}' not found in scan. Skipping.")
                continue

            success = self._handle_part(part_name, slot_index, part_number)
            if success:
                parts_placed += 1
            else:
                logging.error(f"Failed to place '{part_name}' after max retries.")

        if parts_placed < TOTAL_PARTS:
            logging.warning(f"Only {parts_placed}/{TOTAL_PARTS} parts placed in box.")

        # Step 3: Return home, wait for operator final OK
        self.cobot.go_home()
        logging.info("All parts placed. Waiting for operator final OK to deliver box...")
        final_gesture = self.ctrl_cam.wait_for_gesture(timeout=FINAL_OK_TIMEOUT)

        if final_gesture == GESTURE_OK:
            logging.info("Final OK received. Picking and delivering box.")
            self.cobot.pick_box()
            self.cobot.deliver_box_to_ok()
            self.cobot.go_home()
            return True
        elif final_gesture == GESTURE_NG:
            logging.warning("Operator rejected the assembled box. Pausing for manual inspection.")
            return False
        else:
            logging.warning("No final gesture received within timeout. Pausing cycle.")
            return False

    # ──────────────── Handle one part ────────────────

    def _handle_part(self, part_name: str, slot_index: int, part_number: int) -> bool:
        """
        Full pick → inspect → place (or return) flow for a single part.
        Returns True if part was successfully placed in box.
        """
        for attempt in range(1, MAX_RETRIES_PER_PART + 1):
            logging.info(f"--- {part_name} | Attempt {attempt}/{MAX_RETRIES_PER_PART} ---")

            # Verify part is still in expected position before picking
            confirmed = self.proc_cam.verify_part_present(part_name, slot_index)
            if not confirmed:
                logging.warning(f"Part '{part_name}' not confirmed at slot {slot_index}. Rescanning...")
                part_positions = self._scan_parts()
                slot_index = part_positions.get(part_name)
                if slot_index is None:
                    logging.error(f"'{part_name}' lost after rescan. Cannot pick.")
                    return False

            # Pick the part
            self.cobot.pick_part(slot_index)

            # Move to inspection position
            self.cobot.move_to_inspect()

            # Wait for operator gesture
            logging.info(f"Holding '{part_name}' for inspection. Waiting for operator...")
            gesture = self.ctrl_cam.wait_for_gesture(timeout=OPERATOR_TIMEOUT)

            if gesture == GESTURE_OK:
                logging.info(f"Operator approved '{part_name}'. Placing in box slot {part_number}.")
                self.cobot.place_part_in_box(part_number - 1)
                return True

            elif gesture == GESTURE_NG:
                logging.warning(f"Operator rejected '{part_name}'. Returning to slot {slot_index}.")
                self.cobot.return_part_to_slot(slot_index)
                self.cobot.go_home()
                time.sleep(1.0)   # Pause before retry

            else:
                logging.warning(f"Gesture timeout for '{part_name}'. Returning part and pausing.")
                self.cobot.return_part_to_slot(slot_index)
                self.cobot.go_home()
                return False

        logging.error(f"Max retries reached for '{part_name}'.")
        return False

    # ──────────────── Part scanning ────────────────

    def _scan_parts(self, retries: int = 3) -> dict:
        """
        Scans until all 4 parts are found (or retries exhausted).
        Returns dict: {part_name: slot_index}
        """
        for attempt in range(retries):
            detections = self.proc_cam.detect_parts()
            if len(detections) >= TOTAL_PARTS:
                return detections
            logging.warning(f"Scan attempt {attempt+1}: only {len(detections)} parts found. Retrying...")
            time.sleep(1.0)
        return detections   # Return whatever we have


# ──────────────── Entry point ────────────────

if __name__ == "__main__":
    system = HRCSystem()
    system.run()
