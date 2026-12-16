"""RULE #74 이미지 처리: 정방향 회전 → 긴 변 2400px 고화질 WebP + 480px 썸네일, SHA-256 이름."""
from __future__ import annotations

import hashlib
import io


def to_webp(raw: bytes, max_edge: int, quality: int) -> tuple[bytes, int, int]:
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(raw)) as im:
        im = ImageOps.exif_transpose(im)
        has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
        im = im.convert("RGBA" if has_alpha else "RGB")
        w, h = im.size
        if max(w, h) > max_edge:
            s = max_edge / float(max(w, h))
            im = im.resize((max(1, round(w * s)), max(1, round(h * s))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="WEBP", quality=quality, method=6)
        return buf.getvalue(), im.size[0], im.size[1]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_webp(raw: bytes) -> bool:
    return raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
