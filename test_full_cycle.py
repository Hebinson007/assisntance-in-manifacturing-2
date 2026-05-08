from cobot_controller import CobotController
from control_camera import ControlCamera, GESTURE_OK, GESTURE_NG, GESTURE_STOP
import time

cobot = CobotController()
ctrl_cam = ControlCamera()

cobot.connect()
ctrl_cam.start()

print("=== FULL CYCLE TEST — PART 1 ONLY ===")
print("Control camera window will open.")
print("Gestures: Thumbs UP=OK | Thumbs DOWN=NG | 5 fingers=STOP\n")

try:
    # Step 1 — Go home
    input("Press ENTER to move to home position: ")
    cobot.go_home()
    print("  ✓ At home\n")

    # Step 2 — Pick part 1
    input("Press ENTER to pick part 1 (make sure part is in position!): ")
    cobot.pick_part(0)
    print("  ✓ Part picked\n")

    # Step 3 — Move to inspect
    input("Press ENTER to move to inspect pose: ")
    cobot.move_to_inspect()
    print("  ✓ At inspect pose — show gesture now!\n")

    # Step 4 — Wait for operator gesture
    print("Waiting for your gesture (thumbs up=OK, thumbs down=NG, 5 fingers=STOP)...")
    gesture = ctrl_cam.wait_for_gesture(
        accepted=[GESTURE_OK, GESTURE_NG, GESTURE_STOP],
        timeout=30.0
    )
    print(f"  ✓ Gesture received: {gesture}\n")

    # Step 5 — React to gesture
    if gesture == GESTURE_OK:
        print("OK received! Placing part in box...")
        cobot.place_part_in_box(0)
        print("  ✓ Part placed in box!")

    elif gesture == GESTURE_NG:
        print("NG received! Returning part to slot...")
        cobot.return_part_to_slot(0)
        print("  ✓ Part returned!")

    elif gesture == GESTURE_STOP:
        print("STOP received! Going home...")
        cobot.go_home()
        print("  ✓ Stopped safely!")

    else:
        print("No gesture received — timeout. Going home...")
        cobot.go_home()

    # Step 6 — Return home
    time.sleep(1)
    cobot.go_home()
    print("\n✓ Cycle test complete!")

except KeyboardInterrupt:
    print("\nInterrupted! Going home...")
    cobot.go_home()

finally:
    ctrl_cam.stop()
    cobot.disconnect()