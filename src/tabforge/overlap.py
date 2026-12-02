"""Align adjacent score pages by evidence of upward movement on the screen."""
import cv2
import numpy as np


def page_ink(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY_INV, 21, 15)


def vertical_shift(previous, current):
    if previous.shape != current.shape:
        return None
    height, width = current.shape
    band = max(24, height // 9)
    if height < 3 * band or width < 120:
        return None
    votes = []
    # Two bands and three independent columns. Repeated grid lines or a
    # single matching riff cannot establish displacement of the viewport.
    for y in (height // 20, height // 20 + band):
        for col in range(3):
            left = (col * 30 + 5) * width // 100
            right = left + width // 4
            patch = current[y:y+band, left:right]
            if cv2.countNonZero(patch) < patch.size * .014:
                continue
            scores = cv2.matchTemplate(previous[:,left:right], patch,
                                       cv2.TM_CCOEFF_NORMED).ravel()
            peak = int(scores.argmax())
            quality = scores[peak]
            scores[max(0,peak-3):peak+4] = -1
            if quality > .82 and quality - scores.max() > .065:
                votes.append(peak-y)
    if len(votes) < 4:
        return None
    shift = int(np.median(votes))
    if shift < band or sum(abs(v-shift)<=2 for v in votes) < 4:
        return None
    return shift


def shared_measures(previous, current, shift):
    """Map current measure indices to earlier indices at the displaced position."""
    matches = {}
    used = set()
    for i, measure in enumerate(current):
        if not measure.source: continue
        x,y,w,h = measure.source
        for j, earlier in enumerate(previous):
            if j in used or not earlier.source: continue
            px,py,pw,ph = earlier.source
            if (abs(x-px)<=4 and abs(y+shift-py)<=3 and abs(w-pw)<=6 and abs(h-ph)<=4):
                matches[i] = j
                used.add(j)
                break
    return matches
