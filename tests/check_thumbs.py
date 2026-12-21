"""카드 썸네일 해상도 점검 — 테마·미술관·컬렉션·시대 카드가 2배 화면에서 흐리거나 비지 않는지.

기본(오프라인, PR 검사): 빌드 결과(facets.json · eras.json)만 보고
  - 저장소 사본(assets/thumbs)은 실제 픽셀 크기로, 원격 주소는 화면이 해상도를 올려 받을 수 있는 원천인지로 판정
  - 시카고 IIIF(브라우저에서 자주 403 → 빈 카드) · 파노라마(납작해서 카드에서 흐려짐)는 실패
--net: 실제로 받아서 픽셀 크기를 잰다 (카드 폭 300px × 2배 기준, 손으로 돌리는 감사용)

목표: 카드 한 장이 2배 화면에서 600px 폭 이상 (큰 미술관 카드는 900px)
"""
from __future__ import annotations

import io
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "v2"
NEED = 600        # 일반 카드 (css 240~300px × 2)
NEED_LG = 900     # 큰 카드 (미술관 · css 340~460px × 2)
RESIZABLE = re.compile(r"upload\.wikimedia\.org/wikipedia/commons/thumb/|images\.unsplash\.com/|\.r2\.dev/(thumbnails|featured/thumbs)/|images-assets\.nasa\.gov/")
BIG_ENOUGH = re.compile(r"\.r2\.dev/(uhd|featured)/[^/]+\.webp$|\.r2\.dev/att/v1/blobs/|images\.metmuseum\.org/CRDImages/.+/(web-large|original)/|clevelandart\.org/.+_(web|print)\.jpg$")


def cards():
    f = json.loads((OUT / "facets.json").read_text(encoding="utf-8"))
    eras = json.loads((OUT / "eras.json").read_text(encoding="utf-8")) if (OUT / "eras.json").exists() else {}
    for t in f.get("themes") or []:
        yield "테마", t, NEED
    for m in f.get("museums") or []:
        if m.get("minor"):
            continue  # 소장품이 적은 곳은 카드가 아니라 이름 칩으로만 보인다 (썸네일 없음)
        yield "미술관", m, NEED_LG
    for c in f.get("collections") or []:
        yield "컬렉션", c, NEED
    for e in eras.get("eras") or []:
        yield "시대", e, NEED


def offline():
    idx = json.loads((ROOT / "assets/thumbs/index.json").read_text(encoding="utf-8")) if (ROOT / "assets/thumbs/index.json").exists() else {"files": {}}
    by_path = {v["path"]: v for v in idx["files"].values()}
    sc = ROOT / "assets/sculpt/index.json"   # 조각 자체 보관본(selfhost_sculptures.py)이 적어 두는 가로·세로
    if sc.exists():
        for fn, wh in json.loads(sc.read_text(encoding="utf-8")).items():
            by_path["assets/sculpt/" + fn] = wh
    bad, warn, ok = [], [], 0
    for kind, e, need in cards():
        u = e.get("thumb") or ""
        name = f'{kind} · {e.get("name")}'
        if not u:
            bad.append(f"{name}: 썸네일 없음"); continue
        if "artic.edu/iiif" in u:
            bad.append(f"{name}: 시카고 IIIF 주소 — 브라우저에서 막혀 빈 카드가 될 수 있음 ({u[:80]})"); continue
        r = e.get("r")
        if r and (r > 2.2 or r < 0.45):
            bad.append(f"{name}: 비율 {r} — 카드에서 띠처럼 흐려짐"); continue
        if u.startswith("assets/"):
            v = by_path.get(u)
            if not v or not (ROOT / u).exists():
                bad.append(f"{name}: 저장소 썸네일 파일 없음 ({u})"); continue
            eff = min(v["w"], v["h"] * 4 / 3)   # 4:3 카드로 잘랐을 때의 폭
            if eff < need:
                (bad if eff < need * 0.75 else warn).append(f"{name}: {v['w']}×{v['h']} (카드 폭 {int(eff)}px < {need}px)")
                continue
            ok += 1; continue
        if RESIZABLE.search(u) or BIG_ENOUGH.search(u):
            ok += 1; continue
        warn.append(f"{name}: 크기를 알 수 없는 원천 ({u[:80]})")
    return ok, warn, bad


def eff_url(u: str) -> str:
    """화면(core.js sized) 과 같은 규칙으로 300px 카드 × 2배 에 받을 주소."""
    if u.startswith("assets/"):
        return u
    m = re.match(r"(.+/)(\d+)px-([^/]+)$", u)
    if "upload.wikimedia.org" in u and m:
        return f"{m[1]}960px-{m[3]}"
    if "images.unsplash.com" in u:
        return re.sub(r"([?&])w=\d+", r"\1w=700", u)
    u = u.replace("/thumbnails/", "/uhd/") if ".r2.dev/thumbnails/" in u else u
    u = u.replace("/featured/thumbs/", "/featured/") if ".r2.dev/featured/thumbs/" in u else u
    return u.replace("~small.jpg", "~medium.jpg")


def net():
    from PIL import Image
    rows = []
    for kind, e, need in cards():
        u = eff_url(e.get("thumb") or "")
        try:
            if u.startswith("assets/"):
                im = Image.open(ROOT / u)
            else:
                req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 letsart-thumb-audit"})
                im = Image.open(io.BytesIO(urllib.request.urlopen(req, timeout=30).read()))
            w, h = im.size
            eff = min(w, h * 4 / 3)
            rows.append((eff >= need, f'{kind} · {e.get("name")}: {w}×{h} (카드 폭 {int(eff)}px / 목표 {need})'))
        except Exception as ex:  # noqa: BLE001
            rows.append((False, f'{kind} · {e.get("name")}: 받지 못함 {ex}'))
    for good, line in rows:
        print(("  ✓ " if good else "  ✗ ") + line)
    bad = sum(1 for g, _ in rows if not g)
    print(f"실측 {len(rows)}장 중 목표 미달 {bad}장")
    return bad


if __name__ == "__main__":
    if "--net" in sys.argv:
        sys.exit(1 if net() else 0)
    ok, warn, bad = offline()
    for w in warn:
        print("  … " + w)
    for b in bad:
        print("  ✗ " + b)
    print(f"카드 썸네일 점검: 통과 {ok} · 경고 {len(warn)} · 실패 {len(bad)}")
    sys.exit(1 if bad else 0)
