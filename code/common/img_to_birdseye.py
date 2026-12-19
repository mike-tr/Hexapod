import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2, glob, json
import numpy as np
import math
from common.vector import Vec3
from common.paths import IMAGES
from common.camera_config import CameraProfile, load_profile, load_extrinsics, Extrinsics, EXTRINSICS
from common.paths import IMAGES
from PIL import Image


np.set_printoptions(suppress=True)
# d = np.load(CALIB / "camera_calib.npz")


def _cam_from_body(tilt_deg: float, R0) -> np.ndarray:
    th = np.radians(tilt_deg)
    c, s = np.cos(th), np.sin(th)
    Rx = np.array([[1., 0., 0.],
                [0.,  c, -s],
                [0.,  s,  c]])
    R = Rx @ R0
    assert np.isclose(np.linalg.det(R), 1.0)    # rotation, not a reflection
    return R

class IMGtoBirdseye:
    def __init__(self, profile : CameraProfile, extrinsics : Extrinsics):
        self.profile = profile
        self.K = profile.intrinsics.K
        self.EXTRINSICS = extrinsics
        self.R0 = np.array([[1., 0., 0.],      # cam +x (right)   = body +x
               [0., 0., -1.],     # cam +y (down)    = body -z
               [0., 1., 0.]])     # cam +z (forward) = body +y
        self.R = _cam_from_body(self.EXTRINSICS.tilt_deg, self.R0)
        self.camera_in_robot_local = Vec3(0, self.EXTRINSICS.forward_mm, self.EXTRINSICS.height_mm)
        self.K_inv = np.linalg.inv(self.K)
        self.R_inv = np.linalg.inv(self.R)
        self.masks = []
        self.views = []

    def get_last(self) -> tuple[np.ndarray, np.ndarray]:
        return self.views[-1], self.masks[-1]

    def robot_local_to_camera_local(self, pos : Vec3) -> Vec3:
            camera_frame_pos = Vec3(*pos) - self.camera_in_robot_local
            return (self.R @ camera_frame_pos)

    def robot_local_to_pixel(self, pos : Vec3) -> (float | float):
        camera_frame_pos = Vec3(*pos) - self.camera_in_robot_local

        uvw = (self.K @ self.R @ camera_frame_pos)
        return (uvw / uvw[2])[:-1]

    def pixel_to_local_direction(self, u, v):
        pixel = Vec3(u, v, 1)
        dir = (self.R_inv @ self.K_inv @ pixel)
        return dir

    def pixel_to_local_robot(self, u, v, dist):
        return self.pixel_to_local_direction(u, v) * dist + self.camera_in_robot_local

    def pixel_to_floor(self, u, v, threshold = 0.1):
        # Given a pixel we give the estimated position of the floor in the direction of the given pixel.
        # If the pixel looks above the horizon or close to it so it will be very noise we return None.
        # thershold define which magnitude is enough to be considered looking down.
        # Note 1: that at dir[2] = 0, that means the given pixel is exactly on the horizon.
        # Note 2: at values close to 0, the image will apear very streched out.
        dir = self.pixel_to_local_direction(u, v)
        #print("dir", dir)
        if(dir[2] > -threshold):
            return None
        scale = (self.EXTRINSICS.height_mm / dir[2])
        return self.camera_in_robot_local - dir * scale

    def add(self, img : np.ndarray, savename : str = None, xpad_percent : float = 0.1):
        # First we grab the position in robot local space, of the floor in the bottom corner of the image.
        # we assume that the bottom of the image sees the floor.
        if(xpad_percent > 0.5):
            raise ValueError("Maximum pad is 0.5!")

        corners : list[Vec3] = []
        shape = self.profile.capture.size

        masked_img = img.copy()
        xpad = math.ceil(masked_img.shape[1] * xpad_percent)
        if xpad > 0:
            masked_img[:, :xpad] = 0
            masked_img[:, -xpad:] = 0

        corners.append(self.pixel_to_floor(0, shape[1]))
        corners.append(self.pixel_to_floor(shape[0], shape[1]))

        # Part of the image might be above the horizon so not every coordinate on the image has a floor position in that direction.
        # We first find the highest pixel on the image that has meaningfull floor coordinates.
        upper = 0
        for i in range(shape[1]):
            current = self.pixel_to_floor(shape[0]/2, i)
            if(current != None):
                floor = current
                upper = i
                break
        # print("calculated dimentions")
        # print(i, floor, floor.length())
        corners.append(self.pixel_to_floor(shape[0], upper))
        corners.append(self.pixel_to_floor(0, upper))
        # print(upper, "\n", corners)
        # Given the upper most pixel that still meaningfully looks at the ground.
        # Corners therefore give us the position on the floor in robot local position in mm, so (100, 100, -50) is 100mm to the right 100mm forward and 50mm downwards. 

        # We create a new picture where each pixel is 1mm squared, so the last 2 corners are the further apart in the world, thus give us the width.
        # 2 and 0 are the top bottom positions.
        width = math.ceil(np.abs(corners[2].x - corners[3].x))
        height = math.ceil(np.abs(corners[0].y - corners[2].y))
        minx = min(corners[2].x, corners[3].x)
        miny = min(corners[0].y, corners[2].y)
        # We extract the minimum x and y position for
        #print("birdseye size:", (width, height))

        # Create coordinate grids with Y flipped so row 0 is furthest forward.
        xs = np.arange(width) + minx
        ys = miny + (height - 1 - np.arange(height))
        grid_x, grid_y = np.meshgrid(xs, ys)
        # Creates a 2d grid for vectorization. (i.e. all possible x,y image coordinates)

        # Project all floor points (grid_x, grid_y, 0) to camera pixels (u, v) at once
        cam_pos = np.array([0.0, self.EXTRINSICS.forward_mm, self.EXTRINSICS.height_mm])
        world_pts = np.stack([grid_x, grid_y, np.zeros_like(grid_x)], axis=-1) - cam_pos
        # np.stack([grid_x, grid_y, np.zeros_like(grid_x)], axis=-1) is all the 3d floor points in robot local space that are to be visable on our new image.
        # (Note) in the end we will only get a cone view shape as a lot of them are not visable by the camera.

        uvw = world_pts @ (self.K @ self.R).T
        # uvw is (H, W, 3) matrix. where each elemnt at h,w is a mapping to the original image u', v', w'. But we need to fist divide by w' as it suppose to be 1.
        map_u = (uvw[..., 0] / uvw[..., 2]).astype(np.float32)
        map_v = (uvw[..., 1] / uvw[..., 2]).astype(np.float32)

        # Interpolate and convert BGR -> RGB
        birdseye_bgr = cv2.remap(masked_img, map_u, map_v, interpolation=cv2.INTER_LINEAR)

        # Generate a mask, of non edge pixel that should be later used for feature detections.
        # without it, feature detection thinks some edge pixels are features.
        h_src, w_src = masked_img.shape[:2]
        left_bound = xpad if (xpad > 0 and 2 * xpad < w_src) else 0
        right_bound = (w_src - xpad) if (xpad > 0 and 2 * xpad < w_src) else w_src

        print(uvw.shape, map_u.shape, map_v.shape)
        in_cone = (
            (uvw[..., 2] > 0)
            & (map_u >= left_bound)
            & (map_u < right_bound)
            & (map_v >= 0)
            & (map_v < h_src)
        )

        birdseye_mask = np.where(in_cone, 255, 0).astype(np.uint8)

        kernel = np.ones((15, 15), np.uint8)
        bev_safe_mask = cv2.erode(birdseye_mask, kernel, iterations=1)

        if savename != None:
            Image.fromarray(birdseye_bgr[:, :, ::-1]).save(IMAGES / savename)
            Image.fromarray(bev_safe_mask).save(IMAGES / f"mask_{savename}")

        self.masks.append(bev_safe_mask)
        self.views.append(birdseye_bgr)

        



def main():
    # 1. Load BEV images as grayscale (8-bit uint8)
    name = "birdseyetest_03.jpg"

    img = cv2.imread(IMAGES / name)
    profile = load_profile("stream")
    test = IMGtoBirdseye(profile=profile, extrinsics=EXTRINSICS)

    test.add(img, savename= "birdeseye" + name)

if __name__ == "__main__":
    main()




# x = 1350
# y = 100
# dist = 50
# pos = pixel_to_local_robot(x, y, dist)
# print(Vec3(x,y,dist), pos)

# scale = 0.2
# dirvec = pixel_to_direction(x, y) * 0.2 + (0, self.EXTRINSICS.forward_mm, self.EXTRINSICS.height_mm)
# print("scaled by 0.2", dirvec)


# print(pixel_to_local_robot(x,y, 1))
# print(pixel_to_local_robot(x,y, 10))
# print(pixel_to_local_robot(x,y, 20))

# print("recoved pixel", robot_position_to_pixel(dirvec))
# ##############

# print(pixel_to_floor(x,y))

# corners : list[Vec3] = []
# shape = profile.capture.size
# corners.append(pixel_to_floor(0, shape[1]))
# corners.append(pixel_to_floor(shape[0], shape[1]))

# # upper = shape[1]
# # floor = pixel_to_floor(shape[0]/2, upper)
# # while floor != None:
# #     upper = np.ceil(upper / 2)
# #     floor = pixel_to_floor(shape[0]/2, upper)
# #     print(upper, floor)
# # upper *= 2
# # print("calculated dimentions")
# # # corners.append(pixel_to_floor(shape[0], upper))
# # # corners.append(pixel_to_floor(0, upper))
# # print(upper)
# # # print(corners[3].length())

# upper = 0
# for i in range(shape[1]):
#     current = pixel_to_floor(shape[0]/2, i)
#     if(current != None):
#         floor = current
#         upper = i
#         break
# print("calculated dimentions")
# print(i, floor, floor.length())
# corners.append(pixel_to_floor(shape[0], upper))
# corners.append(pixel_to_floor(0, upper))
# print(upper, "\n", corners)

# width = math.ceil(np.abs(corners[2].x - corners[3].x))
# height = math.ceil(np.abs(corners[0].y - corners[2].y))
# minx = min(corners[2].x, corners[3].x)
# miny = min(corners[0].y, corners[2].y)
# print("birdseye size:", (width, height))

# # Create coordinate grids with Y flipped so row 0 is furthest forward
# xs = np.arange(width) + minx
# ys = miny + (height - 1 - np.arange(height))
# grid_x, grid_y = np.meshgrid(xs, ys)

# # Project all floor points (grid_x, grid_y, 0) to camera pixels (u, v) at once
# cam_pos = np.array([0.0, self.EXTRINSICS.forward_mm, self.EXTRINSICS.height_mm])
# world_pts = np.stack([grid_x, grid_y, np.zeros_like(grid_x)], axis=-1) - cam_pos

# uvw = world_pts @ (K @ _cam_from_body(TEST_TILT)).T
# map_u = (uvw[..., 0] / uvw[..., 2]).astype(np.float32)
# map_v = (uvw[..., 1] / uvw[..., 2]).astype(np.float32)

# # Interpolate and convert BGR -> RGB
# birdseye_bgr = cv2.remap(img, map_u, map_v, interpolation=cv2.INTER_LINEAR)
# Image.fromarray(birdseye_bgr[:, :, ::-1]).save(IMAGES / "output2.png")


# # print(robot_position_to_pixel(Vec3(0, self.EXTRINSICS.forward_mm + 30, 41.51)))
# # print(tilted)
# # print(R @ tilted)


# # straight = (0, 1, 0)
# # rad_initial = np.atan2(straight[2], straight[1])
# # rad = self.EXTRINSICS.tilt_deg * np.pi / 180
# # dist = np.sqrt(straight[1] ** 2 + straight[2] ** 2)

# # print(rad_initial, rad)
# # tilted = (0, -dist * np.cos(rad + rad_initial), dist * np.sin(rad + rad_initial))

# # print(K @ R0 @ straight)
# # v = K @ R @ tilted
# # print(K @ R @ tilted / v[2])
