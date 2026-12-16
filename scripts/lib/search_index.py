"""검색 인덱스 읽기 (빌드 결과 data/v2/search/*.json → 예전 search.json 과 같은 행 모양).

빌드는 검색 인덱스를 명화(paintings)·사진(photos) 두 파일로 나누고 작가·미술관·썸네일 주소를 사전으로 줄여 저장한다.
수집·보강 스크립트는 이 함수로 예전과 같은 [id, title, title_en, artist, artist_en, thumb, museum] 행을 받는다.
"""
from __future__ import annotations

import json
from pathlib import Path


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def unpack(idx: dict) -> list[list]:
    if not idx:
        return []
    if idx.get("v") != 2:
        return idx.get("rows") or []
    out = []
    for r in idx.get("rows") or []:
        a, a_en = (idx["artists"][r[3]] + ["", ""])[:2]
        rest = r[6] or ""
        if "*" in rest:
            seg = rest.split("/")
            rest = rest.replace("*", seg[-2] if len(seg) >= 2 else "", 1)
        out.append([r[0], r[1], r[2], a, a_en, idx["prefixes"][r[5]] + rest, idx["museums"][r[4]]])
    return out


def load_rows(root: Path, parts=("paintings", "photos")) -> list[list]:
    """data/v2/search/<part>.json 을 순서대로 합친다. 새 인덱스가 없으면 예전 data/v2/search.json."""
    rows: list[list] = []
    found = False
    for part in parts:
        idx = _read(root / "data" / "v2" / "search" / f"{part}.json")
        if idx is not None:
            found = True
            rows += unpack(idx)
    if not found:
        rows = unpack(_read(root / "data" / "v2" / "search.json") or {})
    return rows
