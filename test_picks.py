from cobot_controller import CobotController
import time

cobot = CobotController()
cobot.connect()

print("=== PICK TEST ===")
print("Make sure area is clear before each move!\n")

# Test each position one by one
positions = [
    ("home",         lambda: cobot.go_home()),
    ("part_1_pick",  lambda: cobot.pick_part(0)),
    ("home",         lambda: cobot.go_home()),
    ("part_2_pick",  lambda: cobot.pick_part(1)),
    ("home",         lambda: cobot.go_home()),
    ("part_3_pick",  lambda: cobot.pick_part(2)),
    ("home",         lambda: cobot.go_home()),
    ("part_4_pick",  lambda: cobot.pick_part(3)),
    ("home",         lambda: cobot.go_home()),
    ("inspect_pose", lambda: cobot.move_to_inspect()),
    ("home",         lambda: cobot.go_home()),
]

for name, action in positions:
    input(f"Press ENTER to move to '{name}' (make sure area is clear!): ")
    action()
    print(f"  ✓ Reached '{name}'\n")

cobot.disconnect()
print("Test complete!")