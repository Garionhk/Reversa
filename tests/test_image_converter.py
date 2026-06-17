"""Unit tests for core.image_converter."""

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.image_converter import (
    DEFAULT_TUNING,
    apply_black_white,
    apply_color_gains,
    apply_contrast,
    apply_exposure,
    apply_fade,
    apply_film_base_correction,
    apply_gamma,
    apply_grain,
    apply_orange_mask_correction,
    apply_orientation,
    auto_straighten,
    apply_saturation,
    apply_tone_curve,
    apply_tuning,
    apply_white_balance,
    convert_negative_to_positive,
    invert,
    load_image,
    save_image,
)
from core.film_presets import BUILT_IN_PRESETS


@pytest.fixture
def gradient() -> np.ndarray:
    """A 32x32 RGB gradient image in 0..1."""
    ramp = np.linspace(0.0, 1.0, 32, dtype=np.float32)
    img = np.repeat(ramp[None, :, None], 32, axis=0)
    return np.repeat(img, 3, axis=2)


def test_invert_roundtrip(gradient):
    assert np.allclose(invert(invert(gradient)), gradient)


def test_invert_extremes():
    black = np.zeros((4, 4, 3), dtype=np.float32)
    assert np.allclose(invert(black), 1.0)


def test_orange_mask_correction_neutralises_base():
    base = np.full((4, 4, 3), 0.5, dtype=np.float32)
    base *= np.array([1.0, 0.72, 0.45], dtype=np.float32)
    corrected = apply_orange_mask_correction(base, [1.0, 0.72, 0.45])
    assert np.allclose(corrected, 0.5, atol=1e-5)


def test_film_base_correction_neutralises_base():
    """The sampled base colour must map to pure white on the negative."""
    base = [0.88, 0.55, 0.30]
    neg = np.full((4, 4, 3), base, dtype=np.float32)
    corrected = apply_film_base_correction(neg, base)
    assert np.allclose(corrected, 1.0, atol=1e-5)
    # ...so it becomes black after inversion.
    assert np.allclose(invert(corrected), 0.0, atol=1e-5)


def test_convert_with_film_base_maps_base_to_shadows():
    """With a manual base, base-coloured areas become deep shadows."""
    base = [0.88, 0.55, 0.30]
    neg = np.full((8, 8, 3), base, dtype=np.float32)
    out = convert_negative_to_positive(neg, {}, seed=0, film_base=base)
    assert out.max() < 0.05


def test_convert_with_film_base_skips_preset_mask(gradient):
    """Manual base path must ignore the preset's mask multipliers."""
    negative = invert(gradient)
    preset = {"orange_mask_correction": [1.0, 0.5, 0.25]}
    with_base = convert_negative_to_positive(
        negative, preset, seed=0, film_base=[1.0, 1.0, 1.0]
    )
    # A neutral white base + skipped multipliers = plain inversion.
    assert np.allclose(with_base, gradient, atol=1e-5)


def test_convert_film_base_runs_with_all_presets(gradient):
    negative = invert(gradient * np.array([0.9, 0.7, 0.5], dtype=np.float32))
    for preset in BUILT_IN_PRESETS.values():
        out = convert_negative_to_positive(
            negative, preset, seed=0, film_base=[0.9, 0.7, 0.5]
        )
        assert out.shape == gradient.shape
        assert np.isfinite(out).all()


def _warp_frame_onto_canvas(dst_quad, canvas_size=(600, 800)):
    """Render a textured 3:2 frame as the given quad on a dark canvas."""
    content = np.full((400, 600, 3), 0.3, dtype=np.float32)
    for x in range(0, 600, 60):
        content[:, x:x + 30] = 0.85
    for y in range(0, 400, 50):
        content[y:y + 10, :] = 0.6
    src = np.array([[0, 0], [600, 0], [600, 400], [0, 400]], np.float32)
    matrix = cv2.getPerspectiveTransform(src, np.asarray(dst_quad, np.float32))
    h, w = canvas_size
    warped = cv2.warpPerspective((content * 255).astype(np.uint8), matrix, (w, h))
    return warped.astype(np.float32) / 255.0


def test_auto_straighten_corrects_trapezoid():
    """A keystoned frame is warped back to an axis-aligned rectangle."""
    canvas = _warp_frame_onto_canvas([[120, 60], [680, 60], [600, 540], [200, 540]])
    out = auto_straighten(canvas)
    # Vertical stripes become truly vertical -> many clean column transitions.
    band = out[out.shape[0] // 3: 2 * out.shape[0] // 3].mean(axis=2).mean(axis=0)
    transitions = int(np.sum(np.abs(np.diff((band > 0.45).astype(int)))))
    assert transitions >= 12
    # Cropped tightly to the frame: corners are no longer dark background.
    assert out[:5, :5].mean() > 0.15


def test_auto_straighten_corrects_rotation():
    """A rotated frame is leveled (its content fills the output rectangle)."""
    canvas = _warp_frame_onto_canvas([[180, 120], [600, 60], [660, 470], [240, 540]])
    out = auto_straighten(canvas)
    assert out.ndim == 3 and out.shape[2] == 3
    assert out[:5, :5].mean() > 0.15  # frame content, not black border


def test_auto_straighten_no_frame_is_safe():
    """A full-frame texture with no detectable frame returns a valid image."""
    img = np.random.default_rng(0).random((300, 450, 3)).astype(np.float32)
    out = auto_straighten(img)
    assert out.ndim == 3 and out.shape[2] == 3
    assert np.isfinite(out).all()


def test_convert_with_straighten_runs():
    canvas = _warp_frame_onto_canvas([[120, 60], [680, 60], [600, 540], [200, 540]])
    out = convert_negative_to_positive(
        canvas, BUILT_IN_PRESETS["Kodak Portra 400"], seed=0, straighten=True
    )
    assert out.ndim == 3 and np.isfinite(out).all()


def test_orientation_identity(gradient):
    assert apply_orientation(gradient, 0, False) is gradient


def test_orientation_90_swaps_dimensions():
    img = np.zeros((10, 20, 3), dtype=np.float32)
    out = apply_orientation(img, 90)
    assert out.shape == (20, 10, 3)


def test_orientation_180_is_double_flip():
    img = np.random.default_rng(0).random((6, 8, 3)).astype(np.float32)
    assert np.array_equal(apply_orientation(img, 180), img[::-1, ::-1])


def test_orientation_90_then_270_roundtrips():
    img = np.random.default_rng(1).random((6, 8, 3)).astype(np.float32)
    once = apply_orientation(img, 90)
    back = apply_orientation(once, 270)
    assert np.array_equal(back, img)


def test_orientation_mirror_is_fliplr():
    img = np.random.default_rng(2).random((5, 7, 3)).astype(np.float32)
    assert np.array_equal(apply_orientation(img, 0, mirror=True), np.fliplr(img))


def test_orientation_90_clockwise_corner_mapping():
    # Top-left pixel must move to the top-right after a clockwise turn.
    img = np.zeros((4, 4, 3), dtype=np.float32)
    img[0, 0] = [1.0, 0.0, 0.0]
    out = apply_orientation(img, 90)
    assert np.allclose(out[0, -1], [1.0, 0.0, 0.0])


def test_convert_orientation_rotates_output():
    neg = invert(np.zeros((10, 20, 3), dtype=np.float32))
    out = convert_negative_to_positive(
        neg, BUILT_IN_PRESETS["Kodak Portra 400"], seed=0,
        orientation={"rotate": 90, "mirror": False},
    )
    assert out.shape == (20, 10, 3)


def test_convert_orientation_none_unchanged(gradient):
    neg = invert(gradient)
    a = convert_negative_to_positive(neg, BUILT_IN_PRESETS["Fuji Velvia 50"], seed=0)
    b = convert_negative_to_positive(
        neg, BUILT_IN_PRESETS["Fuji Velvia 50"], seed=0,
        orientation={"rotate": 0, "mirror": False},
    )
    assert np.array_equal(a, b)


def test_gamma_identity(gradient):
    assert apply_gamma(gradient, 1.0) is gradient


def test_gamma_brightens_midtones():
    mid = np.full((2, 2, 3), 0.5, dtype=np.float32)
    assert apply_gamma(mid, 2.0).mean() > 0.5


def test_saturation_zero_is_greyscale():
    img = np.array([[[0.8, 0.2, 0.1]]], dtype=np.float32)
    out = apply_saturation(img, 0.0)
    assert np.allclose(out[..., 0], out[..., 1])
    assert np.allclose(out[..., 1], out[..., 2])


def test_saturation_identity(gradient):
    assert apply_saturation(gradient, 1.0) is gradient


def test_color_gains_apply_per_channel():
    img = np.full((2, 2, 3), 0.4, dtype=np.float32)
    out = apply_color_gains(img, red=1.5, green=1.0, blue=0.5)
    assert np.allclose(out[..., 0], 0.6, atol=1e-5)
    assert np.allclose(out[..., 1], 0.4, atol=1e-5)
    assert np.allclose(out[..., 2], 0.2, atol=1e-5)


def test_temperature_warm_boosts_red_cuts_blue():
    img = np.full((2, 2, 3), 0.5, dtype=np.float32)
    out = apply_color_gains(img, temperature=100.0)
    assert out[0, 0, 0] > 0.5
    assert out[0, 0, 2] < 0.5


def test_apply_tuning_neutral_is_noop(gradient):
    assert np.allclose(apply_tuning(gradient, dict(DEFAULT_TUNING)), gradient)


def test_apply_tuning_none_is_identity(gradient):
    assert apply_tuning(gradient, None) is gradient


def test_convert_with_tuning_changes_output(gradient):
    negative = invert(gradient)
    preset = BUILT_IN_PRESETS["Kodak Portra 400"]
    base = convert_negative_to_positive(negative, preset, seed=0)
    tuned = convert_negative_to_positive(
        negative, preset, seed=0,
        tuning={**DEFAULT_TUNING, "exposure": 1.0, "saturation": 150.0},
    )
    assert not np.allclose(base, tuned)
    assert tuned.mean() > base.mean()  # +1 stop exposure brightens


def test_convert_neutral_tuning_matches_no_tuning(gradient):
    negative = invert(gradient)
    preset = BUILT_IN_PRESETS["Fuji Velvia 50"]
    a = convert_negative_to_positive(negative, preset, seed=0)
    b = convert_negative_to_positive(
        negative, preset, seed=0, tuning=dict(DEFAULT_TUNING)
    )
    assert np.allclose(a, b)


def test_white_balance_neutral_is_identity(gradient):
    out = apply_white_balance(gradient, 5500, 0)
    assert np.allclose(out, gradient, atol=1e-6)


def test_white_balance_warm_boosts_red(gradient):
    out = apply_white_balance(gradient, 6500, 0)
    mid = gradient[16, 16]
    assert out[16, 16, 0] > mid[0]
    assert out[16, 16, 2] < mid[2]


def test_exposure_zero_is_identity(gradient):
    assert apply_exposure(gradient, 0.0) is gradient


def test_exposure_one_stop_doubles():
    img = np.full((2, 2, 3), 0.25, dtype=np.float32)
    assert np.allclose(apply_exposure(img, 1.0), 0.5, atol=1e-6)


def test_contrast_preserves_midgrey():
    mid = np.full((2, 2, 3), 0.5, dtype=np.float32)
    assert np.allclose(apply_contrast(mid, 50), 0.5, atol=1e-6)


def test_contrast_increases_spread(gradient):
    out = apply_contrast(gradient, 50)
    assert out.max() - out.min() >= gradient.max() - gradient.min()


def test_tone_curve_identity(gradient):
    curves = {"r": [[0, 0], [255, 255]], "g": [[0, 0], [255, 255]],
              "b": [[0, 0], [255, 255]]}
    out = apply_tone_curve(gradient, curves)
    assert np.allclose(out, gradient, atol=1 / 255 + 1e-6)


def test_tone_curve_lifts_channel(gradient):
    curves = {"b": [[0, 40], [255, 255]]}
    out = apply_tone_curve(gradient, curves)
    assert out[0, 0, 2] > gradient[0, 0, 2]
    assert np.allclose(out[..., 0], gradient[..., 0])  # red untouched


def test_grain_reproducible_with_seed(gradient):
    rng1 = np.random.default_rng(42)
    rng2 = np.random.default_rng(42)
    a = apply_grain(gradient, 30, 25, 50, rng=rng1)
    b = apply_grain(gradient, 30, 25, 50, rng=rng2)
    assert np.array_equal(a, b)


def test_grain_zero_amount_is_identity(gradient):
    assert apply_grain(gradient, 0, 25, 50) is gradient


@pytest.mark.parametrize("shape", [(769, 1200), (768, 1199), (33, 47), (5, 5)])
@pytest.mark.parametrize("size", [25, 35, 50, 100])
def test_grain_handles_dimensions_not_divisible_by_scale(shape, size):
    """Regression: odd image sizes must not break coarse-grain upscaling."""
    img = np.full((*shape, 3), 0.5, dtype=np.float32)
    out = apply_grain(img, 30, size, 50, rng=np.random.default_rng(0))
    assert out.shape == img.shape


def test_fade_lifts_blacks():
    black = np.zeros((2, 2, 3), dtype=np.float32)
    out = apply_fade(black, 20)
    assert out.min() > 0.0


def test_black_white_output_is_grey(gradient):
    tinted = gradient * np.array([1.0, 0.8, 0.6], dtype=np.float32)
    out = apply_black_white(tinted)
    assert np.allclose(out[..., 0], out[..., 1])
    assert np.allclose(out[..., 1], out[..., 2])


@pytest.mark.parametrize("name", list(BUILT_IN_PRESETS.keys()))
def test_all_builtin_presets_run(name, gradient):
    """Every built-in preset converts a negative without error or NaN."""
    negative = invert(gradient)
    out = convert_negative_to_positive(negative, BUILT_IN_PRESETS[name], seed=0)
    assert out.shape == gradient.shape
    assert out.dtype == np.float32
    assert np.isfinite(out).all()
    assert out.min() >= 0.0 and out.max() <= 1.0


def test_convert_accepts_uint8(gradient):
    arr8 = (gradient * 255).astype(np.uint8)
    out = convert_negative_to_positive(arr8, BUILT_IN_PRESETS["Kodak Portra 400"], seed=0)
    assert out.dtype == np.float32
    assert out.min() >= 0.0 and out.max() <= 1.0


def test_bw_preset_produces_monochrome(gradient):
    negative = invert(gradient * np.array([0.9, 0.7, 0.5], dtype=np.float32))
    preset = dict(BUILT_IN_PRESETS["Ilford HP5 B&W"])
    preset["grain"] = {"amount": 0}  # grain would decorrelate channels
    out = convert_negative_to_positive(negative, preset, seed=0)
    assert np.allclose(out[..., 0], out[..., 1], atol=1e-5)


def test_save_and_load_roundtrip(tmp_path, gradient):
    for fmt, ext in [("jpeg", ".jpg"), ("png", ".png"), ("tiff", ".tif")]:
        dest = tmp_path / f"out{ext}"
        save_image(gradient, dest, fmt=fmt)
        assert dest.exists()
        loaded = load_image(dest)
        assert loaded.shape == gradient.shape
        tolerance = 0.05 if fmt == "jpeg" else 0.01
        assert np.allclose(loaded, gradient, atol=tolerance)


def test_load_image_rejects_unknown_extension(tmp_path):
    bogus = tmp_path / "file.xyz"
    bogus.write_bytes(b"not an image")
    with pytest.raises(ValueError):
        load_image(bogus)
