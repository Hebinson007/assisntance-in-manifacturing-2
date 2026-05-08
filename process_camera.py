"""
process_camera.py
-----------------
Reads the cobot-mounted process camera.
Detects the 4 sub-parts and their positions using YOLOv8.
Falls back to ArUco marker detection if YOLO model is not available.

Install:
    pip install ultralytics opencv-python numpy
"""

import cv2
import numpy as np
import logging
import time

logging.basicConfig(level=logging.INFO, format="[PROCESS CAM] %(message)s")

# ──────────────────────────────────────────────
# CONFIGURATION
# ──────────────────────────────────────────────
CAMERA_INDEX   = 1            # Change to your cobot camera index (0 = laptop, 1 = external)
USE_YOLO       = False        # Set True once you have a trained YOLO model
YOLO_MODEL_PATH = "parts_model.pt"  # Path to your trained YOLOv8 model

# ArUco marker IDs assigned to each part slot (used as fallback / alternative)
ARUCO_PART_IDS = {0: "part_1", 1: "part_2", 2: "part_3", 3: "part_4"}

# Part class names (must match your YOLO training labels)
PART_CLASS_NAMES = ["part_1", "part_2", "part_3", "part_4"]


class ProcessCamera:
    def __init__(self):
        self.cap    = None
        self.model  = None
        self.aruco_detector = None
        self._detected_parts = {}   # {part_name: (cx, cy, slot_index)}

    def start(self):
        self.cap = cv2.VideoCapture(CAMERA_INDEX)
        if not self.cap.isOpened():
            raise RuntimeError(f"Cannot open process camera at index {CAMERA_INDEX}")
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH,  1280)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        logging.info("Process camera opened.")

        if USE_YOLO:
            from ultralytics import YOLO
            self.model = YOLO(YOLO_MODEL_PATH)
            logging.info("YOLOv8 model loaded.")
        else:
            # ArUco fallback
            aruco_dict   = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
            aruco_params = cv2.aruco.DetectorParameters()
            self.aruco_detector = cv2.aruco.ArucoDetector(aruco_dict, aruco_params)
            logging.info("ArUco detector initialised (YOLO disabled).")

    def stop(self):
        if self.cap:
            self.cap.release()
        logging.info("Process camera stopped.")

    # ──────────────── Frame capture ────────────────

    def _get_frame(self):
        ret, frame = self.cap.read()
        if not ret:
            logging.warning("Failed to read frame from process camera.")
            return None
        return frame

    # ──────────────── Detection ────────────────

    def detect_parts(self) -> dict:
        """
        Returns a dict mapping part name → slot index (0-based).
        e.g. {"part_1": 2, "part_2": 0, "part_3": 3, "part_4": 1}
        This handles shuffled positions — the cobot picks based on slot.
        """
        frame = self._get_frame()
        if frame is None:
            return {}

        if USE_YOLO:
            return self._detect_yolo(frame)
        else:
            return self._detect_aruco(frame)

    def _detect_yolo(self, frame) -> dict:
        results = self.model(frame, conf=0.5, verbose=False)
        detections = {}
        boxes_by_x = []

        for result in results:
            for box in result.boxes:
                cls_id = int(box.cls[0])
                name   = PART_CLASS_NAMES[cls_id] if cls_id < len(PART_CLASS_NAMES) else f"unknown_{cls_id}"
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                cx = (x1 + x2) / 2
                cy = (y1 + y2) / 2
                boxes_by_x.append((cx, name))

        # Sort left→right to assign slot indices 0,1,2,3
        boxes_by_x.sort(key=lambda t: t[0])
        for slot_index, (cx, name) in enumerate(boxes_by_x):
            detections[name] = slot_index

        logging.info(f"YOLO detected: {detections}")
        return detections

    def _detect_aruco(self, frame) -> dict:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        corners, ids, _ = self.aruco_detector.detectMarkers(gray)
        detections = {}

        if ids is None:
            logging.info("No ArUco markers detected.")
            return detections

        # Build list of (cx, marker_id) to sort by x-position → slot index
        markers_by_x = []
        for i, marker_id in enumerate(ids.flatten()):
            c = corners[i][0]
            cx = int(c[:, 0].mean())
            cy = int(c[:, 1].mean())
            markers_by_x.append((cx, marker_id))

        markers_by_x.sort(key=lambda t: t[0])
        for slot_index, (cx, marker_id) in enumerate(markers_by_x):
            part_name = ARUCO_PART_IDS.get(marker_id, f"unknown_{marker_id}")
            detections[part_name] = slot_index

        logging.info(f"ArUco detected: {detections}")
        return detections

    # ──────────────── Verification before pick ────────────────

    def verify_part_present(self, part_name: str, expected_slot: int, retries: int = 3) -> bool:
        """
        Re-scans to verify a specific part is still in the expected slot
        before the cobot attempts to pick it.
        """
        for attempt in range(retries):
            detections = self.detect_parts()
            if detections.get(part_name) == expected_slot:
                logging.info(f"Part '{part_name}' confirmed at slot {expected_slot}.")
                return True
            logging.warning(f"Attempt {attempt+1}: '{part_name}' not confirmed at slot {expected_slot}.")
            time.sleep(0.5)
        logging.error(f"Could not verify '{part_name}' at slot {expected_slot} after {retries} attempts.")
        return False

    # ──────────────── Live preview (for debugging) ────────────────

    def show_preview(self):
        """Opens a window showing the camera feed with detections. Press Q to quit."""
        logging.info("Starting preview. Press Q to quit.")
        while True:
            frame = self._get_frame()
            if frame is None:
                break
            detections = self.detect_parts()
            for part, slot in detections.items():
                cv2.putText(frame, f"{part}→slot{slot}", (20, 40 + slot * 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
            cv2.imshow("Process Camera", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
        cv2.destroyAllWindows()
