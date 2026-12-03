"""Measure rotation of the blue radial marker on the rigid shaft ring."""
import cv2
import numpy as np


class RingMarker:
    def __init__(self, reference, reference_tips, shaft_center=None):
        half_span = np.linalg.norm(reference_tips[1] - reference_tips[0])/2
        midpoint = reference_tips.mean(axis=0)
        self.center = (self._shaft_center(reference, midpoint, half_span)
                       if shaft_center is None else np.asarray(shaft_center, dtype=float))
        self.radius = half_span*.25  # 37.5 mm ring radius for a 150 mm half-span.
        initial = self.center + np.array([0., self.radius])
        try:
            self.reference, self.reference_area = self._blue_centroid(reference, initial, relaxed=True)
        except ValueError:
            self.reference, self.reference_area = self._blue_centroid(reference)
        self.reference_vector = self.reference - self.center

    @staticmethod
    def _shaft_center(frame, midpoint, half_span):
        # A disk-shaped blur suppresses the narrow beam and retains the
        # bright shaft hub, even when the pink plastic is overexposed.
        x, y = np.rint(midpoint).astype(int)
        r = round(.055*half_span)
        crop = frame[y-r:y+r+1, x-r:x+r+1]
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).astype(np.float32)
        smooth = cv2.GaussianBlur(gray, (0, 0), max(2., .010*half_span))
        lo = r//3
        _, peak, _, local = cv2.minMaxLoc(smooth[lo:-lo, lo:-lo])
        if peak-np.median(smooth) < 6:
            raise ValueError("Could not locate the shaft hub in the reference")
        px, py = np.array(local)+lo
        yy, xx = np.mgrid[py-2:py+3, px-2:px+3]
        weights = smooth[yy, xx]-np.min(smooth)
        return np.average(np.column_stack((xx.ravel()+x-r, yy.ravel()+y-r)),
                          weights=weights.ravel(), axis=0)

    def _blue_centroid(self, frame, predicted=None, relaxed=False):
        location = self.center if predicted is None else predicted
        radius = round(1.18*self.radius if predicted is None else .20*self.radius)
        x, y = np.rint(location).astype(int)
        x0, y0 = max(0, x-radius), max(0, y-radius)
        crop = frame[y0:y+radius+1, x0:x+radius+1]
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        chroma = crop[:, :, 0].astype(float)-crop[:, :, 2]
        if relaxed:
            # Bright pulses can wash blue paint toward cyan. Require local
            # chroma contrast to keep the surrounding ring out of the mask.
            blue = cv2.inRange(hsv, (78, 32, 50), (135, 255, 255))
            peak = np.percentile(chroma[blue != 0], 99) if np.any(blue) else 0
            blue[chroma < max(24, .76*peak)] = 0
        else:
            blue = cv2.inRange(hsv, (86, 90, 35), (135, 255, 255))
            blue[chroma < 22] = 0
        count, labels, stats, centers = cv2.connectedComponentsWithStats(blue)
        distance = np.linalg.norm(centers + (x0, y0) - self.center, axis=1)
        options = [i for i in range(1, count)
                   if 14 <= stats[i, cv2.CC_STAT_AREA] <= .03*self.radius**2
                   and .76*self.radius <= distance[i] <= 1.14*self.radius]
        if not options:
            raise ValueError("Blue shaft marker is unresolved")
        label = max(options, key=lambda i: stats[i, cv2.CC_STAT_AREA])
        yy, xx = np.nonzero(labels == label)
        weights = chroma[yy, xx]
        center = np.average(np.column_stack((xx+x0, yy+y0)), axis=0, weights=weights)
        return center, len(weights)

    def locate(self, frame):
        for relaxed in (False, True):
            try:
                center, area = self._blue_centroid(frame, self.reference, relaxed)
            except ValueError:
                continue
            if .25*self.reference_area <= area <= 3*self.reference_area:
                break
        else:
            raise ValueError("Blue shaft marker is unresolved or partially exposed")
        return center, area

    def angle(self, frame):
        center, _ = self.locate(frame)
        a, b = self.reference_vector, center-self.center
        return np.arctan2(a[0]*b[1]-a[1]*b[0], a @ b)
