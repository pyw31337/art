"""화면용 후처리 — build_site_data.py 가 data/v2 를 만든 뒤 실행된다 (네트워크 없음).

1) 파생 테마: 이미 있는 데이터(색 팔레트·동아시아 목록)만으로 만들 수 있는 무드·문화권 테마를 더한다.
   - 무드: 미술관 제목 낱말로 고요한 시간 · 빛과 그림자 · 축제와 환희 · 음악이 흐르는 · 사색과 고독 (이용조건 확인 작품만)
   - 문화권: 동아시아 목록을 일본 미술 / 중국 서화로 나눈다 (시대·제목·작가 표기 기준)
   다른 수집기가 같은 이름의 테마를 만들면 그쪽을 우선하고 여기서는 만들지 않는다.
2) 대표 썸네일 고르기: 테마·미술관·컬렉션·시대·작가 카드마다
   - 화면에서 막히지 않는 원천(R2·메트·클리블랜드·위키미디어·언스플래시) 우선, 시카고(IIIF, 브라우저에서 자주 403)는 마지막
   - 카드 비율에 맞는 그림(파노라마처럼 납작한 사진 제외), 얼굴·주인공 초점(f)이 있는 작품 우선
   - 카드끼리 같은 그림이 겹치지 않게
   - assets/thumbs/index.json 에 저장소 안 고화질 썸네일이 있으면 그 주소로 (scripts/ui/fetch_thumbs.py 가 만든다)
   결과는 facets.json · eras.json 의 thumb / cover / f / r / th_src 로 들어간다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
THUMBS = ROOT / "assets" / "thumbs"

# ------------------------------------------------------------------ 공통
def _load(p: Path, d=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return d


def _dump(p: Path, data):
    txt = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if not p.exists() or p.read_text(encoding="utf-8") != txt:
        p.write_text(txt, encoding="utf-8")


def host_score(u: str, local: dict) -> float:
    if not u:
        return -99
    if u in local:
        return 4
    if ".r2.dev/" in u:
        return 3
    if "images.metmuseum.org" in u or "clevelandart.org" in u:
        return 2.5
    if "upload.wikimedia.org" in u or "images.unsplash.com" in u:
        return 2.2
    if "images-assets.nasa.gov" in u:
        return 1.5
    if "artic.edu" in u:
        return -4   # 브라우저에서 Cloudflare 확인 페이지(403)로 막히는 일이 잦다
    return 0


def card_score(x: dict, local: dict, want_face=False) -> float:
    src = x.get("im") or x.get("th") or ""
    s = host_score(src, local)
    r = x.get("r")
    if r:
        if 1.05 <= r <= 1.85:
            s += 2
        elif 0.7 <= r < 1.05:
            s += 1
        elif r > 2.4 or r < 0.45:
            s -= 4      # 파노라마·두루마리는 카드에서 띠처럼 흐려진다
    f = x.get("f")
    if f and len(f) >= 7:
        s += 1.5 if f[6] in (1, 3) else 0.6 if f[6] == 2 else 0
        if want_face and f[6] in (1, 3):
            s += 3
    elif want_face:
        s -= 2
    if x.get("s"):
        s += 0.8     # 큐레이션·도슨트 작품 (대표성)
    if x.get("u"):
        s -= 3       # 이용조건 확인 중
    if x.get("o"):
        s -= 0.5
    q = x.get("q")
    if q is not None:
        s -= 0.6 * q  # 사진 품질 단계 (0 이 가장 좋음)
    return s


LOW: dict = {}


def acceptable(x: dict, local: dict, want_face=False) -> bool:
    """추천 순서를 그대로 따르되, 카드에서 흐리거나 비거나 얼굴이 잘릴 그림만 건너뛴다."""
    src = x.get("im") or x.get("th") or ""
    if host_score(src, local) < 2 or x.get("u") or src in LOW:
        return False
    r = x.get("r")
    e = local.get(src) or local.get(x.get("th") or "")
    if e and e.get("src_w") and e.get("src_h"):  # 실제로 받은 파일의 비율이 더 정확하다
        r = e["src_w"] / e["src_h"]
    if r and (r > 2.0 or r < 0.62):
        return False
    if x.get("q") not in (None, 0):
        return False
    f = x.get("f")
    if want_face and not (f and len(f) >= 7 and f[6] in (1, 3)):
        return False
    return True


def pick(items, used: set, local: dict, want_face=False, scan=400, keep: dict | None = None, rel=None):
    # 주제 테마(날씨·명절·오브제·장르…)는 목록 앞쪽이 인기 명화라 주제와 무관할 수 있다 →
    # 제목에 주제어가 들어간(장르 테마는 장르가 맞는) 작품을 먼저 본다
    if rel:
        sc = [(rel(x), k, x) for k, x in enumerate(items[:1500])]
        hits = [x for v, k, x in sorted((t for t in sc if t[0]), key=lambda t: (-t[0], t[1]))]
        if keep:
            urls = {keep.get("thumb"), keep.get("cover")} - {None, ""}
            for x in hits:
                if (x.get("th") in urls or x.get("im") in urls) and x.get("i") not in used and acceptable(x, local, want_face):
                    return x
        for x in hits:
            if x.get("i") not in used and acceptable(x, local, want_face):
                return x
    # 사람이 고른(빌드가 정한) 대표 그림이 괜찮으면 그대로 둔다
    if keep:
        urls = {keep.get("thumb"), keep.get("cover")} - {None, ""}
        for x in items:
            if (x.get("th") in urls or x.get("im") in urls) and x.get("i") not in used and acceptable(x, local, want_face):
                return x
    for x in items[:scan]:
        if x.get("i") not in used and acceptable(x, local, want_face):
            return x
    best, bs = None, -1e9
    for k, x in enumerate(items[:scan]):
        if x.get("i") in used:
            continue
        s = card_score(x, local, want_face) - k * 0.002
        if s > bs:
            best, bs = x, s
    return best


def apply_card(entry: dict, x: dict, local: dict):
    if not x:
        return
    im, th = x.get("im") or "", x.get("th") or ""
    loc = local.get(im) or local.get(th)
    entry["thumb"] = loc["path"] if loc else th or im
    entry["cover"] = im or th
    entry["th_src"] = x.get("i")
    if x.get("f"):
        entry["f"] = x["f"]
    elif "f" in entry:
        entry.pop("f")
    if x.get("r"):
        entry["r"] = x["r"]


# ------------------------------------------------------------------ 1) 파생 테마
JP = re.compile(r"Edo|Meiji|Taish[oō]|Showa|Sh[oō]wa|Muromachi|Momoyama|Kamakura|Heian|Nanbokuch|Japan|ukiyo|Kan[oō] |Hokusai|Hiroshige|"
                r"Utamaro|Sessh[uū]|[ŌōŪū]|셋슈|오가타|마루야마|다와라야|나가사와|가쓰시카|우타가와|기타가와|가노 |호쿠사이|히로시게|일본", re.I)
KANA = re.compile(r"[\u3040-\u30ff]")
CN = re.compile(r"Ming|Qing|Song|Yuan|Tang|Jin dynasty|Northern|Southern|China|Chinese|dynasty|명나라|청나라|송나라|원나라", re.I)


# 무드: 미술관이 붙인 제목(영문 원제·한글 제목)에 담긴 낱말로 고른다 — 이용조건이 확인된 작품만
MOOD_RULES = [
    ("m-calm", "고요한 시간", "저녁 물가와 달빛, 안개처럼 조용한 화면",
     r"\b(calm|quiet|tranquil|evening|twilight|dusk|moonlight|moonlit|mist|misty|fog|foggy|reverie|silence|serene|peaceful|reflections?|morning)\b|고요|저녁|황혼|달빛|안개|아침"),
    ("m-light", "빛과 그림자", "촛불과 등불, 해 질 녘처럼 어둠 속에서 떠오르는 빛",
     r"\b(candle|candlelight|lamp|lamplight|torch|firelight|fire|nocturne|shadows?|lantern|sunset|sunrise|night|moon)\b|촛불|등불|그림자|노을|일출|일몰|(?<![가-힣])밤(?![가-힣]{2})"),
    ("m-joy", "축제와 환희", "춤과 잔치, 함께 웃는 사람들",
     r"\b(festival|feast|f[êe]te|celebration|carnival|dance|dancers?|dancing|ball|merry|merrymakers|party|picnic|wedding|holiday|kermis|revel\w*)\b|축제|잔치|춤|무도회|결혼|소풍"),
    ("m-music", "음악이 흐르는", "악기와 노래가 들리는 그림 — 액자 음악과 함께",
     r"\b(music|musical|musicians?|guitar|violin|piano|flute|lute|concert|singers?|singing|song|harp|mandolin|cello|organ)\b|음악|악사|연주|노래|피아노|기타|류트"),
    ("m-solitude", "사색과 고독", "홀로 생각에 잠긴 사람, 편지와 책",
     r"\b(solitude|melancholy|hermit|contemplation|meditation|thinker|alone|lonely|pensive|reading|letter|reverie|penitent)\b|고독|우울|명상|사색|편지|책 읽는|독서"),
]


def derive_themes(out: Path, facets: dict, log):
    themes = facets.get("themes") or []
    names = {t["name"] for t in themes}
    ids = {t["id"] for t in themes}
    # 명화 항목 모으기 (미술관·작가·명화 테마 목록 합집합, 중복 제거)
    pool, seen = [], set()
    for folder in ("museum", "artist"):
        for p in sorted((out / "lists" / folder).glob("*.json")):
            d = _load(p, {}) or {}
            if folder == "theme" and ((d.get("meta") or {}).get("group") == "photo" or p.stem.startswith(("p-", "m-", "c-"))):
                continue
            for x in d.get("items") or []:
                if x.get("i") in seen or x.get("o"):
                    continue
                seen.add(x["i"]); pool.append(x)
    added = []

    def write(tid, name, group, desc, items):
        if tid in ids or name in names or len(items) < 24:
            return
        items = sorted(items, key=lambda x: (1 if x.get("u") else 0, -x.get("_sc", 0), 0 if x.get("s") else 1,
                                             0 if re.search(r"[가-힣]", x.get("t") or "") else 1, 0 if x.get("f") else 1))[:600]
        for x in items:
            x.pop("_sc", None)
        meta = {"id": tid, "name": name, "group": group, "desc": desc, "count": len(items), "derived": 1}
        _dump(out / "lists" / "theme" / f"{tid}.json", {"type": "theme", "id": tid, "title": name, "count": len(items), "items": items, "meta": meta})
        themes.append(dict(meta, cover=items[0].get("im"), thumb=items[0].get("th")))
        added.append(f"{name} {len(items)}")

    for tid, name, desc, rx in MOOD_RULES:
        rx = re.compile(rx, re.I)
        items = [dict(x, _sc=0) for x in pool if not x.get("u") and rx.search(f"{x.get('t') or ''} {x.get('h') or ''}")]
        write(tid, name, "mood", desc, items)

    asian = (_load(out / "lists" / "theme" / "asian.json", {}) or {}).get("items") or []
    jp, cn = [], []
    for x in asian:
        txt = " ".join(str(x.get(k) or "") for k in ("t", "a", "y", "h"))
        if JP.search(txt) or KANA.search(txt):
            jp.append(dict(x))
        elif CN.search(txt) or re.search(r"[\u4e00-\u9fff]", str(x.get("h") or "")):
            cn.append(dict(x))
    write("c-japan", "일본 미술", "culture", "우키요에와 병풍, 수묵의 일본 회화", jp)
    write("c-china", "중국 서화", "culture", "산수와 화조, 문인의 먹과 붓", cn)
    facets["themes"] = themes
    if added:
        log("파생 테마: " + ", ".join(added))


# ------------------------------------------------------------------ 2) 대표 썸네일
GENRE_OF_THEME = {"d-objet": "object", "g-sculpture": "sculpture", "g-photo-art": "photo_art", "g-print": "print", "g-craft": "object",
                  "g-modern": "modern", "g-contemporary": "contemporary"}
AMBIGUOUS = {"santa", "산타", "san", "star", "stars", "light", "night", "day", "new", "moon"}  # 제목에서 다른 뜻으로 흔한 낱말 (Santa Maria…)
TOPIC_GROUPS = {"weather", "holiday", "daily", "genre", "object"}


def relevance(theme: dict, vocab: dict):
    """테마 이름·설명의 낱말 → 통합 검색 어휘(한/영 동의어) → 제목 정규식. 장르 테마는 장르 일치."""
    tid = theme.get("id") or ""
    if tid in GENRE_OF_THEME:
        g = GENRE_OF_THEME[tid]
        return lambda x: x.get("g") == g
    if theme.get("group") not in TOPIC_GROUPS and not theme.get("mixed"):
        return None
    def tokens(text):
        out = set()
        for w in re.split(r"[\s,·—/–\-()]+", text or ""):
            w = w.strip()
            if w:
                out.add(w)
                out.add(re.sub(r"(의|와|과|이|가|을|를|은|는|에|날)$", "", w))
        return out

    def regex_for(toks):
        words = set()
        for c in vocab.get("concepts") or []:
            ko = [k for k in c.get("ko") or [] if k]
            if any(k in toks for k in ko):
                words.update(w.lower() for w in ko + (c.get("en") or []))
        words = {w for w in words if len(w) >= 2 and w not in AMBIGUOUS}
        if not words:
            return None
        en = sorted((w for w in words if re.match(r"[a-z]", w)), key=len, reverse=True)
        ko = sorted((w for w in words if not re.match(r"[a-z]", w)), key=len, reverse=True)
        parts = []
        if en:
            parts.append(r"\b(?:" + "|".join(map(re.escape, en)) + r")\b")
        if ko:
            parts.append("|".join(map(re.escape, ko)))
        return re.compile("|".join(parts), re.I)

    # 이름에서 나온 주제어가 먼저, 설명(desc)에서 나온 낱말은 그다음
    r1 = regex_for(tokens(theme.get("name")))
    r2 = regex_for(tokens(theme.get("desc")))
    if not r1 and not r2:
        return None
    txt = lambda x: f"{x.get('t') or ''} {x.get('h') or ''}"
    f = lambda x: 2 if (r1 and r1.search(txt(x))) else 1 if (r2 and r2.search(txt(x))) else 0
    f.ranked = True
    return f


def sync_era_list_covers(out: Path, eras: dict):
    """시대 상세(collection.html?type=era) 히어로는 lists/era/<id>.json 의 meta.cover 를 쓴다.
    빌드 단계가 고른 대표가 시카고(AIC, 브라우저에서 403)일 수 있어 탐색 카드와 어긋났다 (고대·고전 히어로 깨짐).
    → 후처리로 고른 시대 카드 대표(eras.json)를 시대 목록 meta 에도 그대로 옮겨 카드와 히어로를 맞춘다."""
    for e in eras.get("eras") or []:
        p = out / "lists" / "era" / f"{e.get('id')}.json"
        d = _load(p)
        if not d or not isinstance(d.get("meta"), dict) or not e.get("cover"):
            continue
        m = d["meta"]
        for k in ("cover", "thumb", "f", "th_src"):
            if k in e:
                m[k] = e[k]
            elif k in ("f", "th_src"):
                m.pop(k, None)
        _dump(p, d)


def era_picks(items: list, n: int = 12) -> list:
    """홈 '시대로 걷기' 가 방문마다 바꿔 보여 줄 대표작 후보. 시대 목록 전체(12개 합계 22MB)를 홈에서 받지 않게
    eras.json 에 조금만 싣는다. 목록이 연도순이라 앞에서만 뽑으면 초반 작품에 몰리므로 고르게 건너뛰며 고른다."""
    ok = [x for x in items if x.get("th") and not x.get("u") and "artic.edu" not in x["th"]]
    step = max(1, len(ok) // n)
    return [{k: x[k] for k in ("i", "th", "f") if x.get(k)} for x in ok[step // 2::step][:n]]


def choose_thumbs(out: Path, facets: dict, log):
    idx = _load(THUMBS / "index.json", {}) or {}
    local = idx.get("files", {})
    LOW.clear(); LOW.update(idx.get("low", {}))
    used: set = set()
    n = 0

    def items_of(kind, lid):
        d = _load(out / "lists" / kind / f"{lid}.json", {}) or {}
        return d.get("items") or []

    eras = _load(out / "eras.json", {}) or {}
    groups = [("theme", t["id"], t) for t in facets.get("themes") or []]
    groups += [("era", e["id"], e) for e in eras.get("eras") or []]
    groups += [(c["id"].partition(":")[0], c["id"].partition(":")[2], c) for c in facets.get("collections") or []]
    def wide_photo(m):  # 띠처럼 가로로 긴 건물 사진(파노라마)은 카드에서 흐려진다 → 대표작으로
        for u in (m.get("cover"), m.get("thumb")):
            e = local.get(u or "")
            if e and e.get("src_w") and e.get("src_h") and e["src_w"] / e["src_h"] > 2.1:
                return True
        return False
    groups += [("museum", m["id"], m) for m in facets.get("museums") or []
               if not (m.get("building_photo") and m.get("thumb") and "artic.edu" not in m["thumb"] and not wide_photo(m))]  # 미술관 건물 사진은 그대로
    vocab = _load(out / "search" / "vocab.json", {}) or {}
    n_rel = 0
    for kind, lid, entry in groups:
        if entry.get("cover_fixed"):
            continue  # 큐레이션 대표 이미지(config/themes.json cover_ids)는 그대로 둔다
        rel = relevance(entry, vocab) if kind == "theme" else None
        x = pick(items_of(kind, lid), used, local, want_face=(kind == "theme" and lid == "portrait"), keep=entry, rel=rel)
        if rel and x and rel(x):
            n_rel += 1
        if x:
            used.add(x["i"]); apply_card(entry, x, local); n += 1
    # 미술관 건물 사진 카드도 저장소 고화질 사본이 있으면 그것으로
    for m in facets.get("museums") or []:
        if wide_photo(m):
            continue
        loc = local.get(m.get("cover") or "") or local.get(m.get("thumb") or "")
        if loc:
            m["thumb"] = loc["path"]
    # 작가: 대표작 썸네일 (작가 사진 avatar 는 따로 그대로)
    for a in facets.get("artists") or []:
        it = items_of("artist", a["id"])
        x = pick(it, set(), local, scan=60)
        if x:
            loc = local.get(x.get("im") or "") or local.get(x.get("th") or "")
            a["thumb"] = loc["path"] if loc else (x.get("th") or x.get("im") or a.get("thumb"))
            if x.get("f"):
                a["f"] = x["f"]
            a["th_src"] = x["i"]
        if "artic.edu" in (a.get("thumb") or "") and a.get("avatar") and "artic.edu" not in a["avatar"]:
            # 시카고 미술관(AIC) 이미지는 브라우저에서 막히는 일이 잦다 → 저장소(R2) 사본이 있으면 그것을 대표로
            a["thumb"] = a["avatar"]
            a.pop("f", None)
            a.pop("th_src", None)
    if eras:
        for e in eras.get("eras") or []:
            e["picks"] = era_picks(items_of("era", e["id"]))
        _dump(out / "eras.json", eras)
        sync_era_list_covers(out, eras)
    log(f"주제어가 맞는 대표 그림 {n_rel}개")
    log(f"대표 썸네일 {n}개 고름 (저장소 고화질 {sum(1 for v in local.values())}장 사용 가능)")


def run(out: Path | str = ROOT / "data" / "v2", log=print):
    out = Path(out)
    facets = _load(out / "facets.json")
    if not facets:
        log("postbuild: facets.json 없음 — 건너뜀")
        return
    derive_themes(out, facets, log)
    choose_thumbs(out, facets, log)
    _dump(out / "facets.json", facets)
    # 취향 분석·맞춤 추천의 후보 색인 (taste.html) — 좋아요한 작품과 견줄 대표작
    try:
        import taste_pool
        taste_pool.build(out, ROOT, log)
    except Exception as e:  # 색인이 없어도 사이트는 그대로 뜬다
        log(f"taste: 건너뜀 ({e})")


if __name__ == "__main__":
    run()
