"""
teach_waypoints.py
------------------
Helper script to read current joint positions from your UR10
and print them in the correct format to paste into cobot_controller.py.

Usage:
  1. Connect your UR10 to the network
  2. Move the cobot to the desired position using the teach pendant (freedrive mode)
  3. Run:  python teach_waypoints.py
  4. Copy the printed values into WAYPOINTS in cobot_controller.py
"""

import socket
import struct
import time

ROBOT_IP = "192.168.1.15"   # your UR10 IP
RT_PORT  = 30001            # Dashboard / secondary interface — more compatible

JOINT_NAMES = ["Base", "Shoulder", "Elbow", "Wrist1", "Wrist2", "Wrist3"]


def read_joint_positions():
    """
    Try multiple packet offsets to find joint positions.
    UR firmware versions use different packet sizes:
      - Polyscope 3.x: 812 bytes,  joints at offset 252
      - Polyscope 5.x: 1116 bytes, joints at offset 252
      - Some versions send smaller packets on port 30001
    We try several offsets and pick the one that gives sane values (-2pi to 2pi).
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((ROBOT_IP, 30001))
    sock.settimeout(5.0)

    try:
        # Read enough bytes to cover all known offsets
        data = b""
        while len(data) < 1200:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
            if len(data) >= 264:
                break

        print(f"  [debug] Received {len(data)} bytes from robot.")

        # Try known offsets for joint positions
        offsets_to_try = [252, 260, 400, 444]

        for offset in offsets_to_try:
            if len(data) < offset + 48:
                continue
            joints = []
            valid = True
            for i in range(6):
                val = struct.unpack_from("!d", data, offset + i * 8)[0]
                if not (-7.0 < val < 7.0):   # outside ±2pi range = not joint angles
                    valid = False
                    break
                joints.append(round(val, 6))
            if valid and len(joints) == 6:
                print(f"  [debug] Valid joints found at offset {offset}")
                return joints

        print(f"  [debug] Could not find valid joint values. Raw bytes (252-300):")
        print(f"  {data[252:300].hex()}")
        return None

    finally:
        sock.close()


def read_joints_via_dashboard():
    """
    Alternative: use UR Dashboard Server (port 29999) to get joint positions
    via the 'robotmode' and 'programstate' commands.
    Actually use port 30001 secondary interface getActualQ command.
    """
    # Try URScript query via port 30002
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((ROBOT_IP, 30002))
    sock.settimeout(5.0)

    try:
        # Send a URScript that prints joint positions to the socket
        script = (
            "def get_pos():\n"
            "  q = get_actual_joint_positions()\n"
            "  textmsg(q[0], q[1], q[2], q[3], q[4], q[5])\n"
            "end\n"
        )
        sock.sendall(script.encode())
        time.sleep(1.0)

        # Try to read the response
        try:
            resp = sock.recv(4096)
            print(f"  [debug] Script response: {resp[:100]}")
        except:
            pass

    finally:
        sock.close()


def read_joints_simple():
    """
    Simplest method: connect to port 30003 (real-time 125Hz feed),
    read a large buffer and scan for valid joint-angle sequences.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(5.0)

    for port in [30003, 30001, 30002]:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(3.0)
            sock.connect((ROBOT_IP, port))

            data = b""
            start = time.time()
            while time.time() - start < 2.0:
                try:
                    chunk = sock.recv(4096)
                    if chunk:
                        data += chunk
                    if len(data) >= 1200:
                        break
                except socket.timeout:
                    break
            sock.close()

            print(f"  [debug] Port {port}: received {len(data)} bytes")

            # Scan every 8 bytes for a valid sequence of 6 joint angles
            for offset in range(0, len(data) - 48, 4):
                joints = []
                valid = True
                for i in range(6):
                    try:
                        val = struct.unpack_from("!d", data, offset + i * 8)[0]
                        if not (-7.0 < val < 7.0):
                            valid = False
                            break
                        joints.append(round(val, 6))
                    except struct.error:
                        valid = False
                        break
                if valid and len(joints) == 6:
                    # Extra sanity: at least one joint should be non-zero
                    if any(abs(j) > 0.001 for j in joints):
                        print(f"  [debug] Found at port {port} offset {offset}: {joints}")
                        return joints

        except Exception as e:
            print(f"  [debug] Port {port} failed: {e}")
            continue

    return None


def main():
    print(f"\nConnecting to UR10 at {ROBOT_IP}...")
    print("Move robot to desired position using FREEDRIVE on pendant,")
    print("then press ENTER to capture that position.\n")

    positions = {}
    waypoint_names = [
        "home",
        "part_1_pick", "part_2_pick", "part_3_pick", "part_4_pick",
        "inspect_pose",
        "box_slot_1", "box_slot_2", "box_slot_3", "box_slot_4",
        "box_pick", "box_ok_drop",
    ]

    for name in waypoint_names:
        input(f"  Move to '{name}' → then press ENTER: ")
        joints = read_joints_simple()
        if joints is None:
            print(f"  ✗ Failed to read position for '{name}'. Skipping.\n")
            continue
        positions[name] = joints
        print(f"  ✓ Captured: {joints}\n")
        time.sleep(0.3)

    if not positions:
        print("\n✗ No positions captured. Check robot connection and try again.")
        return

    print("\n" + "="*60)
    print("WAYPOINTS — paste this into cobot_controller.py:")
    print("="*60)
    print("WAYPOINTS = {")
    for name, joints in positions.items():
        print(f'    "{name}": {joints},')
    print("}")
    print("\nDone! Copy the WAYPOINTS block above into cobot_controller.py")


if __name__ == "__main__":
    main()
