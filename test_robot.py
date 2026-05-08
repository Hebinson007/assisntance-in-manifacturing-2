from cobot_controller import CobotController

cobot = CobotController()
cobot.connect()
print("Connected! Moving to home in 3 seconds... make sure area is clear!")
import time
time.sleep(3)
cobot.go_home()
print("Done!")
cobot.disconnect()