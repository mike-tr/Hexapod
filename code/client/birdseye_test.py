import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2, glob, json
import numpy as np
from common.vector import Vec3
from common.paths import IMAGES
from common.camera_config import CameraProfile, load_profile, load_extrinsics, EXTRINSICS


np.set_printoptions(suppress=True)
# d = np.load(CALIB / "camera_calib.npz")
img = cv2.imread(IMAGES / "birdseyetest_00.jpg")


R0 = np.array([[1., 0., 0.],      # cam +x (right)   = body +x
               [0., 0., -1.],     # cam +y (down)    = body -z
               [0., 1., 0.]])     # cam +z (forward) = body +y

profile = load_profile("stream")
K = profile.intrinsics.K


TEST_TILT = 30

# cv2.imshow("before", img)
# cv2.imshow("after", cv2.undistort(img, K, DIST))
# cv2.waitKey(0)

def _cam_from_body(tilt_deg: float) -> np.ndarray:
    th = np.radians(tilt_deg)
    c, s = np.cos(th), np.sin(th)
    Rx = np.array([[1., 0., 0.],
                   [0.,  c, s],
                   [0.,  -s,  c]])
    R = Rx @ R0
    assert np.isclose(np.linalg.det(R), 1.0)    # rotation, not a reflection
    return R

def robot_position_to_pixel(pos : Vec3) -> (float | float):
    camera_position = Vec3(0, EXTRINSICS.forward_mm, EXTRINSICS.height_mm)
    camera_frame_pos = Vec3(*pos) - camera_position

    print("robot pos", pos, "\ncamera unrotated", camera_frame_pos)

    #tilt = EXTRINSICS.tilt_deg
    R = _cam_from_body(TEST_TILT)

    print("local camera:", R @ camera_frame_pos)

    uvw = (K @ R @ camera_frame_pos)
    return (uvw / uvw[2])[:-1]

def pixel_to_local_robot(x,y, dist):
    K_inv = np.linalg.inv(K)
    R = _cam_from_body(TEST_TILT)
    R_inv = np.linalg.inv(R)
    pixel = Vec3(x, y, 1)
    print("pixel", pixel)
    print("local camera pos", (K_inv @ pixel) * dist)

    pos = (R_inv @ K_inv @ pixel) * dist
    print("camera unrotated", pos)
    print("redo", K @ R @ pos)

    camera_position = Vec3(0, EXTRINSICS.forward_mm, EXTRINSICS.height_mm)
    return pos + camera_position


def pixel_to_floor_position(x, y):
    # We know the height of the camera, as well as the tilt.
    # goal right now, is given a pixel coordinate, tell what will be the floor position in the world that coresponds to that.
    # should ne straight forward right? as using the triangle equation we should be able to do so.
    pass


#need to multiply by tilt.

# print("tilted", tilted)
dist = 1

camera_position = Vec3(0, 0, 1) * dist # X is right, Y is forward, Z is up.
R = _cam_from_body(TEST_TILT)
#print(R @ straight)
body_rotation = np.linalg.inv(R) @ camera_position
# tilted = R @ straight

print("########## camera to robot ###########")
print("local cam:", camera_position)
print("rotated to body frame:", body_rotation)
local_body = body_rotation + (0, EXTRINSICS.forward_mm, EXTRINSICS.height_mm)
print("local body", local_body)

R = _cam_from_body(EXTRINSICS.tilt_deg)

R2 = _cam_from_body(0)

# print("R2 @ (0, 1, 0)" ,R2 @ (0, 1, 0))
# print("R2 @ (0, x, x)",R2 @ straight)
#print(robot_position_to_pixel((0,0,0)))

print("########## Robot to pixel ###########")
print(robot_position_to_pixel(local_body))

print("########## pixel to robot ###########")
print(pixel_to_local_robot(1159.00419238, 650.00656337, dist))


##############

# print(tilted)
# print(R @ tilted)


# straight = (0, 1, 0)
# rad_initial = np.atan2(straight[2], straight[1])
# rad = EXTRINSICS.tilt_deg * np.pi / 180
# dist = np.sqrt(straight[1] ** 2 + straight[2] ** 2)

# print(rad_initial, rad)
# tilted = (0, -dist * np.cos(rad + rad_initial), dist * np.sin(rad + rad_initial))

# print(K @ R0 @ straight)
# v = K @ R @ tilted
# print(K @ R @ tilted / v[2])
