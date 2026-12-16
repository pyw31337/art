"""
통합 갤러리 — 명화·근현대·조각·작가 사진·공예·풍경/주제 사진을 하나의 어휘와 테마로 묶는다.

- 어휘(config/search_vocab.json): 한/영 동의어를 개념 하나로 ('우산' = umbrella, parasol)
- 작품마다 개념 id 목록(kw)을 붙인다: 제목·영문 제목·주제어(depicts·미술관 태그)·분류·사진 설명·수집 주제
- 테마(config/themes.json): 개념/장르/출신(origin)/연도 규칙으로 명화·사진·오브제를 함께 담는다
- 개념별 '주제 목록'(lists/topic/<개념>.json): 검색어가 개념과 맞으면 화면은 이 목록을 그대로 보여주고 액자로 재생한다
"""
from __future__ import annotations

import json
import re
import zlib
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

GENRES = {  # 코드 → 한국어 (화면 배지·필터)
    "painting": "명화", "modern": "근현대 미술", "print": "판화·드로잉", "sculpture": "조각",
    "photo_art": "작가 사진", "object": "공예·오브제", "photo": "풍경·주제 사진", "contemporary": "현대미술·설치",
}
GENRE_CODE = {g: i for i, g in enumerate(GENRES)}


def load_vocab() -> list[dict]:
    try:
        return json.loads((ROOT / "config" / "search_vocab.json").read_text(encoding="utf-8")).get("concepts", [])
    except (OSError, ValueError):
        return []


def load_themes_cfg() -> dict:
    try:
        return json.loads((ROOT / "config" / "themes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"groups": [], "themes": []}


class Matcher:
    """텍스트 → 개념 id. 영어는 단어 경계로, 한국어는 두 글자 이상이면 포함, 한 글자('비', '눈', '배')는 낱말 단위로만."""

    def __init__(self, vocab: list[dict]):
        self.vocab = vocab
        self.en_rx = {}
        self.ko_multi = {}
        self.ko_single = defaultdict(set)
        self.exact = defaultdict(set)  # 주제어(태그) 정확히 같은 낱말
        for c in vocab:
            words = sorted({w.lower() for w in c.get("en", [])}, key=len, reverse=True)
            if words:
                self.en_rx[c["id"]] = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b", re.I)
            multi = [w for w in c.get("ko", []) if len(w.replace(" ", "")) >= 2]
            if multi:
                self.ko_multi[c["id"]] = multi
            for w in c.get("ko", []):
                if len(w.replace(" ", "")) == 1:
                    self.ko_single[w].add(c["id"])
                self.exact[w.lower()].add(c["id"])
            for w in c.get("en", []):
                self.exact[w.lower()].add(c["id"])

    def match(self, en_text: str, ko_text: str, tags: list[str] | None = None) -> list[str]:
        out = set()
        if en_text:
            for cid, rx in self.en_rx.items():
                if rx.search(en_text):
                    out.add(cid)
        if ko_text:
            for cid, words in self.ko_multi.items():
                if any(w in ko_text for w in words):
                    out.add(cid)
            for tok in re.split(r"[\s,.·:;!?()\[\]〈〉《》'\"「」]+", ko_text):
                out |= self.ko_single.get(tok, set())
        for t in tags or []:
            out |= self.exact.get((t or "").lower().strip(), set())
        return sorted(out)


# 한국어 한 글자 낱말이 들어간 제목에서 흔한 오탐(예: '눈물', '비너스')은 위 낱말 단위 규칙이 막는다.
# 영어 오탐: 'fall'(가을)·'light' 같은 흔한 낱말은 제목/주제어에서만 매칭하고 긴 설명문에서는 쓰지 않는다.
DESC_SKIP = {"autumn", "light", "work", "spring", "table", "window", "child", "woman", "walk", "street", "city", "house", "door",
             "music", "sea", "river", "forest", "garden", "field", "mountain", "sun", "cloud", "wind", "night", "photography", "quiet", "sleep"}


SENSITIVE = re.compile(r"\b(nudity|nude|nudes|naked|areola|nipples?|breasts?|genitalia|vulva|penis|pubic|erotic\w*)\b|누드|나체|나부", re.I)


def is_sensitive(w: dict) -> bool:
    """노출이 큰 작품 — 날씨·일상·명절처럼 액자에 자동으로 도는 테마·주제 목록에서는 뺀다(검색·작가·미술관 목록에는 그대로)."""
    return bool(SENSITIVE.search(" ".join(filter(None, [w.get("title_en"), w.get("title"), " ".join(w.get("subj") or [])]))))


def tag_item(w: dict, m: Matcher) -> list[str]:
    """작품/사진 하나 → 개념 id 목록."""
    title = " ".join(filter(None, [w.get("title"), w.get("title_en")]))
    # 한 글자 한국어 태그(예: '배' — 배(船)/배(腹))는 뜻이 갈려서 쓰지 않는다
    subj = [x for x in (w.get("subj") or []) if not re.fullmatch(r"[가-힣]", x or "")]
    en = " ".join(filter(None, [title, " ".join(subj), w.get("object_name") or ""]))
    # 한국어 태그는 통째로만 맞춘다 ('부처꽃' 태그가 '부처'로 잡히지 않게) — 부분 일치는 한국어 제목에만
    ko = w.get("title") if re.search(r"[가-힣]", w.get("title") or "") else ""
    found = set(m.match(en, ko, subj + list(w.get("topics_kw") or [])))
    desc = w.get("desc_en") or ""
    if desc and w.get("kind") == "photo":
        found |= {c for c in m.match(desc[:400], "") if c not in DESC_SKIP}
    blob = " ".join([title, " ".join(subj), (w.get("desc_en") or "")[:400]])
    for c, rx in NEGATIVE.items():
        if c in found and rx.search(blob):
            found.discard(c)
    return sorted(found)


# 같은 낱말이 다른 뜻일 때 (예: 'Parasol' 버섯 = 큰갓버섯)
NEGATIVE = {"umbrella": re.compile(r"mushroom|macrolepiota|fung|pilz|champignon|\bpine\b", re.I)}


def genre_of(w: dict) -> str:
    if w.get("kind") == "photo":
        return "contemporary" if "g-contemporary" in (w.get("topics") or []) else "photo"
    g = w.get("genre")
    if g in ("photo_art", "sculpture", "print", "object", "contemporary"):
        return g
    if w.get("object"):
        return "object"
    med = (w.get("medium") or "") + " " + (w.get("tags") or "")
    if re.search(r"\b(woodblock|etching|lithograph|engraving|print|drawing|graphite|chalk|charcoal)\b", med, re.I) and not re.search(r"\boil\b|tempera|canvas", med, re.I):
        return "print"
    if (w.get("year_n") or 0) >= 1880:
        return "modern"
    return "painting"


def quality(w: dict) -> tuple:
    """주제·검색 목록 정렬 (작을수록 앞): 이용조건 확인 > 해설·이야기 > 유명도 > 고해상도."""
    tier = 2 if w.get("rights") == "unverified" else 0
    rich = 0 if (w.get("story") or w.get("review") or w.get("wiki_ko") or w.get("desc")) else 1
    big = max(int(w.get("w") or w.get("orig_w") or 0), int(w.get("h") or w.get("orig_h") or 0))
    return (tier, rich, -int(w.get("fame") or 0), 0 if big >= 1600 else 1, zlib.crc32(w["id"].encode()) % 997)


def interleave(items: list[dict], key=lambda w: w.get("genre_code")) -> list[dict]:
    """같은 장르가 몰리지 않게 섞는다 (명화 2 : 사진 1 : 기타 1 비율 근처로). 각 장르 안의 순서는 유지."""
    by = defaultdict(list)
    for w in items:
        by[key(w)].append(w)
    order = sorted(by, key=lambda g: (g not in ("painting", "modern"), g != "photo", -len(by[g])))
    out = []
    weights = {g: (2 if g in ("painting", "modern") else 1) for g in order}
    while any(by[g] for g in order):
        for g in order:
            for _ in range(weights[g]):
                if by[g]:
                    out.append(by[g].pop(0))
    return out


def on_topic(w: dict, t: dict) -> bool:
    """사진 검색 결과는 느슨하다(‘lunar new year’ → 웨딩드레스·방글라데시 습지) → 제목·설명에 검색어 낱말이나 테마 개념이 있어야 테마에 넣는다."""
    if w.get("kind") != "photo":
        return True
    if set(t.get("concepts") or []) & set(w.get("kw") or []):
        return True
    words = [x for x in re.findall(r"[a-z]+", (w.get("topic_q") or "").lower()) if len(x) > 3]
    text = f"{w.get('title') or ''} {w.get('desc_en') or ''}".lower()
    return any(re.search(r"\b" + x, text) for x in words)


def theme_members(t: dict, items: list[dict]) -> list[dict]:
    concepts = set(t.get("concepts") or [])
    genres = set(t.get("genres") or [])
    origin = re.compile(t["origin"], re.I) if t.get("origin") else None
    years = t.get("years")
    out = []
    for w in items:
        g = w.get("genre_code")
        if w.get("nsfw"):
            continue
        if origin:
            if w.get("kind") == "photo" or not origin.search(w.get("origin") or ""):
                continue
            if years and not (w.get("year_n") and years[0] <= w["year_n"] <= years[1]):
                continue
            out.append(w)
            continue
        if t["id"] in (w.get("topics") or []):
            if w.get("topic_q") not in (t.get("drop_q") or []) and on_topic(w, t):  # 예전 검색어로 들어온 엉뚱한 사진(예: 'kite flying' → 솔개) 제외
                out.append(w)
            continue
        if genres and g in genres:
            if years and not (w.get("year_n") and years[0] <= w["year_n"] <= years[1]):
                continue
            if not concepts or True:
                out.append(w)
                continue
        if concepts and concepts & set(w.get("kw") or []):
            if genres and g not in genres and not (t["id"] == "g-contemporary" and g == "contemporary"):
                continue
            out.append(w)
    return out


def sharp_thumb(w: dict) -> str:
    """대표 썸네일은 또렷하게: 위키미디어 960px, AIC 843px, NGA 1200px, 그 밖에는 큰 이미지."""
    th = w.get("thumb") or ""
    if "wikimedia.org" in th and re.search(r"/\d+px-", th):
        big = max(int(w.get("w") or w.get("orig_w") or 0), int(w.get("h") or w.get("orig_h") or 0))
        return re.sub(r"/\d+px-", "/960px-", th) if big >= 960 or not big else (w.get("img") or th)
    if "artic.edu/iiif" in th:
        return th.replace("/full/400,/", "/full/843,/")
    if "api.nga.gov/iiif" in th:
        return th.replace("!600,600", "!1200,1200")
    if "images.metmuseum.org" in th:
        return th  # web-large (긴 변 약 1000px 내외)
    return w.get("img") or th


def pick_cover(items: list[dict], focal: dict, prefer_face=False) -> dict | None:
    def score(w):
        f = focal.get(w["id"])
        big = max(int(w.get("w") or w.get("orig_w") or 0), int(w.get("h") or w.get("orig_h") or 0))
        r = (int(w.get("w") or 0) / int(w.get("h") or 1)) if w.get("w") and w.get("h") else 1.0
        blocked = "artic.edu" in (w.get("thumb") or w.get("img") or "")  # AIC 이미지 서버는 브라우저에서 자주 막힌다
        return (w.get("rights") == "unverified", blocked, big < 1500,
                prefer_face and not (f and f[6] == 1), not (0.6 <= r <= 2.2),
                w.get("kind") == "photo" and w.get("q", 2) > 1, quality(w))
    return min(items, key=score) if items else None


def diff_url(th: str, im: str) -> str:
    """썸네일 주소에서 큰 이미지 주소를 되살리는 짧은 표기 'p.s.mid' (공통 앞 p글자·뒤 s글자 + 가운데). 같으면 '='."""
    if not im or im == th:
        return "="
    p = 0
    n = min(len(th), len(im))
    while p < n and th[p] == im[p]:
        p += 1
    s = 0
    while s < n - p and th[len(th) - 1 - s] == im[len(im) - 1 - s]:
        s += 1
    mid = im[p:len(im) - s]
    if p + s < 20:
        return "!" + im
    return f"{p}.{s}.{mid}"


# Open-Meteo WMO 날씨 코드 → 날씨 테마
WEATHER = [
    {"codes": [0, 1], "theme": "w-sunny", "label": "맑음"},
    {"codes": [2, 3], "theme": "w-cloud", "label": "흐림"},
    {"codes": [45, 48], "theme": "w-fog", "label": "안개"},
    {"codes": [51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82], "theme": "w-rain", "label": "비"},
    {"codes": [71, 73, 75, 77, 85, 86], "theme": "w-snow", "label": "눈"},
    {"codes": [95, 96, 99], "theme": "w-storm", "label": "뇌우"},
]


def holidays(years: list[int]) -> list[dict]:
    """명절·기념일 기간 (양력). 음력 명절은 korean_lunar_calendar 로 계산."""
    out = []
    try:
        from korean_lunar_calendar import KoreanLunarCalendar
    except ImportError:
        KoreanLunarCalendar = None
    from datetime import date, timedelta
    for y in years:
        out += [
            {"theme": "h-newyear", "from": f"{y}-01-01", "to": f"{y}-01-07", "label": "새해"},
            {"theme": "h-love", "from": f"{y}-02-07", "to": f"{y}-02-14", "label": "밸런타인데이"},
            {"theme": "h-halloween", "from": f"{y}-10-24", "to": f"{y}-10-31", "label": "할로윈"},
            {"theme": "christmas", "from": f"{y}-12-01", "to": f"{y}-12-26", "label": "크리스마스"},
        ]
        if KoreanLunarCalendar:
            def solar(m, d, yy=y):
                c = KoreanLunarCalendar()
                c.setLunarDate(yy, m, d, False)
                return date.fromisoformat(c.SolarIsoFormat())
            for theme, m, d, label, before, after in (("h-seollal", 1, 1, "설날", 5, 2), ("h-chuseok", 8, 15, "추석", 5, 2),
                                                      ("h-buddha", 4, 8, "부처님오신날", 7, 1)):
                s = solar(m, d)
                out.append({"theme": theme, "from": (s - timedelta(days=before)).isoformat(), "to": (s + timedelta(days=after)).isoformat(),
                            "label": label, "day": s.isoformat()})
    return sorted(out, key=lambda x: x["from"])
