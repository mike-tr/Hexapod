import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np
from common.paths import IMAGES

np.set_printoptions(suppress=True)

def to_3x3(m2x3: np.ndarray) -> np.ndarray:
    return np.vstack([np.asarray(m2x3, dtype=np.float64), [0.0, 0.0, 1.0]])

def blend(img1 : np.ndarray, img2 : np.ndarray):
    a = img1.astype(np.float32)
    b = img2.astype(np.float32)

    norm_a = np.abs(a)
    norm_b = np.abs(b)

    eps = 1e-6
    denom = a + b + eps
    blended = (a * norm_a + b * norm_b) / denom

    both_empty = (norm_a + norm_b) <= eps
    blended = np.where(both_empty, 0.0, blended)

    return np.clip(blended, 0, 255).astype(img1.dtype)

class BirdseyeCombine:
    def __init__(self):
        self.images = []
        self.masks = []
        self.map : np.ndarray = None
        self.transform  = np.array([
                            [1.0, 0.0, 0.0],
                            [0.0, 1.0, 0.0],
                            [0.0, 0.0, 1.0],
                        ], dtype=np.float64)

    def save(self, name):
        cv2.imwrite(IMAGES / f"{name}.png", self.map)

    def add(self, img : np.ndarray, mask : np.ndarray):
        new_img_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        if len(self.images) == 0:
            self.images.append(new_img_gray)
            self.masks.append(mask)
            self.map = img
            return

        prev = self.images[-1]
        prev_mask = self.masks[-1]

        orb = cv2.ORB_create(nfeatures=2000)
        kps_new, des_new = orb.detectAndCompute(new_img_gray, mask)
        kps_prev, des_prev = orb.detectAndCompute(prev, prev_mask)

        if des_new is None or des_prev is None:
            print("Error: Noe enough features found")
            return

        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=False)
        knn_matches = bf.knnMatch(des_prev, des_new, k=2)

        # 4. Lowe's ratio test to keep unambiguous matches
        good_matches = []
        for m, n in knn_matches:
            if m.distance < 0.75 * n.distance:
                good_matches.append(m)

        # 5. Extract matched (x, y) pixel coordinates in both BEV images
        pts_prev = np.float32([kps_prev[m.queryIdx].pt for m in good_matches])
        pts_new = np.float32([kps_new[m.trainIdx].pt for m in good_matches])
        

        if len(good_matches) >= 4:
            transform_new, inliers = cv2.estimateAffine2D(
                pts_new, pts_prev, method=cv2.RANSAC, ransacReprojThreshold=3.0
            )


            if transform_new is not None:
                new_h, new_w = new_img_gray.shape
                map_h, map_w = self.map.shape[:2]

                #print(self.transform.shape, to_3x3(transform_new).shape)
                chained_transform = self.transform @ to_3x3(transform_new) 
                self.transform = chained_transform
                chained_2x3 = chained_transform[:2, :]

                corners1 = np.array(
                    [[0.0, 0.0], [new_w - 1.0, 0.0], [new_w - 1.0, new_h - 1.0], [0.0, new_h - 1.0]],
                    dtype=np.float32,
                ).reshape(-1, 1, 2)

                proj_corners = cv2.transform(corners1, chained_2x3).reshape(-1, 2)
                min_x, min_y = proj_corners.min(axis=0)
                max_x, max_y = proj_corners.max(axis=0)
                print(proj_corners)
                print(self.map.shape[:2])


                needs_resize = (min_x < 0.0) or (min_y < 0.0) or (max_x > map_w - 1.0) or (max_y > map_h - 1.0)
                if needs_resize:
                    all_min_x = min(0.0, min_x)
                    all_min_y = min(0.0, min_y) 
                    all_max_x = max(map_w - 1, max_x)
                    all_max_y = max(map_h - 1, max_y)

                    shift_x = -np.floor(all_min_x) + 5
                    shift_y = -np.floor(all_min_y) + 5

                    warped_w = int(np.ceil(all_max_x + shift_x)) + 6
                    warped_h= int(np.ceil(all_max_y + shift_y)) + 6

                    shifted_T = chained_2x3.copy()
                    shifted_T[0, 2] += shift_x
                    shifted_T[1, 2] += shift_y
                    self.transform = to_3x3(shifted_T)

                    new_warped = cv2.warpAffine(
                        img,
                        shifted_T,
                        (warped_w, warped_h),
                        flags=cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_CONSTANT,
                        borderValue=(0, 0, 0),
                    )

                    # Place img2 into the same shifted canvas
                    #print((warped_h, warped_w, 3), self.map.shape)
                    new_canvas = np.zeros((warped_h, warped_w, 3), dtype=self.map.dtype)
                    ox, oy = int(round(shift_x)), int(round(shift_y))
                    new_canvas[oy : oy + map_h, ox : ox + map_w] = self.map

                    # Now actually use both warped1 and img2_canvas
                    self.map = blend(new_canvas, new_warped)
                    self.masks.append(mask)
                    self.images.append(new_img_gray)
                    #print("rescaled")
                else:
                    # Already fits inside (w2, h2) without resizing
                    new_warped = cv2.warpAffine(
                        img,
                        chained_2x3,
                        (map_w, map_h),
                        flags=cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_CONSTANT,
                        borderValue=(0, 0, 0),
                    )
                    self.map = blend(self.map, new_warped)
                    self.masks.append(mask)
                    self.images.append(new_img_gray)
                    print("same")


def main():
    # 1. Load BEV images as grayscale (8-bit uint8)
    img1 = cv2.imread(IMAGES / "birdeseyebirdseyetest_00.jpg", cv2.IMREAD_COLOR_BGR)
    img2 = cv2.imread(IMAGES / "birdeseyebirdseyetest_01.jpg", cv2.IMREAD_COLOR_BGR)
    img3 = cv2.imread(IMAGES / "birdeseyebirdseyetest_02.jpg", cv2.IMREAD_COLOR_BGR)
    img4 = cv2.imread(IMAGES / "birdeseyebirdseyetest_03.jpg", cv2.IMREAD_COLOR_BGR)
    mask1 = cv2.imread(IMAGES / "mask_birdeseyebirdseyetest_00.jpg", cv2.IMREAD_GRAYSCALE)
    mask2 = cv2.imread(IMAGES / "mask_birdeseyebirdseyetest_01.jpg", cv2.IMREAD_GRAYSCALE)
    mask3 = cv2.imread(IMAGES / "mask_birdeseyebirdseyetest_02.jpg", cv2.IMREAD_GRAYSCALE)
    mask4 = cv2.imread(IMAGES / "mask_birdeseyebirdseyetest_03.jpg", cv2.IMREAD_GRAYSCALE)

    test_map = BirdseyeCombine()
    test_map.add(img1, mask1)
    test_map.save("original")
    test_map.add(img2, mask2)
    test_map.save("combined12")
    test_map.add(img3, mask3)
    test_map.save("combined123")
    test_map.add(img4, mask4)
    test_map.save("combined1234")
    # test_map.add(img3, mask3)
    # test_map.save("combined12345")
    # test_map.add(img4, mask4)
    # test_map.save("combined12345")
    # test_map.add(img3, mask3)
    # test_map.save("combined12345")


if __name__ == "__main__":
    main()


