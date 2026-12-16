"""취향 분석·맞춤 추천용 작품 색인 (data/v2/taste.json) — 네트워크 없음.

좋아요한 작품의 공통점(장르·시대·매체·주제·색감·작가)을 견줄 수 있도록
추천 후보 작품을 골라 한 파일로 압축한다. 화면(taste.html)은 이 파일 하나만 받아
취향 지도와 추천을 브라우저에서 계산한다 (서버 저장은 좋아요만).

- 후보: 큐레이션(명작·오늘의 명작·mix)·테마·시대·주제·미술관 목록의 작품
- 고르는 기준: 공개 이용조건 · 화면에서 막히지 않는 이미지 · 도슨트/큐레이션 표시 ·
  인물 초점 · 카드 비율, 그리고 장르·미술관이 한쪽으로 몰리지 않게 상한
- 색감은 이미 받아 둔 대표색(data/enrich/palettes.json)에서 계산한다 (새 수집 없음)
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

MAX_ITEMS = 3200          # 후보 상한 (파일 크기와 계산 시간의 균형)
PER_GENRE = 900           # 장르 하나가 후보를 독차지하지 않게
PER_MUSEUM = 90

ERAS = [
    ("고대·중세", -4000, 1399),
    ("르네상스", 1400, 1599),
    ("바로크·17세기", 1600, 1699),
    ("18세기", 1700, 1799),
    ("19세기 전반", 1800, 1869),
    ("인상주의·후기인상", 1870, 1899),
    ("20세기 전반", 1900, 1949),
    ("현대", 1950, 2100),
    ("연대 미상", 2101, 9999),
]

MEDIA = [
    ("유화", r"oil on|oil,|oil\b|유화|유채"),
    ("수채·과슈", r"watercolou?r|gouache|aquarelle|수채"),
    ("템페라·프레스코", r"tempera|fresco|frescoes|프레스코|템페라"),
    ("판화·에칭", r"etching|engraving|lithograph|woodcut|woodblock|drypoint|aquatint|mezzotint|print\b|prints\b|판화|석판|목판|동판"),
    ("드로잉·데생", r"drawing|pencil|charcoal|chalk|crayon|pastel|ink on|ink and|graphite|sketch|데생|드로잉|연필|먹|수묵|묵"),
    ("조각", r"marble|bronze|sculpture|terracotta|alabaster|carved|carving|석고|청동|조각|목조|불상"),
    ("사진", r"photograph|albumen|gelatin silver|daguerreotype|chromogenic|사진|은염"),
    ("도자·공예", r"porcelain|ceramic|pottery|earthenware|stoneware|jade|lacquer|cloisonn|enamel|glass|metalwork|silver|gold\b|gilt|도자|자기|청자|백자|칠기|금속|유리|나전"),
    ("직물·지류", r"textile|silk|tapestry|silk|silk on|비단|견|직물|자수|종이|지본|紙"),
]
MEDIA_OTHER = "혼합·기타"

GENRES = [
    ("painting", "명화"),
    ("modern", "근현대 미술"),
    ("print", "판화·드로잉"),
    ("sculpture", "조각"),
    ("object", "오브제·공예"),
    ("photo_art", "사진예술"),
    ("photo", "사진"),
    ("contemporary", "현대미술"),
    ("architecture", "건축"),
]
GENRE_OTHER = "기타"

TONES = [
    "푸른 톤", "따뜻한 붉은·주황", "황금빛·노랑", "초록·자연", "보라·자주",
    "흑백·무채색", "어두운 톤", "밝고 화사한",
]

SAFE_HOSTS = ("pub-685f237e5a544431bee558c5b29f3291.r2.dev", "images.metmuseum.org",
              "clevelandart.org", "upload.wikimedia.org", "images.unsplash.com",
              "images-assets.nasa.gov")


def _load(p: Path, d=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return d


def _dump(p: Path, data):
    txt = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if not p.exists() or p.read_text(encoding="utf-8") != txt:
        p.write_text(txt, encoding="utf-8")


def _year(y) -> int | None:
    m = re.search(r"(\d{3,4})", str(y or ""))
    return int(m.group(1)) if m else None


def era_index(y) -> int:
    yr = _year(y)
    if yr is None:
        return len(ERAS) - 1
    for i, (_, a, b) in enumerate(ERAS):
        if a <= yr <= b:
            return i
    return len(ERAS) - 1


def media_index(medium: str) -> int:
    s = (medium or "").lower()
    if not s:
        return len(MEDIA)
    for i, (_, pat) in enumerate(MEDIA):
        if re.search(pat, s):
            return i
    return len(MEDIA)


def genre_index(code: str, item: dict | None) -> int:
    code = (code or "").lower()
    if not code and item:
        code = (item.get("g") or "").lower()
    for i, (cid, _) in enumerate(GENRES):
        if cid == code:
            return i
    return len(GENRES)


def _hsl(hex_color: str):
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return None
    try:
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return None
    mx, mn = max(r, g, b), min(r, g, b)
    l = (mx + mn) / 2
    if mx == mn:
        return 0.0, 0.0, l
    d = mx - mn
    s = d / (2 - mx - mn) if l > 0.5 else d / (mx + mn)
    if mx == r:
        hue = ((g - b) / d) % 6
    elif mx == g:
        hue = (b - r) / d + 2
    else:
        hue = (r - g) / d + 4
    return hue * 60, s, l


def tone_index(colors: list[str] | None) -> int:
    if not colors:
        return len(TONES)
    hs = [_hsl(c) for c in colors]
    hs = [x for x in hs if x]
    if not hs:
        return len(TONES)
    # 밝은 색에 조금 더 무게를 준다 (캔버스 대부분은 중간·어두운 바탕)
    tw = tl = ts = 0.0
    sx = sy = 0.0
    for hue, s, l in hs:
        w = 0.4 + l
        tw += w
        tl += l * w
        ts += s * w
        sx += math.cos(math.radians(hue)) * s * w
        sy += math.sin(math.radians(hue)) * s * w
    l = tl / tw
    s = ts / tw
    hue = math.degrees(math.atan2(sy, sx)) % 360
    if l < 0.16:
        return TONES.index("어두운 톤")
    if s < 0.10:
        return TONES.index("흑백·무채색")
    if l > 0.66 and s < 0.42:
        return TONES.index("밝고 화사한")
    if hue < 40 or hue >= 330:
        return TONES.index("따뜻한 붉은·주황")
    if hue < 75:
        return TONES.index("황금빛·노랑")
    if hue < 165:
        return TONES.index("초록·자연")
    if hue < 255:
        return TONES.index("푸른 톤")
    return TONES.index("보라·자주")


def host_ok(url: str) -> bool:
    return bool(url) and any(h in url for h in SAFE_HOSTS) and "artic.edu" not in url


def build(out: Path | str = Path("data") / "v2", root: Path | None = None, log=print) -> dict | None:
    out = Path(out)
    root = Path(root) if root else out.parents[1]
    facets = _load(out / "facets.json") or {}
    topics = {t["id"]: t.get("name") or t["id"] for t in facets.get("topics", [])}
    if not topics:
        return None
    palettes = _load(root / "data" / "enrich" / "palettes.json") or {}

    # 1) 후보 모으기 — 큐레이션·테마·시대·주제·미술관 목록의 항목
    cand: dict[str, dict] = {}

    def add_list(path: Path, weight: float):
        d = _load(path) or {}
        for it in d.get("items", []):
            i = it.get("i")
            if not i:
                continue
            cur = cand.get(i)
            if cur:
                cur["w"] = max(cur["w"], weight)
                cur.setdefault("lists", []).append(path.stem)
            else:
                cand[i] = dict(it, w=weight, lists=[path.stem])

    for p in sorted((out / "lists" / "special").glob("*.json")):
        if p.stem in ("highlights", "masterpieces", "mix", "objects"):
            add_list(p, 3.0 if p.stem != "objects" else 1.2)
    for kind, weight in (("theme", 2.0), ("era", 1.6), ("topic", 1.4), ("museum", 1.0)):
        for p in sorted((out / "lists" / kind).glob("*.json")):
            add_list(p, weight)

    # 2) 작업 상세(샤드)에서 매체·주제·작가·해설 유무를 읽어 붙인다
    shards = sorted((out / "works").glob("*.json"))
    meta: dict[str, dict] = {}
    for p in shards:
        d = _load(p) or {}
        for i, w in d.items():
            if i in cand:
                meta[i] = {
                    "medium": w.get("medium") or "",
                    "themes": [t for t in (w.get("themes") or []) if t in topics],
                    "genre": w.get("genre_code") or "",
                    "artist_id": w.get("artist_id") or "",
                    "docent": bool(w.get("docent")),
                    "museum": w.get("museum_name") or "",
                }

    # 3) 고르기 — 품질 점수
    scored = []
    for i, it in cand.items():
        m = meta.get(i)
        if not m:
            continue
        if it.get("u"):            # 이용조건 확인 중 → 추천에서 뺀다
            continue
        th = it.get("th") or ""
        if not host_ok(th):
            continue
        g = genre_index(m["genre"], it)
        gi = GENRES[g][0] if g < len(GENRES) else ""
        sc = it["w"]
        if it.get("s"):
            sc += 1.5
        if m.get("docent"):
            sc += 1.2
        f = it.get("f")
        if f and len(f) >= 7:
            sc += 1.2 if f[6] in (1, 3) else 0.4 if f[6] == 2 else 0
        r = it.get("r")
        if isinstance(r, (int, float)):
            if 1.05 <= r <= 1.85:
                sc += 1.0
            elif 0.7 <= r < 1.05:
                sc += 0.5
            elif r > 2.4 or r < 0.45:
                sc -= 1.2
        if m["themes"]:
            sc += min(len(m["themes"]), 3) * 0.35
        if media_index(m["medium"]) < len(MEDIA):
            sc += 0.4
        if gi in ("photo", "object"):     # 사진·공예는 취향 신호가 약해 조금 뒤로
            sc -= 0.4
        scored.append((sc, i, it, m, g))

    scored.sort(key=lambda x: (-x[0], x[1]))
    picks, per_genre, per_museum = [], {}, {}
    for sc, i, it, m, g in scored:
        if len(picks) >= MAX_ITEMS:
            break
        if per_genre.get(g, 0) >= PER_GENRE:
            continue
        mk = m.get("museum") or it.get("m") or ""
        if mk and per_museum.get(mk, 0) >= PER_MUSEUM:
            continue
        per_genre[g] = per_genre.get(g, 0) + 1
        if mk:
            per_museum[mk] = per_museum.get(mk, 0) + 1
        picks.append((i, it, m, g))

    # 4) 파일 쓰기 — 화면이 바로 쓰는 작은 배열
    items = []
    theme_names = sorted(topics.items())
    theme_idx = {tid: n for n, (tid, _) in enumerate(theme_names)}
    for i, it, m, g in picks:
        items.append([
            i,
            it.get("t") or "",
            it.get("a") or "",
            str(it.get("y") or ""),
            it.get("th") or "",
            g,
            era_index(it.get("y")),
            media_index(m["medium"]),
            tone_index(palettes.get(i)),
            [theme_idx[t] for t in m["themes"] if t in theme_idx][:6],
            m.get("artist_id") or "",
            m.get("museum") or it.get("m") or "",
        ])

    data = {
        "v": 1,
        "eras": [n for n, _, _ in ERAS],
        "era_bounds": [[a, b] for _, a, b in ERAS],
        "media": [n for n, _ in MEDIA] + [MEDIA_OTHER],
        "genres": [n for _, n in GENRES] + [GENRE_OTHER],
        "tones": TONES + ["색감 미상"],
        "themes": [name for _, name in theme_names],
        "theme_ids": [tid for tid, _ in theme_names],
        "items": items,
    }
    _dump(out / "taste.json", data)
    log(f"taste: 후보 {len(items)}점 · 테마 {len(theme_names)}종 → data/v2/taste.json")
    return data


if __name__ == "__main__":
    import sys
    o = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data") / "v2"
    r = Path(sys.argv[2]) if len(sys.argv) > 2 else Path.cwd()
    build(o, r)
