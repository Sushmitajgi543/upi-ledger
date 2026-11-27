from functools import lru_cache

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError


class UnreadableImage(Exception):
    pass


@lru_cache(maxsize=1)
def _engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def group_rows(boxes: list) -> list[str]:
    items = []
    for points, text, _ in boxes:
        ys = [p[1] for p in points]
        items.append(((min(ys) + max(ys)) / 2, max(ys) - min(ys), min(p[0] for p in points), text))
    rows: list[list] = []
    for item in sorted(items):
        if rows and abs(item[0] - rows[-1][0][0]) < item[1] * 0.5:
            rows[-1].append(item)
        else:
            rows.append([item])
    return [" ".join(i[3] for i in sorted(row, key=lambda i: i[2])) for row in rows]


def read(path: str) -> tuple[list[str], float]:
    try:
        with Image.open(path) as image:
            pixels = np.array(ImageOps.exif_transpose(image).convert("RGB"))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise UnreadableImage(str(exc)) from exc
    boxes, _ = _engine()(pixels[:, :, ::-1])
    if not boxes:
        return [], 0.0
    return group_rows(boxes), sum(float(b[2]) for b in boxes) / len(boxes)
