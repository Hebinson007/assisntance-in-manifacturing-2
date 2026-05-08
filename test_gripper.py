from cobot_controller import CobotController
import time

cobot = CobotController()
cobot.connect()

print("=== GRIPPER TEST ===\n")

input("Press ENTER to OPEN gripper: ")
cobot.gripper_open()
print("  ✓ Gripper opened\n")

input("Press ENTER to CLOSE gripper (place a part in it first!): ")
cobot.gripper_close()
print("  ✓ Gripper closed\n")

input("Press ENTER to OPEN gripper again: ")
cobot.gripper_open()
print("  ✓ Gripper opened\n")

input("Press ENTER to test BOX grip (wider): ")
cobot.gripper_close_box()
print("  ✓ Box grip done\n")

input("Press ENTER to OPEN and finish: ")
cobot.gripper_open()

cobot.disconnect()
print("Gripper test complete!")