import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2, glob, json
import numpy as np
import math
from common.vector import Vec3
from common.paths import IMAGES
from common.camera_config import CameraProfile, load_profile, load_extrinsics, EXTRINSICS
from common.paths import IMAGES
from PIL import Image


np.set_printoptions(suppress=True)
# d = np.load(CALIB / "camera_calib.npz")
img = cv2.imread(IMAGES / "birdseyetest_00.jpg")


R0 = np.array([[1., 0., 0.],      # cam +x (right)   = body +x
               [0., 0., -1.],     # cam +y (down)    = body -z
               [0., 1., 0.]])     # cam +z (forward) = body +y

profile = load_profile("stream")
K = profile.intrinsics.K


TEST_TILT = EXTRINSICS.tilt_deg

# cv2.imshow("before", img)
# cv2.imshow("after", cv2.undistort(img, K, DIST))
# cv2.waitKey(0)

def _cam_from_body(tilt_deg: float) -> np.ndarray:
    th = np.radians(tilt_deg)
    c, s = np.cos(th), np.sin(th)
    Rx = np.array([[1., 0., 0.],
                   [0.,  c, -s],
                   [0.,  s,  c]])
    R = Rx @ R0
    assert np.isclose(np.linalg.det(R), 1.0)    # rotation, not a reflection
    return R

def robot_position_to_pixel(pos : Vec3) -> (float | float):
    camera_position = Vec3(0, EXTRINSICS.forward_mm, EXTRINSICS.height_mm)
    camera_frame_pos = Vec3(*pos) - camera_position

    #print("robot pos", pos, "\ncamera unrotated", camera_frame_pos)

    #tilt = EXTRINSICS.tilt_deg
    R = _cam_from_body(TEST_TILT)

    #print("local camera:", R @ camera_frame_pos)

    uvw = (K @ R @ camera_frame_pos)
    return (uvw / uvw[2])[:-1]

def pixel_to_direction(u, v):
    K_inv = np.linalg.inv(K)
    R = _cam_from_body(TEST_TILT)
    R_inv = np.linalg.inv(R)
    pixel = Vec3(u, v, 1)
    dir = (R_inv @ K_inv @ pixel)
    return dir


def pixel_to_local_robot(u, v, dist):
    camera_position = Vec3(0, EXTRINSICS.forward_mm, EXTRINSICS.height_mm)
    return pixel_to_direction(u, v) * dist + camera_position

def pixel_to_floor(u, v):
    # We know the height of the camera, as well as the tilt.
    # goal right now, is given a pixel coordinate, tell what will be the floor position in the world that coresponds to that.
    # should ne straight forward right? as using the triangle equation we should be able to do so.
    dir = pixel_to_direction(u, v)
    #print("dir", dir)
    if(dir[2] > -0.05):
        return None
    scale = (EXTRINSICS.height_mm / dir[2])
    camera_position = Vec3(0, EXTRINSICS.forward_mm, EXTRINSICS.height_mm)
    return camera_position - dir * scale
    
    


#need to multiply by tilt.

# print("tilted", tilted)


# print("R2 @ (0, 1, 0)" ,R2 @ (0, 1, 0))
# print("R2 @ (0, x, x)",R2 @ straight)
#print(robot_position_to_pixel((0,0,0)))




x = 1350
y = 100
dist = 50
pos = pixel_to_local_robot(x, y, dist)
print(Vec3(x,y,dist), pos)

scale = 0.2
dirvec = pixel_to_direction(x, y) * 0.2 + (0, EXTRINSICS.forward_mm, EXTRINSICS.height_mm)
print("scaled by 0.2", dirvec)


print(pixel_to_local_robot(x,y, 1))
print(pixel_to_local_robot(x,y, 10))
print(pixel_to_local_robot(x,y, 20))

print("recoved pixel", robot_position_to_pixel(dirvec))
##############

print(pixel_to_floor(x,y))

corners : list[Vec3] = []
shape = profile.capture.size
corners.append(pixel_to_floor(0, shape[1]))
corners.append(pixel_to_floor(shape[0], shape[1]))

# upper = shape[1]
# floor = pixel_to_floor(shape[0]/2, upper)
# while floor != None:
#     upper = np.ceil(upper / 2)
#     floor = pixel_to_floor(shape[0]/2, upper)
#     print(upper, floor)
# upper *= 2
# print("calculated dimentions")
# # corners.append(pixel_to_floor(shape[0], upper))
# # corners.append(pixel_to_floor(0, upper))
# print(upper)
# # print(corners[3].length())

upper = 0
for i in range(shape[1]):
    current = pixel_to_floor(shape[0]/2, i)
    if(current != None):
        floor = current
        upper = i
        break
print("calculated dimentions")
print(i, floor, floor.length())
corners.append(pixel_to_floor(shape[0], upper))
corners.append(pixel_to_floor(0, upper))
print(upper, "\n", corners)

width = math.ceil(np.abs(corners[2].x - corners[3].x))
height = math.ceil(np.abs(corners[0].y - corners[2].y))
minx = min(corners[2].x, corners[3].x)
miny = min(corners[0].y, corners[2].y)
print("birdseye size:", (width, height))

def interpolate_pixel_from_position(pos: Vec3, img: np.ndarray, shape: tuple[int, int]):
    u, v = robot_position_to_pixel(pos)
    if u < 0 or v < 0 or u >= shape[0] - 1 or v >= shape[1] - 1:
        return [0, 0 ,0]
    mu = math.floor(u)
    mv = math.floor(v)
    ru = u - mu
    rv = v - mv

    # Remember: img is indexed as [row/v, col/u]
    top_left     = img[mv, mu].astype(np.float32)
    top_right    = img[mv, mu + 1].astype(np.float32)
    bottom_left  = img[mv + 1, mu].astype(np.float32)
    bottom_right = img[mv + 1, mu + 1].astype(np.float32)

    top    = top_left * (1 - ru) + top_right * ru
    bottom = bottom_left * (1 - ru) + bottom_right * ru
    return (top * (1 - rv) + bottom * rv).astype(np.uint8)
    


print(interpolate_pixel_from_position(pos, img, shape))

array = np.zeros((height, width, 3), dtype=np.uint8)
for u in range(width):
    for v in range(height):
        x = u + minx
        y = miny + (height - 1 - v)
        pixel = interpolate_pixel_from_position(Vec3(x, y, 0), img, shape)
        array[v][u] = pixel

# Convert to a PIL Image and save
img_birdseye = Image.fromarray(array[:, :, ::-1])
img_birdseye.save(IMAGES / "output.png")


# print(robot_position_to_pixel(Vec3(0, EXTRINSICS.forward_mm + 30, 41.51)))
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
