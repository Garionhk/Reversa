"""Unit tests for core.batch_processor and core.film_presets."""

import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.batch_processor import BatchProcessor, collect_files
from core.film_presets import BUILT_IN_PRESETS, PresetManager


@pytest.fixture
def negatives_dir(tmp_path) -> Path:
    """A folder with three small fake negative JPEGs and one corrupt file."""
    src = tmp_path / "negatives"
    src.mkdir()
    rng = np.random.default_rng(0)
    for i in range(3):
        arr = (rng.random((24, 24, 3)) * 255).astype(np.uint8)
        Image.fromarray(arr).save(src / f"neg_{i}.jpg")
    (src / "broken.jpg").write_bytes(b"this is not a jpeg")
    return src


def test_collect_files_expands_folders_and_dedupes(negatives_dir):
    files = collect_files([negatives_dir, negatives_dir / "neg_0.jpg"])
    names = [f.name for f in files]
    assert names.count("neg_0.jpg") == 1
    assert len(files) == 4  # 3 valid + 1 corrupt (filtered later, not here)


def test_collect_files_ignores_unsupported(tmp_path):
    (tmp_path / "notes.txt").write_text("hi")
    assert collect_files([tmp_path]) == []


def test_batch_run_skips_corrupt_files(negatives_dir, tmp_path):
    out = tmp_path / "out"
    files = collect_files([negatives_dir])
    proc = BatchProcessor(
        files, BUILT_IN_PRESETS["Kodak Portra 400"], out,
        options={"format": "jpeg", "jpeg_quality": 85},
    )
    progress: list[tuple[int, int, str]] = []
    result = proc.run(progress_callback=lambda c, t, f: progress.append((c, t, f)))

    assert result.total == 4
    assert result.succeeded == 3
    assert result.failed == 1
    assert not result.cancelled
    assert "broken.jpg" in result.errors[0][0]
    assert len(progress) == 4
    assert sorted(p.name for p in out.glob("*.jpg")) == [
        "neg_0_positive.jpg", "neg_1_positive.jpg", "neg_2_positive.jpg",
    ]
    assert (out / "conversion_log.txt").exists()


def test_batch_cancel_stops_early(negatives_dir, tmp_path):
    files = collect_files([negatives_dir])
    proc = BatchProcessor(files, BUILT_IN_PRESETS["Kodak Gold 200"], tmp_path / "out")
    proc.cancel()
    result = proc.run()
    assert result.cancelled
    assert result.succeeded == 0


def test_output_naming_respects_format(tmp_path):
    proc = BatchProcessor(
        [Path("/x/IMG_001.CR2")], {}, tmp_path, options={"format": "tiff"}
    )
    assert proc.output_path_for(Path("/x/IMG_001.CR2")).name == "IMG_001_positive.tif"


# -- PresetManager -----------------------------------------------------------

def test_preset_manager_builtins_are_readonly(tmp_path):
    pm = PresetManager(tmp_path / "custom.json")
    assert not pm.save_custom("Kodak Portra 400", {})
    assert pm.is_builtin("Kodak Portra 400")


def test_preset_duplicate_and_delete(tmp_path):
    pm = PresetManager(tmp_path / "custom.json")
    name = pm.duplicate("Fuji Velvia 50")
    assert name == "Fuji Velvia 50 Copy"
    assert not pm.is_builtin(name)
    assert pm.get(name)["contrast"] == BUILT_IN_PRESETS["Fuji Velvia 50"]["contrast"]
    assert pm.delete_custom(name)
    assert pm.get(name) is None


def test_preset_persistence_roundtrip(tmp_path):
    path = tmp_path / "custom.json"
    pm1 = PresetManager(path)
    pm1.save_custom("My Look", {"contrast": 5})
    pm2 = PresetManager(path)
    assert pm2.get("My Look") == {"contrast": 5}


def test_preset_export_import(tmp_path):
    pm = PresetManager(tmp_path / "custom.json")
    dest = tmp_path / "portra.json"
    assert pm.export_preset("Kodak Portra 400", dest)
    imported = pm.import_preset(dest)
    assert imported == "Kodak Portra 400 (2)"  # name collision auto-suffixed
    assert pm.get(imported)["fade"] == BUILT_IN_PRESETS["Kodak Portra 400"]["fade"]


def test_preset_get_returns_copy(tmp_path):
    pm = PresetManager(tmp_path / "custom.json")
    p = pm.get("Kodak Portra 400")
    p["contrast"] = 999
    assert BUILT_IN_PRESETS["Kodak Portra 400"]["contrast"] != 999
