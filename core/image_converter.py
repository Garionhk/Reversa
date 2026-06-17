"""Negative-to-positive conversion engine.

Standalone pipeline (independent of Lightroom) that turns a scanned
colour/B&W negative into a corrected positive image. All operations work
on float32 RGB arrays in the 0..1 range internally and accept/return
uint8 (0..255) or uint16 (0..65535) arrays at the boundaries.

Pipeline order (driven by a preset dict, see core.film_presets):
    1. Invert channels
    2. Orange mask correction (film base removal)
    3. White balance (temperature / tint)
    4. Exposure / contrast / highlights / shadows
    5. Per-channel tone curves
    6. Colour grading (shadows / highlights HSL shifts)
    7. Grain simulation (optional)
    8. Fade / lift (matte effect, optional)
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from PIL import Image

try:
    import rawpy

    _HAS_RAWPY = True
except ImportError:  # pragma: no cover - rawpy is in requirements
    _HAS_RAWPY = False

RAW_EXTENSIONS = {".cr2", ".cr3", ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}
SUPPORTED_EXTENSIONS = RAW_EXTENSIONS | IMAGE_EXTENSIONS


# ---------------------------------------------------------------------------
# Loading / saving
# ---------------------------------------------------------------------------

def load_image(path: Path) -> np.ndarray:
    """Load an image file (JPEG/PNG/TIFF or RAW) as a float32 RGB array in 0..1.

    Raises:
        ValueError: if the extension is unsupported.
        IOError / rawpy.LibRawError: if the file cannot be decoded.
    """
    path = Path(path)
    ext = path.suffix.lower()
    if ext in RAW_EXTENSIONS:
        if not _HAS_RAWPY:
            raise ValueError(f"RAW file support requires rawpy: {path.name}")
        with rawpy.imread(str(path)) as raw:
            rgb = raw.postprocess(
                output_bps=16, no_auto_bright=True, gamma=(2.222, 4.5)
            )
        return rgb.astype(np.float32) / 65535.0
    if ext in IMAGE_EXTENSIONS:
        with Image.open(path) as img:
            img = img.convert("RGB")
            arr = np.asarray(img)
        return arr.astype(np.float32) / 255.0
    raise ValueError(f"Unsupported file type: {ext}")


def save_image(
    image: np.ndarray, path: Path, fmt: str = "jpeg", jpeg_quality: int = 90
) -> None:
    """Save a float32 0..1 RGB array to disk.

    Args:
        image: float32 RGB array in 0..1.
        path: destination file path (extension is adjusted to match fmt).
        fmt: "jpeg", "png" or "tiff" (tiff is written as 16-bit).
        jpeg_quality: 1-100, used only for JPEG output.
    """
    path = Path(path)
    fmt = fmt.lower()
    clipped = np.clip(image, 0.0, 1.0)
    if fmt == "tiff":
        # Pillow has no 16-bit RGB mode; OpenCV writes uint16 TIFF natively.
        arr16 = (clipped * 65535.0 + 0.5).astype(np.uint16)
        if not cv2.imwrite(str(path), cv2.cvtColor(arr16, cv2.COLOR_RGB2BGR)):
            raise IOError(f"Failed to write TIFF: {path}")
    elif fmt == "png":
        arr8 = (clipped * 255.0 + 0.5).astype(np.uint8)
        Image.fromarray(arr8, mode="RGB").save(path, format="PNG")
    else:
        arr8 = (clipped * 255.0 + 0.5).astype(np.uint8)
        Image.fromarray(arr8, mode="RGB").save(
            path, format="JPEG", quality=int(jpeg_quality), subsampling=1
        )


# ---------------------------------------------------------------------------
# Pipeline stages
# ---------------------------------------------------------------------------

def invert(image: np.ndarray) -> np.ndarray:
    """Invert a 0..1 float image (negative -> raw positive)."""
    return 1.0 - image


def apply_film_base_correction(image: np.ndarray, base_rgb: list[float]) -> np.ndarray:
    """Remove the orange film base from the NEGATIVE before inversion.

    Divides the negative by the sampled film-base colour so the base
    becomes neutral white; after inversion the base then maps to black.

    Args:
        image: float32 RGB negative in 0..1 (not yet inverted).
        base_rgb: film-base colour sampled from the brightest orange
            area of the negative, as [r, g, b] in 0..1.
    """
    base = np.maximum(np.asarray(base_rgb, dtype=np.float32), 1e-4)
    return np.clip(image / base, 0.0, 1.0)


def _trim_uniform_border(image: np.ndarray, thresh: float = 0.015) -> np.ndarray:
    """Crop away near-constant (solid colour) scanner margins.

    Rows/columns whose pixel variation is below ``thresh`` are treated as
    border and removed, leaving the film frame content.
    """
    gray = image.mean(axis=2)
    rows = np.where(gray.std(axis=1) > thresh)[0]
    cols = np.where(gray.std(axis=0) > thresh)[0]
    if len(rows) < 2 or len(cols) < 2:
        return image
    r0, r1, c0, c1 = rows[0], rows[-1], cols[0], cols[-1]
    if r1 - r0 < 8 or c1 - c0 < 8:
        return image
    return image[r0:r1 + 1, c0:c1 + 1]


def _detect_skew_angle(gray: np.ndarray, max_angle: float = 15.0) -> float:
    """Estimate the scan's skew in degrees from dominant straight edges.

    Returns the median deviation of near-horizontal / near-vertical lines
    from the image axes, within ``±max_angle``; 0.0 when undetectable.
    """
    h, w = gray.shape[:2]
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    threshold = int(np.clip(0.25 * min(h, w), 50, 200))
    lines = cv2.HoughLines(edges, 1, np.pi / 180.0, threshold)
    if lines is None:
        return 0.0
    devs = []
    for line in lines[:300]:
        deg = math.degrees(line[0][1])
        dev = deg % 90.0
        if dev > 45.0:
            dev -= 90.0
        if abs(dev) <= max_angle:
            devs.append(dev)
    if not devs:
        return 0.0
    return float(np.median(devs))


def _rotate_expand(image: np.ndarray, angle: float) -> np.ndarray:
    """Rotate by ``angle`` degrees (counter-clockwise), expanding the canvas."""
    h, w = image.shape[:2]
    cx, cy = w / 2.0, h / 2.0
    m = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    m[0, 2] += nw / 2.0 - cx
    m[1, 2] += nh / 2.0 - cy
    return cv2.warpAffine(
        image, m, (nw, nh), flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT, borderValue=0,
    )


def _largest_inscribed_rect(w: int, h: int, angle_rad: float) -> tuple[int, int]:
    """Largest axis-aligned rect that fits inside a w×h image rotated by angle."""
    if w <= 0 or h <= 0:
        return 0, 0
    width_is_longer = w >= h
    side_long, side_short = (w, h) if width_is_longer else (h, w)
    sin_a, cos_a = abs(math.sin(angle_rad)), abs(math.cos(angle_rad))
    if side_short <= 2.0 * sin_a * cos_a * side_long or abs(sin_a - cos_a) < 1e-10:
        x = 0.5 * side_short
        wr, hr = (x / sin_a, x / cos_a) if width_is_longer else (x / cos_a, x / sin_a)
    else:
        cos_2a = cos_a * cos_a - sin_a * sin_a
        wr = (w * cos_a - h * sin_a) / cos_2a
        hr = (h * cos_a - w * sin_a) / cos_2a
    return max(0, int(wr)), max(0, int(hr))


def _order_corners(pts: np.ndarray) -> np.ndarray:
    """Order four points as top-left, top-right, bottom-right, bottom-left."""
    pts = pts.astype(np.float32)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    return np.array(
        [
            pts[np.argmin(s)],  # top-left has the smallest x+y
            pts[np.argmin(d)],  # top-right has the smallest y-x
            pts[np.argmax(s)],  # bottom-right has the largest x+y
            pts[np.argmax(d)],  # bottom-left has the largest y-x
        ],
        dtype=np.float32,
    )


def _find_frame_quad(
    img: np.ndarray, min_area_frac: float = 0.15
) -> Optional[np.ndarray]:
    """Find the film-frame quadrilateral (4 ordered corners) in the scan.

    The frame is separated from the surrounding scanner background with a
    background-difference mask (the background colour is estimated from
    the scan's corners), which is robust to the frame's internal texture.
    The frame's convex outline is then approximated to four corners.

    Returns the corners as a 4x2 float32 array, or None when no convex
    four-sided region covering at least ``min_area_frac`` of the image is
    found. A trapezoid (mis-aligned scan) is found just as well as a
    rectangle — its corners are what the perspective warp needs.
    """
    h, w = img.shape[:2]
    patch = max(4, min(h, w) // 40)
    # Estimate background colour from the four scan corners.
    bg_samples = np.concatenate([
        img[:patch, :patch].reshape(-1, 3),
        img[:patch, -patch:].reshape(-1, 3),
        img[-patch:, :patch].reshape(-1, 3),
        img[-patch:, -patch:].reshape(-1, 3),
    ])
    bg = np.median(bg_samples, axis=0)

    # Anything differing from the (uniform) background by more than a small
    # margin is frame. A low threshold relative to background noise keeps
    # darker frame regions — Otsu would drop them on high-contrast content.
    diff = np.abs(img - bg).mean(axis=2)
    bg_noise = float(np.abs(bg_samples - bg).mean())
    thr = max(0.05, bg_noise * 4.0)
    mask = (diff > thr).astype(np.uint8) * 255

    # Fill interior holes so the frame is one solid blob. Only CLOSE is
    # used (no OPEN) so the frame's corners are not eroded; small noise
    # blobs are rejected later by the largest-contour selection.
    k = max(3, (min(h, w) // 50) | 1)
    kernel = np.ones((k, k), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(
        mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    if not contours:
        return None
    cnt = max(contours, key=cv2.contourArea)
    if cv2.contourArea(cnt) < min_area_frac * float(h * w):
        return None

    hull = cv2.convexHull(cnt)
    peri = cv2.arcLength(hull, True)
    for eps in (0.02, 0.03, 0.05, 0.08):
        approx = cv2.approxPolyDP(hull, eps * peri, True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            return _order_corners(approx.reshape(4, 2))
    # Last resort: oriented bounding box (corrects rotation, not keystone).
    box = cv2.boxPoints(cv2.minAreaRect(cnt))
    return _order_corners(box.astype(np.float32))


def _four_point_warp(image: np.ndarray, quad: np.ndarray) -> Optional[np.ndarray]:
    """Perspective-warp the quadrilateral to an axis-aligned rectangle.

    The output size is taken from the longer of each pair of opposite
    edges, so a trapezoid is corrected to a true rectangle without
    losing content. Returns None if the result would be degenerate.
    """
    tl, tr, br, bl = quad
    width = int(round(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl))))
    height = int(round(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl))))
    if width < 16 or height < 16:
        return None
    dst = np.array(
        [[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]],
        dtype=np.float32,
    )
    matrix = cv2.getPerspectiveTransform(quad, dst)
    return cv2.warpPerspective(image, matrix, (width, height), flags=cv2.INTER_LINEAR)


def auto_straighten(image: np.ndarray, max_angle: float = 15.0) -> np.ndarray:
    """Auto-straighten a film scan before any processing.

    Primary path: detect the film-frame's four corners and apply a
    perspective transform, correcting both rotation and trapezoid
    (keystone) distortion from a mis-aligned scan into a true rectangle.
    Fallback: if no clean quadrilateral is found, deskew by rotation only
    and crop to a rectangle. Designed for 35mm scans; returns the image
    essentially unchanged when nothing actionable is detected.

    Args:
        image: RGB array (uint8/uint16/float) — returned as float32 0..1.
        max_angle: maximum skew magnitude for the rotation fallback.
    """
    img = _to_float(image)

    # Primary: perspective correction from the detected frame corners.
    quad = _find_frame_quad(img)
    if quad is not None:
        warped = _four_point_warp(img, quad)
        if warped is not None:
            return np.ascontiguousarray(warped.astype(np.float32))

    # Fallback: rotation-only deskew + rectangle crop.
    img = _trim_uniform_border(img)
    gray = cv2.cvtColor(
        (np.clip(img, 0.0, 1.0) * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY
    )
    angle = _detect_skew_angle(gray, max_angle)
    if abs(angle) > 0.1:
        h, w = img.shape[:2]
        rotated = _rotate_expand(img, angle)
        wr, hr = _largest_inscribed_rect(w, h, math.radians(angle))
        rh, rw = rotated.shape[:2]
        wr, hr = min(wr, rw), min(hr, rh)
        if wr > 8 and hr > 8:
            x0, y0 = (rw - wr) // 2, (rh - hr) // 2
            img = rotated[y0:y0 + hr, x0:x0 + wr]
        else:
            img = rotated

    return np.ascontiguousarray(img.astype(np.float32))


def apply_orientation(
    image: np.ndarray, rotate: int = 0, mirror: bool = False
) -> np.ndarray:
    """Rotate and/or mirror an image (lossless geometric transform).

    Args:
        image: any HxWxC array.
        rotate: clockwise rotation in degrees; 0, 90, 180 or 270
            (use 270 for a -90 / counter-clockwise turn).
        mirror: when True, flip horizontally (left-right) after rotating.

    Returns:
        A contiguous transformed array (a copy when anything changed).
    """
    out = image
    r = int(rotate) % 360
    if r == 90:
        out = np.rot90(out, k=3)   # 90 clockwise
    elif r == 180:
        out = np.rot90(out, k=2)
    elif r == 270:
        out = np.rot90(out, k=1)   # 270 clockwise == 90 counter-clockwise
    if mirror:
        out = np.fliplr(out)
    if out is image:
        return image
    return np.ascontiguousarray(out)


def apply_orange_mask_correction(
    image: np.ndarray, multipliers: list[float]
) -> np.ndarray:
    """Remove the orange film-base cast by scaling each channel.

    The multipliers are expressed relative to the film base colour: a
    typical C-41 base is strongest in red, so after inversion the blue
    channel needs the largest boost. Multipliers are applied as
    channel / multiplier, normalising the base to neutral.
    """
    mult = np.asarray(multipliers, dtype=np.float32)
    mult = np.maximum(mult, 1e-4)
    return np.clip(image / mult, 0.0, 1.0)


def apply_white_balance(
    image: np.ndarray, temperature: float, tint: float
) -> np.ndarray:
    """Apply a simple white-balance shift.

    Args:
        image: float32 RGB 0..1.
        temperature: target colour temperature in Kelvin; 5500 is neutral.
            Lower values cool the image (more blue), higher warm it.
        tint: green/magenta axis; positive shifts toward magenta.
    """
    # Scale relative to 5500K neutral; ~1% gain per 100K is a usable
    # approximation for the small corrections presets need.
    t = (temperature - 5500.0) / 100.0 * 0.01
    g = tint / 100.0 * 0.05
    gains = np.array([1.0 + t, 1.0 - g * 0.5, 1.0 - t], dtype=np.float32)
    return np.clip(image * gains, 0.0, 1.0)


def apply_exposure(image: np.ndarray, stops: float) -> np.ndarray:
    """Apply an exposure adjustment in photographic stops."""
    if stops == 0:
        return image
    return np.clip(image * (2.0 ** stops), 0.0, 1.0)


def apply_contrast(image: np.ndarray, amount: float) -> np.ndarray:
    """Apply contrast around mid-grey. amount is -100..+100."""
    if amount == 0:
        return image
    factor = 1.0 + amount / 100.0
    return np.clip((image - 0.5) * factor + 0.5, 0.0, 1.0)


def apply_highlights_shadows(
    image: np.ndarray, highlights: float, shadows: float
) -> np.ndarray:
    """Recover or boost highlights and shadows.

    Args:
        highlights: -100..+100; negative pulls highlights down.
        shadows: -100..+100; positive lifts shadows.
    """
    if highlights == 0 and shadows == 0:
        return image
    luma = image.mean(axis=2, keepdims=True)
    out = image
    if highlights:
        # Weight grows smoothly above mid-grey.
        w = np.clip((luma - 0.5) * 2.0, 0.0, 1.0) ** 2
        out = out + (highlights / 100.0) * 0.5 * w * (1.0 - out)
    if shadows:
        w = np.clip((0.5 - luma) * 2.0, 0.0, 1.0) ** 2
        out = out + (shadows / 100.0) * 0.5 * w * (1.0 - out) * (out + 0.05)
    return np.clip(out, 0.0, 1.0)


def apply_gamma(image: np.ndarray, gamma: float) -> np.ndarray:
    """Apply a midtone gamma adjustment. gamma > 1 brightens midtones."""
    if gamma == 1.0:
        return image
    g = max(0.01, gamma)
    return np.clip(np.power(np.clip(image, 0.0, 1.0), 1.0 / g), 0.0, 1.0)


def apply_saturation(image: np.ndarray, saturation: float) -> np.ndarray:
    """Scale colour saturation around per-pixel luminance.

    Args:
        saturation: 1.0 keeps colours unchanged, 0.0 is greyscale,
            2.0 doubles saturation.
    """
    if saturation == 1.0:
        return image
    luma = (image * np.array([0.299, 0.587, 0.114], dtype=np.float32)).sum(
        axis=2, keepdims=True
    )
    return np.clip(luma + (image - luma) * saturation, 0.0, 1.0)


def apply_color_gains(
    image: np.ndarray,
    red: float = 1.0,
    green: float = 1.0,
    blue: float = 1.0,
    temperature: float = 0.0,
) -> np.ndarray:
    """Apply white-balance via per-channel gains and a temperature shift.

    Args:
        red, green, blue: per-channel multipliers (1.0 = neutral).
        temperature: -100..+100 cool/warm slider; positive warms the
            image (boosts red, reduces blue).
    """
    t = temperature / 100.0 * 0.3
    gains = np.array(
        [red * (1.0 + t), green, blue * (1.0 - t)], dtype=np.float32
    )
    if np.allclose(gains, 1.0):
        return image
    return np.clip(image * gains, 0.0, 1.0)


# Default user output-tuning applied on top of the preset (all neutral).
DEFAULT_TUNING: dict = {
    "exposure": 0.0,      # photographic stops [-3, 3]
    "contrast": 0.0,      # [-100, 100]
    "gamma": 1.0,         # [0.1, 3.0]
    "saturation": 100.0,  # percent, 100 = neutral
    "temperature": 0.0,   # cool/warm [-100, 100]
    "red_gain": 1.0,      # [0.5, 2.0]
    "green_gain": 1.0,    # [0.5, 2.0]
    "blue_gain": 1.0,     # [0.5, 2.0]
}


def apply_tuning(image: np.ndarray, tuning: Optional[dict]) -> np.ndarray:
    """Apply user output adjustments after the preset look.

    Order: white balance (gains + temperature) -> exposure -> contrast
    -> gamma -> saturation. A None or empty dict is a no-op.

    Args:
        tuning: dict with any of the keys in DEFAULT_TUNING.
    """
    if not tuning:
        return image
    out = apply_color_gains(
        image,
        tuning.get("red_gain", 1.0),
        tuning.get("green_gain", 1.0),
        tuning.get("blue_gain", 1.0),
        tuning.get("temperature", 0.0),
    )
    out = apply_exposure(out, tuning.get("exposure", 0.0))
    out = apply_contrast(out, tuning.get("contrast", 0.0))
    out = apply_gamma(out, tuning.get("gamma", 1.0))
    out = apply_saturation(out, tuning.get("saturation", 100.0) / 100.0)
    return out


def _curve_lut(points: list[list[float]]) -> np.ndarray:
    """Build a 256-entry float LUT (0..1) from curve control points in 0..255."""
    pts = sorted(points, key=lambda p: p[0])
    xs = np.array([p[0] for p in pts], dtype=np.float32)
    ys = np.array([p[1] for p in pts], dtype=np.float32)
    grid = np.arange(256, dtype=np.float32)
    lut = np.interp(grid, xs, ys)
    return np.clip(lut / 255.0, 0.0, 1.0)


def apply_tone_curve(image: np.ndarray, curves: dict) -> np.ndarray:
    """Apply per-channel tone curves.

    Args:
        curves: dict with optional "r", "g", "b" keys, each a list of
            [input, output] control points in the 0..255 range.
    """
    out = image.copy()
    idx = np.clip(image * 255.0, 0, 255).astype(np.int32)
    for ch, key in enumerate(("r", "g", "b")):
        if key in curves and curves[key]:
            lut = _curve_lut(curves[key])
            out[..., ch] = lut[idx[..., ch]]
    return out


def _hsl_shift(
    image: np.ndarray, weight: np.ndarray, hue: float, sat: float, light: float
) -> np.ndarray:
    """Blend a hue-tinted version of the image in, weighted per-pixel.

    hue is degrees (0=red, 120=green, 240=blue), sat is the tint
    strength 0..100, light shifts brightness -100..+100.
    """
    if sat == 0 and light == 0:
        return image
    h = np.deg2rad(hue)
    # Tint colour from hue angle, normalised around neutral grey.
    tint = np.array(
        [
            0.5 + 0.5 * np.cos(h),
            0.5 + 0.5 * np.cos(h - 2.0944),
            0.5 + 0.5 * np.cos(h + 2.0944),
        ],
        dtype=np.float32,
    )
    strength = sat / 100.0 * 0.35
    out = image + weight * strength * (tint - 0.5)
    if light:
        out = out + weight * (light / 100.0) * 0.3
    return np.clip(out, 0.0, 1.0)


def apply_color_grade(image: np.ndarray, grade: dict) -> np.ndarray:
    """Apply split-toning style colour grading to shadows and highlights.

    Args:
        grade: dict with optional "shadows_hsl" and "highlights_hsl",
            each [hue, saturation, lightness].
    """
    luma = image.mean(axis=2, keepdims=True)
    out = image
    if "shadows_hsl" in grade:
        hue, sat, light = grade["shadows_hsl"]
        w = np.clip(1.0 - luma * 2.0, 0.0, 1.0)
        out = _hsl_shift(out, w, hue, sat, light)
    if "highlights_hsl" in grade:
        hue, sat, light = grade["highlights_hsl"]
        w = np.clip(luma * 2.0 - 1.0, 0.0, 1.0)
        out = _hsl_shift(out, w, hue, sat, light)
    return out


def apply_grain(
    image: np.ndarray, amount: float, size: float, roughness: float,
    rng: Optional[np.random.Generator] = None,
) -> np.ndarray:
    """Add film grain.

    Args:
        amount: 0..100 grain strength.
        size: 0..100; larger values produce coarser grain clumps.
        roughness: 0..100; how uneven the grain field is.
        rng: optional numpy Generator for reproducible output.
    """
    if amount <= 0:
        return image
    rng = rng or np.random.default_rng()
    h, w = image.shape[:2]
    scale = max(1, int(1 + size / 25.0))
    # Round the coarse grid up so the upscaled field always covers the image,
    # even when h or w is not divisible by scale.
    gh, gw = -(-h // scale), -(-w // scale)
    noise = rng.normal(0.0, 1.0, (gh, gw, 1)).astype(np.float32)
    if scale > 1:
        noise = np.kron(noise, np.ones((scale, scale, 1), dtype=np.float32))
        noise = noise[:h, :w]
    if roughness > 0:
        fine = rng.normal(0.0, roughness / 100.0, (h, w, 1)).astype(np.float32)
        noise = noise + fine
    # Grain is most visible in midtones, suppressed in deep shadows/highlights.
    luma = image.mean(axis=2, keepdims=True)
    visibility = 1.0 - np.abs(luma - 0.5) * 1.6
    visibility = np.clip(visibility, 0.1, 1.0)
    strength = amount / 100.0 * 0.06
    return np.clip(image + noise * strength * visibility, 0.0, 1.0)


def apply_fade(image: np.ndarray, amount: float) -> np.ndarray:
    """Apply a matte fade by lifting blacks and compressing whites.

    Args:
        amount: 0..100; subtle values (3-10) emulate analog matte prints.
    """
    if amount <= 0:
        return image
    lift = amount / 100.0 * 0.25
    return np.clip(image * (1.0 - lift * 0.6) + lift, 0.0, 1.0)


def apply_black_white(image: np.ndarray, weights: Optional[list[float]] = None) -> np.ndarray:
    """Convert to monochrome using channel-mixer weights (defaults to Rec.709)."""
    w = np.asarray(weights or [0.2126, 0.7152, 0.0722], dtype=np.float32)
    w = w / max(w.sum(), 1e-6)
    mono = (image * w).sum(axis=2, keepdims=True)
    return np.repeat(np.clip(mono, 0.0, 1.0), 3, axis=2)


# ---------------------------------------------------------------------------
# Full pipeline
# ---------------------------------------------------------------------------

def convert_negative_to_positive(
    image: np.ndarray,
    preset: dict,
    seed: Optional[int] = None,
    film_base: Optional[list[float]] = None,
    tuning: Optional[dict] = None,
    orientation: Optional[dict] = None,
    straighten: bool = False,
) -> np.ndarray:
    """Convert a negative scan to a corrected positive using a preset.

    Args:
        image: RGB array; uint8, uint16 or float32 0..1 are accepted.
        preset: preset dict (see core.film_presets.BUILT_IN_PRESETS).
        seed: optional RNG seed so grain is reproducible (used by tests).
        film_base: optional manually sampled film-base colour [r, g, b]
            in 0..1. When given, the base is removed from the negative
            BEFORE inversion and the preset's own mask multipliers are
            skipped; the film preset look is applied after inversion.
        tuning: optional user output adjustments (see DEFAULT_TUNING)
            applied after the preset look.
        orientation: optional dict {"rotate": 0|90|180|270,
            "mirror": bool} applied as a final geometric transform.
        straighten: when True, auto-straighten the raw scan (deskew and
            crop to a clean rectangle) before anything else.

    Returns:
        float32 RGB array in 0..1.
    """
    img = _to_float(image)

    if straighten:
        img = auto_straighten(img)

    if orientation:
        img = apply_orientation(
            img, orientation.get("rotate", 0), orientation.get("mirror", False)
        )

    if film_base is not None:
        # Manual base removal on the negative, then invert. The preset's
        # orange_mask_correction is redundant once the real base is gone.
        img = apply_film_base_correction(img, film_base)
        img = invert(img)
    else:
        img = invert(img)
        img = apply_orange_mask_correction(
            img, preset.get("orange_mask_correction", [1.0, 1.0, 1.0])
        )

    wb = preset.get("white_balance", {})
    img = apply_white_balance(
        img, wb.get("temperature", 5500), wb.get("tint", 0)
    )

    img = apply_exposure(img, preset.get("exposure", 0.0))
    img = apply_contrast(img, preset.get("contrast", 0))
    img = apply_highlights_shadows(
        img, preset.get("highlights", 0), preset.get("shadows", 0)
    )
    img = apply_tone_curve(img, preset.get("tone_curve", {}))

    if preset.get("black_white"):
        img = apply_black_white(img, preset.get("bw_mix"))
    else:
        img = apply_color_grade(img, preset.get("color_grade", {}))

    grain = preset.get("grain", {})
    if grain.get("amount", 0) > 0:
        rng = np.random.default_rng(seed) if seed is not None else None
        img = apply_grain(
            img,
            grain.get("amount", 0),
            grain.get("size", 25),
            grain.get("roughness", 50),
            rng=rng,
        )

    img = apply_fade(img, preset.get("fade", 0))

    # User output tuning, applied on top of the finished preset look.
    img = apply_tuning(img, tuning)
    return img


def convert_file(
    input_path: Path,
    output_path: Path,
    preset: dict,
    fmt: str = "jpeg",
    jpeg_quality: int = 90,
    film_base: Optional[list[float]] = None,
    tuning: Optional[dict] = None,
    orientation: Optional[dict] = None,
    straighten: bool = False,
) -> None:
    """Load a negative file, convert it, and save the positive result."""
    img = load_image(input_path)
    positive = convert_negative_to_positive(
        img, preset, film_base=film_base, tuning=tuning,
        orientation=orientation, straighten=straighten,
    )
    save_image(positive, output_path, fmt=fmt, jpeg_quality=jpeg_quality)


def _to_float(image: np.ndarray) -> np.ndarray:
    """Normalise any supported input dtype to float32 0..1 RGB."""
    if image.ndim == 2:
        image = np.repeat(image[..., None], 3, axis=2)
    if image.shape[2] == 4:
        image = image[..., :3]
    if image.dtype == np.uint8:
        return image.astype(np.float32) / 255.0
    if image.dtype == np.uint16:
        return image.astype(np.float32) / 65535.0
    return np.clip(image.astype(np.float32), 0.0, 1.0)
