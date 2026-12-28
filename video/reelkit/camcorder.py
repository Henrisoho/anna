"""Small-sensor HD camcorder model (Canon VIXIA HF R20/R21/R200 family).

Works on light rather than on finished pixels, in the order a camera does: undo the phone's processing, expose,
lens, sensor clipping, colour, camera gamma, noise reduction, edge enhancement. A filter laid over phone footage
looks fake because the phone's evened-out light and fine texture still show through; steps 1 and 7 remove those.
"""
import cv2
import numpy as np

LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)
TO_709 = np.array([[1.6605, -0.5876, -0.0728], [-0.1246, 1.1329, -0.0083], [-0.0182, -0.1006, 1.1187]], np.float32)
# Rows sum to 1 so whites stay neutral. Reds lean crimson and skies lean lavender, as in real HF R20 footage.
CAMERA = np.array([[1.02, -0.16, 0.14], [-0.04, 1.07, -0.03], [0.05, -0.13, 1.08]], np.float32)


def to_light(frame, hdr):
    """uint16 RGB signal to linear BT.709 light, with diffuse white at 1."""
    s = frame.astype(np.float32) / 65535
    if not hdr:
        return np.where(s < 0.081, s / 4.5, ((s + 0.099) / 1.099) ** (1 / 0.45)).astype(np.float32)
    e = np.where(s <= 0.5, s * s / 3, (np.exp((s - 0.55991073) / 0.17883277) + 0.28466892) / 12) / 0.265
    return np.maximum(cv2.transform(e.astype(np.float32), TO_709), 0)


def gamma(x):
    return np.where(x < 0.018, 4.5 * x, 1.099 * np.power(np.maximum(x, 1e-6), 0.45) - 0.099).astype(np.float32)


def guided(guide, src, r, eps):
    box = lambda a: cv2.blur(a, (2 * r + 1, 2 * r + 1))
    mg, ms = box(guide), box(src)
    a = (box(guide * src) - mg * ms) / (box(guide * guide) - mg * mg + eps)
    return box(a), box(ms - a * mg)


def relight(rgb, strength):
    """Widen the large-scale light the phone flattened, so skies outrun the ground again."""
    h, w = rgb.shape[:2]
    log = np.log2(rgb @ LUMA + 1e-3)
    small = cv2.resize(log, (w // 8, h // 8), interpolation=cv2.INTER_AREA)
    a, b = guided(small, small, max(2, h // 160), 0.25)
    base = cv2.resize(a, (w, h)) * log + cv2.resize(b, (w, h))
    pivot = np.log2(0.18)
    stops = base - pivot
    # Highlights spread apart; deep shadows open a little, to match how much black real HF R20 footage has.
    return rgb * np.exp2((strength - 1) * np.clip(stops, 0, 3) - 0.16 * np.clip(stops + 1, -6, 0))[..., None]


def develop(x):
    """Lens, sensor and camera curve: linear light in, gamma-coded picture out."""
    h, w = x.shape[:2]
    x = cv2.GaussianBlur(x, (0, 0), 1.2 * h / 1080)
    small = cv2.resize(x, (w // 16, h // 16), interpolation=cv2.INTER_AREA)
    glare = cv2.resize(cv2.GaussianBlur(small, (0, 0), h / 16 * 0.08), (w, h))
    x = np.minimum(x * 0.992 + glare * 0.008, 2.0)
    x = np.clip(cv2.transform(x, CAMERA), 0, None)
    y = gamma(x)
    # Knee, then a hard clip on each channel.
    y = np.where(y > 0.78, 0.78 + (y - 0.78) * 0.42, y)
    return np.clip((y - 0.012) / 0.988, 0, 1)


def exposure(rgb, target=0.41, clipped=0.04, least=0.29):
    """One gain per shot, like auto exposure: aim for an average brightness, but hold back for bright areas.

    Real HF R20 daylight clips about 3% of the picture. `least` stops a bright window turning the room black."""
    small = cv2.resize(rgb, (160, 90), interpolation=cv2.INTER_AREA)

    def solve(too_bright):
        lo, hi = 0.15, 1.6
        for _ in range(12):
            mid = (lo * hi) ** 0.5
            lo, hi = (lo, mid) if too_bright(develop(small * mid) @ LUMA) else (mid, hi)
        return (lo * hi) ** 0.5

    average = solve(lambda y: y.mean() > target)
    highlights = solve(lambda y: (y > 0.96).mean() > clipped)
    return min(average, max(highlights, solve(lambda y: y.mean() > least)))


def finish(y, noise, rng):
    """In-camera processing: smear weak texture, sharpen what is left, soften colour."""
    h, w = y.shape[:2]
    k = h / 1080
    ycc = cv2.cvtColor(y.astype(np.float32), cv2.COLOR_RGB2YCrCb)
    l = ycc[..., 0]
    if noise:
        n = cv2.GaussianBlur(rng.standard_normal((h, w), np.float32), (0, 0), 1.1 * k) * 3.2
        l = l + n * noise * (1.2 - l)
    r = max(1, round(3 * k))
    a, b = guided(l, l, r, 0.0009)
    l = l * 0.25 + (a * l + b) * 0.75
    edge = cv2.GaussianBlur(l, (0, 0), 0.9 * k) - cv2.GaussianBlur(l, (0, 0), 2.0 * k)
    edge = np.sign(edge) * np.maximum(np.abs(edge) - 0.004, 0)
    ycc[..., 0] = l + np.clip(edge * 1.1, -0.09, 0.06)
    for c in (1, 2):
        ycc[..., c] = cv2.GaussianBlur(ycc[..., c], (0, 0), 2.2 * k)
    return np.clip(cv2.cvtColor(ycc, cv2.COLOR_YCrCb2RGB), 0, 1)


class Camcorder:
    """Holds one shot's exposure, so brightness doesn't pump from frame to frame."""

    def __init__(self, relight=1.12, saturation=0.85, ev=0.0, seed=0):
        self.relight, self.saturation, self.ev = relight, saturation, ev
        self.gain, self.rng = None, np.random.default_rng(seed)

    def __call__(self, frame, hdr=True):
        light = relight(to_light(frame, hdr), self.relight)
        if self.gain is None:
            self.gain = exposure(light) * 2 ** self.ev
            # Dim scenes get a little noise and lose colour; daylight is clean (HF R21 lab figures).
            self.dim = float(np.clip((0.05 - np.median(light @ LUMA)) / 0.05, 0, 1))
        y = develop(light * self.gain)
        grey = (y @ LUMA)[..., None]
        y = np.clip(grey + (y - grey) * self.saturation * (1 - 0.12 * self.dim), 0, 1)
        return (finish(y, 0.0025 + 0.005 * self.dim, self.rng) * 255 + 0.5).astype(np.uint8)
