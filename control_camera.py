"""
control_camera.py
-----------------
Reads the laptop webcam.
Detects operator hand gestures using MediaPipe Hands.

Gestures:
  Thumbs UP          -> OK      (accept part / proceed)
  Thumbs DOWN        -> NG      (reject part)
  1 finger (index)   -> PART_1  (confirm part 1)
  2 fingers          -> PART_2  (confirm part 2)
  3 fingers          -> PART_3  (confirm part 3)
  4 fingers          -> PART_4  (confirm part 4)
  5 fingers (open)   -> STOP    (stop the entire cycle)

Install:
    pip install mediapipe==0.10.9 opencv-python
"""

import cv2
import mediapipe as mp
import threading
import logging
import time

logging.basicConfig(level=logging.INFO, format="[CONTROL CAM] %(message)s")

# ──────────────────────────────────────────────
# CONFIGURATION
# ──────────────────────────────────────────────
CAMERA_INDEX      = 0
CONFIDENCE_FRAMES = 20    # Consecutive frames needed to confirm a gesture

# Gesture constants
GESTURE_NONE   = "WAITING"
GESTURE_OK     = "OK"
GESTURE_NG     = "NG"
GESTURE_PART_1 = "PART_1"
GESTURE_PART_2 = "PART_2"
GESTURE_PART_3 = "PART_3"
GESTURE_PART_4 = "PART_4"
GESTURE_STOP   = "STOP"

# Display colors for each gesture (BGR)
GESTURE_COLORS = {
    GESTURE_OK:     (0, 220, 0),
    GESTURE_NG:     (0, 0, 220),
    GESTURE_PART_1: (255, 140, 0),
    GESTURE_PART_2: (255, 140, 0),
    GESTURE_PART_3: (255, 140, 0),
    GESTURE_PART_4: (255, 140, 0),
    GESTURE_STOP:   (0, 0, 180),
    GESTURE_NONE:   (180, 180, 180),
}

# Display hint labels
GESTURE_LABELS = {
    GESTURE_OK:     "OK  (thumbs up)",
    GESTURE_NG:     "NG  (thumbs down)",
    GESTURE_PART_1: "PART 1  (1 finger)",
    GESTURE_PART_2: "PART 2  (2 fingers)",
    GESTURE_PART_3: "PART 3  (3 fingers)",
    GESTURE_PART_4: "PART 4  (4 fingers)",
    GESTURE_STOP:   "STOP  (5 fingers)",
    GESTURE_NONE:   "WAITING...",
}


class ControlCamera:
    def __init__(self):
        self.cap      = None
        self.gesture  = GESTURE_NONE
        self._lock    = threading.Lock()
        self._running = False
        self._thread  = None

        self.mp_hands = mp.solutions.hands
        self.mp_draw  = mp.solutions.drawing_utils
        self.hands    = None

        self._pending_gesture = GESTURE_NONE
        self._pending_count   = 0
        self._display_frame   = None
        self._frame_lock      = threading.Lock()

    # ──────────────── Lifecycle ────────────────

    def start(self):
        self.cap = cv2.VideoCapture(CAMERA_INDEX)
        if not self.cap.isOpened():
            raise RuntimeError(f"Cannot open control camera at index {CAMERA_INDEX}")
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH,  640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

        self.hands = self.mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=1,
            min_detection_confidence=0.7,
            min_tracking_confidence=0.6,
        )
        cv2.namedWindow("Control Camera — Operator Gesture", cv2.WINDOW_NORMAL)
        cv2.resizeWindow("Control Camera — Operator Gesture", 640, 480)
        self._running = True
        self._thread  = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        logging.info("Control camera started.")

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=3)
        if self.cap:
            self.cap.release()
        if self.hands:
            self.hands.close()
        cv2.destroyAllWindows()
        logging.info("Control camera stopped.")

    # ──────────────── Gesture reading ────────────────

    def get_gesture(self) -> str:
        """Thread-safe read of the current confirmed gesture."""
        with self._lock:
            return self.gesture

    def wait_for_gesture(self, accepted: list = None, timeout: float = 60.0) -> str:
        """
        Blocks until operator gives a gesture from the accepted list.
        If accepted=None, accepts any gesture except WAITING.
        Returns the gesture string or GESTURE_NONE on timeout.
        """
        self.reset_gesture()
        deadline = time.time() + timeout
        logging.info(f"Waiting for gesture (accepted: {accepted or 'any'})...")
        while time.time() < deadline:
            g = self.get_gesture()
            if g != GESTURE_NONE:
                if accepted is None or g in accepted:
                    logging.info(f"Gesture received: {g}")
                    return g
            time.sleep(0.1)
        logging.warning("Gesture timeout — no response from operator.")
        return GESTURE_NONE

    def reset_gesture(self):
        """Clear current gesture so a fresh one can be detected."""
        with self._lock:
            self.gesture = GESTURE_NONE
        self._pending_gesture = GESTURE_NONE
        self._pending_count   = 0

    # ──────────────── Background loop ────────────────

    def _run_loop(self):
        while self._running:
            ret, frame = self.cap.read()
            if not ret:
                continue

            frame  = cv2.flip(frame, 1)
            rgb    = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            result = self.hands.process(rgb)

            raw_gesture  = GESTURE_NONE
            finger_count = -1

            if result.multi_hand_landmarks:
                for hand_landmarks in result.multi_hand_landmarks:
                    self.mp_draw.draw_landmarks(
                        frame, hand_landmarks, self.mp_hands.HAND_CONNECTIONS)

                    thumb_gesture = self._classify_thumb(hand_landmarks)
                    if thumb_gesture != GESTURE_NONE:
                        raw_gesture  = thumb_gesture
                        finger_count = -1
                    else:
                        finger_count = self._count_fingers(hand_landmarks)
                        raw_gesture  = self._fingers_to_gesture(finger_count)

            self._update_confirmed_gesture(raw_gesture)
            self._draw_overlay(frame, finger_count)
            with self._frame_lock:
                self._display_frame = frame

    def show(self) -> bool:
        """Call from the main thread each loop tick. Returns False when user presses Q."""
        with self._frame_lock:
            frame = self._display_frame
        if frame is not None:
            cv2.imshow("Control Camera — Operator Gesture", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            self._running = False
            return False
        return True

    # ──────────────── Thumb gesture (OK / NG) ────────────────

    def _classify_thumb(self, hand_landmarks) -> str:
        """
        Detects thumbs up or thumbs down.
        Requires all 4 fingers to be curled (closed fist with thumb out).
        Thumb tip above wrist = UP (OK), below wrist = DOWN (NG).
        """
        lm = hand_landmarks.landmark

        wrist     = lm[0]
        thumb_tip = lm[4]

        # Check all fingers (index, middle, ring, pinky) are curled
        tips = [8,  12, 16, 20]
        pips = [6,  10, 14, 18]
        fingers_curled = all(lm[t].y > lm[p].y for t, p in zip(tips, pips))

        if not fingers_curled:
            return GESTURE_NONE

        # Thumb direction
        if thumb_tip.y < wrist.y - 0.05:    # Thumb clearly above wrist
            return GESTURE_OK
        elif thumb_tip.y > wrist.y + 0.05:  # Thumb clearly below wrist
            return GESTURE_NG

        return GESTURE_NONE

    # ──────────────── Finger counting (1-5) ────────────────

    def _count_fingers(self, hand_landmarks) -> int:
        """
        Counts extended fingers (0-5).
        Tip above PIP joint = finger extended.
        Thumb uses horizontal comparison.
        """
        lm = hand_landmarks.landmark

        tips = [4,  8,  12, 16, 20]
        pips = [3,  6,  10, 14, 18]

        count = 0

        # Thumb — horizontal check
        if lm[tips[0]].x < lm[pips[0]].x:
            count += 1

        # Index, middle, ring, pinky — vertical check
        for i in range(1, 5):
            if lm[tips[i]].y < lm[pips[i]].y:
                count += 1

        return count

    def _fingers_to_gesture(self, count: int) -> str:
        mapping = {
            1: GESTURE_PART_1,
            2: GESTURE_PART_2,
            3: GESTURE_PART_3,
            4: GESTURE_PART_4,
            5: GESTURE_STOP,
        }
        return mapping.get(count, GESTURE_NONE)

    # ──────────────── Confirmation debounce ────────────────

    def _update_confirmed_gesture(self, raw: str):
        """
        Only confirm a gesture after CONFIDENCE_FRAMES consecutive
        matching frames — prevents false triggers.
        """
        if raw == self._pending_gesture and raw != GESTURE_NONE:
            self._pending_count += 1
            if self._pending_count >= CONFIDENCE_FRAMES:
                with self._lock:
                    self.gesture = raw
        else:
            self._pending_gesture = raw
            self._pending_count   = 1

    # ──────────────── Overlay UI ────────────────

    def _draw_overlay(self, frame, finger_count: int):
        confirmed = self.get_gesture()
        color     = GESTURE_COLORS.get(confirmed, (180, 180, 180))
        label     = GESTURE_LABELS.get(confirmed, confirmed)

        # Background bar
        cv2.rectangle(frame, (0, 0), (400, 50), (30, 30, 30), -1)
        cv2.putText(frame, f"Gesture: {label}", (10, 33),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)

        # Finger count indicator
        if finger_count >= 0:
            cv2.putText(frame, f"Fingers: {finger_count}", (450, 33),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 2)

        # Hint bar at bottom
        hints = "Thumbs UP=OK | Thumbs DOWN=NG | 1-4 fingers=Part | 5 fingers=STOP"
        cv2.putText(frame, hints, (5, frame.shape[0] - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (200, 200, 200), 1)

        # Confirmation progress bar (yellow bar fills as gesture is held)
        if self._pending_count > 0 and self._pending_count < CONFIDENCE_FRAMES:
            progress = int((self._pending_count / CONFIDENCE_FRAMES) * 200)
            cv2.rectangle(frame, (0, 50), (progress, 56), (0, 200, 255), -1)


# ──────────────── Standalone test ────────────────

if __name__ == "__main__":
    cam = ControlCamera()
    cam.start()
    print("\nCamera started!")
    print("Gestures:")
    print("  Thumbs UP   = OK")
    print("  Thumbs DOWN = NG")
    print("  1 finger    = PART_1")
    print("  2 fingers   = PART_2")
    print("  3 fingers   = PART_3")
    print("  4 fingers   = PART_4")
    print("  5 fingers   = STOP")
    print("\nPress Q on camera window to quit.\n")
    try:
        while cam.show():
            gesture = cam.get_gesture()
            if gesture != GESTURE_NONE:
                print(f">>> Confirmed gesture: {gesture}")
                cam.reset_gesture()
    except KeyboardInterrupt:
        pass
    finally:
        cam.stop()
