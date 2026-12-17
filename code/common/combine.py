import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np
from common.paths import IMAGES

class MapCreator:
    def __init__(self):
        self.images = []
        self.masks = []
        self.map : np.ndarray = None

    def add(self, img : np.ndarray, mask : np.ndarray):
        if img.ndim == 2:
            img = cv2.cvtColor(img1, cv2.COLOR_GRAY2BGR)
        if len(self.images) == 0:
            self.images.append(img)
            self.masks.append(mask)
            self.map = img

        prev = self.images[-1]
        prev_mask = self.masks[-1]

        orb = cv2.ORB_create(nfeatures=2000)
        kp1, des1 = orb.detectAndCompute(img, mask)
        kp2, des2 = orb.detectAndCompute(prev, prev_mask)

        if des1 is None or des2 is None:
            print("Error: Noe enough features found")
            return

        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=False)
        knn_matches = bf.knnMatch(des1, des2, k=2)

        # 4. Lowe's ratio test to keep unambiguous matches
        good_matches = []
        for m, n in knn_matches:
            if m.distance < 0.75 * n.distance:
                good_matches.append(m)

        # 5. Extract matched (x, y) pixel coordinates in both BEV images
        pts1 = np.float32([kp1[m.queryIdx].pt for m in good_matches])
        pts2 = np.float32([kp2[m.trainIdx].pt for m in good_matches])

        if len(good_matches) >= 4:
            transform_2d, inliers = cv2.estimateAffine2D(
                pts1, pts2, method=cv2.RANSAC, ransacReprojThreshold=3.0
            )
            if transform_2d is not None:
                pass


# 1. Load BEV images as grayscale (8-bit uint8)
img1 = cv2.imread(IMAGES / "birdeseyebirdseyetest_02.jpg", cv2.IMREAD_GRAYSCALE)
img2 = cv2.imread(IMAGES / "birdeseyebirdseyetest_01.jpg", cv2.IMREAD_GRAYSCALE)
mask1 = cv2.imread(IMAGES / "mask_birdeseyebirdseyetest_02.jpg", cv2.IMREAD_GRAYSCALE)
mask2 = cv2.imread(IMAGES / "mask_birdeseyebirdseyetest_01.jpg", cv2.IMREAD_GRAYSCALE)



# 2. Detect keypoints and compute descriptors
orb = cv2.ORB_create(nfeatures=2000)
kp1, des1 = orb.detectAndCompute(img1, mask1)
kp2, des2 = orb.detectAndCompute(img2, mask2)

if des1 is None or des2 is None:
    raise RuntimeError("Not enough features found")

# 3. Match descriptors using k-NN (k=2)
# Use cv2.NORM_HAMMING for ORB; use cv2.NORM_L2 for SIFT
bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=False)
knn_matches = bf.knnMatch(des1, des2, k=2)

# 4. Lowe's ratio test to keep unambiguous matches
good_matches = []
for m, n in knn_matches:
    if m.distance < 0.75 * n.distance:
        good_matches.append(m)

# 5. Extract matched (x, y) pixel coordinates in both BEV images
pts1 = np.float32([kp1[m.queryIdx].pt for m in good_matches])
pts2 = np.float32([kp2[m.trainIdx].pt for m in good_matches])

# 6. Fit geometric transform with RANSAC to reject outliers
# estimateAffine2D gives rotation + translation (+ optional scale), matching ground motion
if len(good_matches) >= 4:
    transform_2d, inliers = cv2.estimateAffine2D(
        pts1, pts2, method=cv2.RANSAC, ransacReprojThreshold=3.0
    )
    if transform_2d is not None:
        if img1.ndim == 2:
            img1_bgr = cv2.cvtColor(img1, cv2.COLOR_GRAY2BGR)
        else:
            img1_bgr = img1.copy()

        if img2.ndim == 2:
            img2_bgr = cv2.cvtColor(img2, cv2.COLOR_GRAY2BGR)
        else:
            img2_bgr = img2.copy()

        h2, w2 = img2_bgr.shape[:2]

        # Warp img1 into img2's pixel space
        warped1 = cv2.warpAffine(
            img1_bgr,
            transform_2d,
            (w2, h2),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(0, 0, 0),
        )

        # 50/50 blend so you can see where features align or ghost/misalign
        blended = cv2.addWeighted(warped1, 0.5, img2_bgr, 0.5, 0)
        cv2.imwrite(str(IMAGES / "bev_overlay.png"), blended)

vis = cv2.drawMatches(
    img1, kp1, img2, kp2, good_matches, None,
    flags=cv2.DrawMatchesFlags_NOT_DRAW_SINGLE_POINTS
)
cv2.imwrite(IMAGES / "bev_matches.png", vis)