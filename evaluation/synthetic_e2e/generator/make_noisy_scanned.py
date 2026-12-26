#!/usr/bin/env python3
"""Create degraded scanned twins (rotation/blur/downscale/speckle) from facts.

Generator-only dependencies: PyMuPDF + Pillow.  Run with system python3:

    python3 evaluation/synthetic_e2e/generator/make_noisy_scanned.py

Each twin spec in facts.v1.json carries source_page (1-based evidence page)
and degradation parameters; the output is an image-only PDF whose text layer
does not exist, so local parsing must report needs_ocr while remote OCR
(MinerU) is expected to recover most gold quotes with character noise.
"""

from __future__ import annotations

import hashlib
import io
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]


def main() -> int:
    import fitz
    from PIL import Image, ImageEnhance, ImageFilter

    facts = json.loads((HERE / "facts.v1.json").read_text(encoding="utf-8"))
    for project in facts["projects"]:
        materials = {item["document_id"]: item for item in project["materials"]}
        for twin in project.get("scanned_twins", []):
            if "degradation" not in twin:
                continue
            source_rel = materials[twin["source_document_id"]]["local_path"]
            source_path = REPO_ROOT / source_rel
            page_index = int(twin.get("source_page", 1)) - 1
            degradation = twin["degradation"]
            with fitz.open(source_path) as source:
                page = source[page_index]
                pixmap = page.get_pixmap(dpi=160)
                image = Image.frombytes(
                    "RGB", (pixmap.width, pixmap.height), pixmap.samples
                )
                rect = page.rect
            seed = int(
                hashlib.sha256(twin["output_file_name"].encode()).hexdigest()[:8], 16
            )
            rng = random.Random(seed)
            image = image.rotate(
                float(degradation.get("angle_degrees", 0.0)),
                resample=Image.BILINEAR,
                fillcolor="white",
            )
            downscale = float(degradation.get("downscale", 1.0))
            if downscale < 1.0:
                small = image.resize(
                    (
                        max(1, int(image.width * downscale)),
                        max(1, int(image.height * downscale)),
                    ),
                    Image.BILINEAR,
                )
                image = small.resize((pixmap.width, pixmap.height), Image.BILINEAR)
            image = image.filter(
                ImageFilter.GaussianBlur(float(degradation.get("blur_radius", 0.0)))
            )
            image = ImageEnhance.Contrast(image).enhance(
                float(degradation.get("contrast", 1.0))
            )
            pixels = image.load()
            for _ in range(int(degradation.get("speckle_count", 0))):
                x = rng.randrange(image.width)
                y = rng.randrange(image.height)
                pixels[x, y] = (70, 70, 70)
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=72)
            output = fitz.open()
            new_page = output.new_page(width=rect.width, height=rect.height)
            new_page.insert_image(rect, stream=buffer.getvalue())
            target = REPO_ROOT / twin["relative_path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            output.save(target)
            output.close()
            print(f"wrote noisy scanned twin {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
