"""Measure rotation of the blue radial marker on the rigid shaft ring."""
import cv2
import numpy as np


class RingMarker:
    def __init__(self, reference, reference_tips):
        half_span = np.linalg.norm(reference_tips[1] - reference_tips[0])/2
        midpoint = reference_tips.mean(axis=0)
        self.center = self._shaft_center(reference, midpoint, half_span)
        self.radius = half_span*.25  # 37.5 mm ring radius for a 150 mm half-span.
        self.reference, self.reference_area = self._blue_centroid(reference)
        self.reference_vector = self.reference - self.center

    @staticmethod
    def _shaft_center(frame, midpoint, half_span):
        # Find the nearly round pink hub near the midpoint of the beam.
        x, y = np.rint(midpoint).astype(int)
        r = round(.055*half_span)
        crop = frame[y-r:y+r+1, x-r:x+r+1]
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        pink = cv2.inRange(hsv, (139, 35, 65), (179, 255, 255))
        count, _, stats, centers = cv2.connectedComponentsWithStats(pink)
        candidates = [i for i in range(1, count)
                      if stats[i, cv2.CC_STAT_AREA] > 60
                      and .5 < stats[i, cv2.CC_STAT_WIDTH]
                      / stats[i, cv2.CC_STAT_HEIGHT] < 1.7]
        if not candidates:
            raise ValueError("Could not locate the pink shaft hub in the reference")
        label = max(candidates, key=lambda i: stats[i, cv2.CC_STAT_AREA])
        return centers[label]+(x-r, y-r)

    def _blue_centroid(self, frame, predicted=None):
        location = self.center if predicted is None else predicted
        radius = round(1.18*self.radius if predicted is None else .20*self.radius)
        x, y = np.rint(location).astype(int)
        x0, y0 = max(0, x-radius), max(0, y-radius)
        crop = frame[y0:y+radius+1, x0:x+radius+1]
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        blue = cv2.inRange(hsv, (86, 90, 35), (135, 255, 255))
        chroma = crop[:, :, 0].astype(float)-crop[:, :, 2]
        blue[chroma < 22] = 0
        count, labels, stats, centers = cv2.connectedComponentsWithStats(blue)
        distance = np.linalg.norm(centers + (x0, y0) - self.center, axis=1)
        options = [i for i in range(1, count)
                   if stats[i, cv2.CC_STAT_AREA] >= 14
                   and .76*self.radius <= distance[i] <= 1.14*self.radius]
        if not options:
            raise ValueError("Blue shaft marker is unresolved")
        label = max(options, key=lambda i: stats[i, cv2.CC_STAT_AREA])
        yy, xx = np.nonzero(labels == label)
        weights = chroma[yy, xx]
        center = np.average(np.column_stack((xx+x0, yy+y0)), axis=0, weights=weights)
        return center, len(weights)

    def angle(self, frame):
        center, area = self._blue_centroid(frame, self.reference)
        if not .25*self.reference_area <= area <= 3*self.reference_area:
            raise ValueError("Blue shaft marker is partially exposed or merged")
        a, b = self.reference_vector, center-self.center
        return np.arctan2(a[0]*b[1]-a[1]*b[0], a @ b)
