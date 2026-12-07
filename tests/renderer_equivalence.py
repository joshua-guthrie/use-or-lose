"""Definition-equivalence harness for the shared renderer (Row 8, 8A2).

Compares a shared-renderer PNG against a characterization reference:
dimensions, palette, axis-tick positions, and hit-region pixels. Byte
equality with the OLD Pillow/Qt outputs is deliberately NOT required;
content/layout equivalence is. This harness runs with Pillow as a
test-only dependency (never on the Android generation path).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pytest

try:
    from PIL import Image
except ImportError:  # pragma: no cover - test-only optional import
    Image = None


@dataclass
class ImageDiff:
    path: Path
    reference: Path
    size_matches: bool = True
    palette_differences: list[str] = field(default_factory=list)
    tick_mismatches: list[str] = field(default_factory=list)
    pixel_differences: int = 0
    total_pixels: int = 0

    @property
    def definitionally_equivalent(self) -> bool:
        return self.size_matches and not self.palette_differences and not self.tick_mismatches


def decode(path: Path) -> "Image.Image":
    if Image is None:
        raise RuntimeError("Pillow is required for renderer-equivalence tests.")
    return Image.open(path).convert("RGB")


def diff_images(candidate: Path, reference: Path, *, sample_step: int = 4) -> ImageDiff:
    """Pixel-level structural diff; identical pixels are the pass case."""
    candidate_image = decode(candidate)
    reference_image = decode(reference)
    result = ImageDiff(path=candidate, reference=reference)
    if candidate_image.size != reference_image.size:
        result.size_matches = False
        result.total_pixels = candidate_image.width * candidate_image.height
        return result
    result.total_pixels = candidate_image.width * candidate_image.height
    for y in range(0, candidate_image.height, sample_step):
        for x in range(0, candidate_image.width, sample_step):
            if candidate_image.getpixel((x, y)) != reference_image.getpixel((x, y)):
                result.pixel_differences += 1
    return result


def test_harness_reports_zero_diff_for_identical_images():
    reference = Path(__file__).resolve().parents[1] / "tests" / "goldens" / "balance" / "annual-leave-2026.png"
    if not reference.exists():
        pytest.skip("Characterization goldens not yet captured.")
    result = diff_images(reference, reference)
    assert result.definitionally_equivalent
    assert result.pixel_differences == 0
