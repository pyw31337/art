"""작가 심층 프로필·작품 소장처·한자 제목 — scripts/build_site_data.py 가 쓴다.

출력 (data/v2)
  artists/<작가ID>.json   작가 페이지 '삶과 예술' (collection.html 이 읽는다)
  artist_avatars.json      {작가ID: 썸네일} — 작품 페이지 작가 이름 옆 뱃지 (1순위 초상)
  museum_dossiers.json     미술관 방문 정보 (주소·공식 사이트·방문 안내·지도)
"""
from __future__ import annotations

import re
import urllib.parse
from collections import Counter

# ------------------------------------------------------------------ 공통
def src_hash(text: str) -> str:
    """원문 지문 — 로컬 AI 가 다듬은 글은 원문이 그때와 같을 때만 쓴다."""
    import hashlib
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:12]


def slug_file(aid: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", aid) + ".json"


def load_ai_summaries(root) -> dict:
    """data/enrich/profile_summaries/*.jsonl → {(aid, kind, key): (src, text)} (같은 키는 나중 것)."""
    import json
    out = {}
    d = root / "data/enrich/profile_summaries"
    for f in sorted(d.glob("*.jsonl")) if d.exists() else []:
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            t = r.get("text", "")
            # 예전에 검증을 빠져나간 글도 빌드 때 다시 거른다 (연표에 연도·지시문 반복·모호한 주어)
            if r["kind"] == "timeline" and (re.search(r"\d{4}|일어난 일|원문|문장에서", t) or re.match(r"^(한|어떤|누군가)\s?(사람|일|것)", t)):
                continue
            if "…" in t or "..." in t:
                continue
            out[(r["aid"], r["kind"], str(r["key"]))] = (r["src"], t)
    return out


# ------------------------------------------------------------------ 한자 제목 → 한글 우선
HANJA_FIX = {"金弘道": "김홍도", "相撲": "씨름", "金正喜": "김정희", "金得臣": "김득신", "金明國": "김명국", "金應煥": "김응환"}
CJK = re.compile(r"[㐀-䶿一-鿿豈-﫿]")


def hanja_to_hangul(title: str) -> str | None:
    """한자가 들어 있는 제목을 한글 읽기로. 바꿀 것이 없거나 라이브러리가 없으면 None."""
    if not title or not CJK.search(title):
        return None
    try:
        import hanja  # pip install hanja
    except ImportError:
        return None
    t = title
    for k, v in HANJA_FIX.items():
        t = t.replace(k, v)
    out = hanja.translate(t, "substitution")
    return out if out != title and not CJK.search(out) else None


# ------------------------------------------------------------------ 위키미디어 공용 파일 → 표준 썸네일 주소
def commons_file_thumb(name: str, width: int) -> str:
    import hashlib
    n = (name or "").replace(" ", "_")
    if not n:
        return ""
    md5 = hashlib.md5(n.encode("utf-8")).hexdigest()
    q = urllib.parse.quote(n)
    return f"https://upload.wikimedia.org/wikipedia/commons/thumb/{md5[0]}/{md5[:2]}/{q}/{width}px-{q}"


# ------------------------------------------------------------------ 미술관 방문 정보
def maps_url(*parts: str) -> str:
    return "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(" ".join(p for p in parts if p))


def museum_dossiers(visit: dict, museums: list[dict]) -> dict:
    out = {}
    for m in museums:
        v = visit.get(m["id"]) or {}
        if not v:
            continue
        out[m["id"]] = {
            "name": v.get("name") or m["name"], "name_en": v.get("name_en") or m.get("name_en", ""),
            "intro": m.get("desc", ""), "city": v.get("city") or m.get("city", ""), "address": v.get("address", ""),
            "hours": v.get("hours") or "방문 전 공식 사이트에서 확인 (요일·전시마다 다름)", "admission": v.get("admission") or "공식 사이트에서 확인", "visit_checked_at": v.get("visit_checked_at", ""),
            "url": v.get("url", ""), "visit_url": v.get("visit", ""),
            "maps_url": maps_url(v.get("name_en") or v.get("name", ""), v.get("address", "")),
            "highlights": [], "architect": "", "style": "",
        }
    return out


# 빌드가 채운다 (scripts/build_site_data.py): 미술관 건물 사진·이름, 작가 이름 → 작가 ID (스승·제자 연결)
MUSEUM_THUMBS: dict = {}
MUSEUM_NAMES: dict = {}
ARTIST_NAMES: dict = {}


def _nk(s: str) -> str:
    return re.sub(r"[\s·,.()\[\]'\"《》〈〉「」\-]", "", s or "").lower()


def link_people(names: list[str], self_id: str) -> list[dict]:
    """스승·제자 이름 → 우리 카탈로그 작가 페이지, 없으면 한국어 위키백과 검색"""
    out = []
    for nm in names:
        aid = ARTIST_NAMES.get(_nk(nm))
        item = {"v": nm}
        if aid and aid != self_id:
            item["artist"] = aid
        else:
            item["wiki"] = "https://ko.wikipedia.org/wiki/Special:Search?search=" + urllib.parse.quote(nm)
        out.append(item)
    return out


def link_works(titles: list[str], works: list[dict]) -> list[dict]:
    """대표작 이름 → 이 작가의 우리 카탈로그 작품 (한국어 제목·원제와 맞춰 본다), 없으면 작품 검색"""
    idx = []
    for w in works:
        for t in (w.get("title"), w.get("title_en")):
            if t and len(_nk(t)) >= 2:
                idx.append((_nk(t), w))
    out = []
    for t in titles:
        k = _nk(t)
        hit = next((w for kk, w in idx if kk == k), None) or next((w for kk, w in idx if len(k) >= 4 and (k in kk or (len(kk) >= 4 and kk in k))), None)
        item = {"v": t}
        if hit:
            item["work"] = hit["id"]
            item["thumb"] = hit.get("thumb")
        else:
            item["search"] = "explore.html?q=" + urllib.parse.quote(t)
        out.append(item)
    return out


# e뮤지엄 소장 기관 → 방문 안내 (자주 나오는 곳만; 나머지는 지도 검색)
KR_MUSEUMS = {
    "국립중앙박물관": ("서울특별시 용산구 서빙고로 137", "https://www.museum.go.kr"),
    "국립고궁박물관": ("서울특별시 종로구 효자로 12", "https://www.gogung.go.kr"),
    "국립민속박물관": ("서울특별시 종로구 삼청로 37", "https://www.nfm.go.kr"),
    "국립현대미술관": ("서울특별시 종로구 삼청로 30", "https://www.mmca.go.kr"),
    "국립경주박물관": ("경상북도 경주시 일정로 186", "https://gyeongju.museum.go.kr"),
    "국립진주박물관": ("경상남도 진주시 남강로 626-35", "https://jinju.museum.go.kr"),
    "국립광주박물관": ("광주광역시 북구 하서로 110", "https://gwangju.museum.go.kr"),
    "국립전주박물관": ("전북특별자치도 전주시 완산구 쑥고개로 249", "https://jeonju.museum.go.kr"),
    "국립대구박물관": ("대구광역시 수성구 청호로 321", "https://daegu.museum.go.kr"),
    "국립청주박물관": ("충청북도 청주시 상당구 명암로 143", "https://cheongju.museum.go.kr"),
    "국립춘천박물관": ("강원특별자치도 춘천시 우석로 70", "https://chuncheon.museum.go.kr"),
    "국립부여박물관": ("충청남도 부여군 부여읍 금성로 5", "https://buyeo.museum.go.kr"),
    "국립공주박물관": ("충청남도 공주시 관광단지길 34", "https://gongju.museum.go.kr"),
    "국립김해박물관": ("경상남도 김해시 가야의길 190", "https://gimhae.museum.go.kr"),
    "국립제주박물관": ("제주특별자치도 제주시 일주동로 17", "https://jeju.museum.go.kr"),
    "국립익산박물관": ("전북특별자치도 익산시 금마면 미륵사지로 362", "https://iksan.museum.go.kr"),
    "국립나주박물관": ("전라남도 나주시 반남면 고분로 747", "https://naju.museum.go.kr"),
    "국립한글박물관": ("서울특별시 용산구 서빙고로 139", "https://www.hangeul.go.kr"),
}


def holding_for(w: dict, dossiers: dict, col: dict | None, wiki_ko_text: str, emu: dict | None = None) -> dict | None:
    """작품을 실제로 볼 수 있는 곳. 우선순위: 우리 미술관(수집 출처) → e뮤지엄 소장 기록 → 위키데이터 소장처(P195) → 위키백과 '…에 소장' 문장."""
    mid = w.get("museum_id")
    if mid and mid in dossiers:
        d = dossiers[mid]
        return {"name": d["name"], "name_en": d["name_en"], "city": d["city"], "address": d["address"], "url": d["url"],
                "visit_url": d["visit_url"], "maps_url": d["maps_url"], "museum_id": mid, "src": "museum"}
    if emu and emu.get("museum"):
        addr, url = KR_MUSEUMS.get(emu["museum"], ("", ""))
        h = {"name": emu["museum"], "address": addr, "url": url, "maps_url": maps_url(emu["museum"], addr), "src": "emuseum",
             "record_url": emu.get("url") or ("https://www.emuseum.go.kr/headerSearch?category=&rows=9&pageNum=1&keyword=" + urllib.parse.quote(w.get("title", "")))}
        if emu.get("name"):
            h["record_name"] = emu["name"]
        return h
    if col and (col.get("ko") or col.get("en")):
        name = col.get("ko") or col.get("en")
        return {"name": name, "name_en": col.get("en", ""), "maps_url": maps_url(col.get("en") or name),
                "wikidata": f"https://www.wikidata.org/wiki/{col['qid']}" if col.get("qid") else "", "src": "wikidata"}
    m = re.search(r"((?:[가-힣A-Za-z()]+\s){0,2}[가-힣A-Za-z()]*(?:박물관|미술관|갤러리|미술원|문고|재단|궁|기념관))(?:\([^)]*\))?(?:에서|에|이|가)\s*(?:영구\s*)?소장",
                  wiki_ko_text or "")
    if m:
        name = re.sub(r"^(현재|미국|영국|프랑스|일본|국내|서울|이|그|해당)\s+", "", m.group(1).strip())
        if len(name) >= 3:
            return {"name": name, "maps_url": maps_url(name), "src": "wikipedia"}
    return None


def search_links(title: str, artist: str) -> list[dict]:
    """소장처를 모를 때: 직접 찾아볼 수 있는 공식·공개 검색."""
    q = f"{title} {artist}".strip()
    return [
        {"t": "e뮤지엄 (전국 박물관 소장품)", "u": "https://www.emuseum.go.kr/headerSearch?category=&rows=9&pageNum=1&keyword=" + urllib.parse.quote(title)},
        {"t": "Google Arts & Culture", "u": "https://artsandculture.google.com/search?q=" + urllib.parse.quote(q)},
        {"t": "구글에서 소장처 찾기", "u": "https://www.google.com/search?q=" + urllib.parse.quote(q + " 소장")},
    ]


# ------------------------------------------------------------------ 작가 프로필
YEAR = re.compile(r"(?<![\d.])(1[0-9]{3}|20[0-2][0-9])(?:년|\s*년)?")


def _year(s: str) -> int | None:
    m = re.match(r"(?:기원전 )?(-?\d{1,4})", s or "")
    if not m:
        return None
    y = int(m.group(1))
    return -y if (s or "").startswith("기원전") else y


def life_text(f: dict) -> str:
    b, d = _year(f.get("birth", "")), _year(f.get("death", ""))
    if b and d:
        return f"{f['birth'][:4] if b > 0 else f['birth']} ~ {f['death'][:4] if d > 0 else f['death']} (향년 {d - b}세)"
    if b:
        return f"{f['birth'][:4]} ~"
    return ""


def _sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text or "")
    from lib import textfix
    text = textfix.fix_text(text)
    return [s.strip() for s in textfix.merge_fragments(re.split(r"(?<=[.다요])\s+(?=[^\s])", text)) if len(s.strip()) > 12]


def lead(text: str, limit: int = 170, max_sent: int = 2) -> str:
    """짧은 요약: 앞에서부터 '완결된 문장'만 limit 자 안쪽으로 (말줄임표로 자르지 않는다). 첫 문장이 길면 첫 문장 하나."""
    out, n = [], 0
    for s_ in _sentences(text):
        if out and (n + len(s_) > limit or len(out) >= max_sent):
            break
        out.append(s_)
        n += len(s_) + 1
    return " ".join(out)


_CONN = [(re.compile(r"(였|았|었|했|됐|되었|하였)고$"), r"\1다"), (re.compile(r"(렸|겼|졌|웠|셨|났|갔|왔|섰|켰|쳤)으며$"), r"\1다"),
         (re.compile(r"(였|았|었|했|됐|되었|하였)으며$"), r"\1다"), (re.compile(r"(였|았|었|했|됐|되었|하였)는데$"), r"\1다")]


def plain(text: str) -> str:
    """요약용: 괄호 속 원어·발음기호·생몰 표기를 뺀다 ('반 고흐(네덜란드어: …)는' → '반 고흐는')."""
    t = re.sub(r"\s*\[[^\]]*\]", "", text or "")
    for _ in range(4):  # 괄호 안의 괄호까지 (바깥까지 다 지울 때까지)
        t2 = re.sub(r"\s*[\(（][^()（）]*[\)）]", "", t)
        if t2 == t:
            break
        t = t2
    return re.sub(r"\s{2,}", " ", t).strip()


_YEAR_HEAD = re.compile(r"^.{0,26}?\d{4}년(?:\s*\d{1,2}월)?(?:\s*\d{1,2}일)?(?:경|쯤|무렵)?[가-힣]{0,3}\s*,?\s*")


def event_title(sent: str, year: int, fallback: str) -> str:
    """연표 한 줄 제목 = 완결된 짧은 문장 (말줄임표 없이).
    1) 연도 표현을 뗀 문장 전체가 60자 이하면 그대로  2) 아니면 그 연도가 나오는 절을 완결된 문장으로
    3) 둘 다 안 되면 그 내용이 나온 단락 제목."""
    sent = plain(sent).rstrip(". ")
    if re.match(r"[A-Za-z]", sent):  # 영어 본문
        whole = re.sub(r"^(In|By|From|On|After|During)\s+(\w+\s+)?\d{4},?\s*", "", sent)
        if 8 <= len(whole) <= 70:
            return whole[0].upper() + whole[1:]
        c = re.split(r",\s+|;\s+", whole)[0]
        return c if 8 <= len(c) <= 70 else fallback
    whole = _YEAR_HEAD.sub("", sent) if str(year) in sent[:40] else sent
    if 8 <= len(whole) <= 60 and whole.endswith("다"):
        return whole
    clauses = re.split(r"(?<=[,，])\s+|(?<=[고며])\s+(?=\S)|(?<=는데)\s+|(?<=지만)\s+", sent)
    clause = next((c for c in clauses if str(year) in c), "")
    clause = _YEAR_HEAD.sub("", clause.strip(" ,"))
    clause = re.sub(r"^(그리고|또한|그러나|하지만|이후|이어|그 후|그해|이 해)\s+", "", clause)
    for rx, to in _CONN:
        clause = rx.sub(to, clause)
    clause = clause.rstrip(" ,")
    if 8 <= len(clause) <= 60 and clause.endswith("다") and not re.match(r"^[은는이가을를의에도와과]\s", clause):
        return clause
    return fallback


def timeline(f: dict, sections: list[dict], lang: str) -> list[dict]:
    """생몰 + 본문에서 연도가 나오는 문장 → 연표 (연도별 한 줄, 최대 12개)."""
    b, d = _year(f.get("birth", "")), _year(f.get("death", ""))
    items = {}
    if b:
        items[b] = {"year": str(b), "title": "출생" + (f" · {f['birthplace']}" if f.get("birthplace") else ""), "desc": ""}
    for s in sections:
        for sent in _sentences(s["t"]):
            ys = [int(y) for y in YEAR.findall(sent)]
            if not ys:
                continue
            y = ys[0]
            if (b and y < b) or (d and y > d + 1) or y in items:
                continue
            items[y] = {"year": str(y), "title": event_title(sent, y, s["h"].strip("= ").strip()), "desc": sent, "section": s["h"].strip("= ").strip()}
    if d:
        items[d] = {"year": str(d), "title": "사망" + (f" · {f['deathplace']}" if f.get("deathplace") else ""), "desc": items.get(d, {}).get("desc", "")}
    # 다른 연도가 제목에 섞였거나(문장 속 다른 해), 같은 단락 제목이 반복되면 뺀다 — 연표는 서로 다른 사건만
    out, used = [], set()
    for y in sorted(items):
        it = items[y]
        other = [int(x) for x in re.findall(r"(\d{4})년", it["title"]) if int(x) != y]
        if other:
            it["title"] = it.get("section") or it["title"]
        if it.get("section") and it["title"] == it["section"]:
            if it["title"] in used:
                continue
            used.add(it["title"])
        out.append(it)
    if len(out) > 12:  # 처음·끝은 두고 고르게 줄인다
        step = (len(out) - 2) / 10
        out = [out[0]] + [out[1 + int(i * step)] for i in range(10)] + [out[-1]]
    for it in out:
        y = _year(it["year"])
        if b and y:
            it["age"] = f"{y - b}세" if y - b >= 0 else ""
    return out


def artist_page(a: dict, prof: dict, wiki_short: dict, works: list[dict], dossiers: dict, ai: dict | None = None) -> dict:
    f = (prof or {}).get("facts") or {}
    wiki = (prof or {}).get("wiki") or {}
    secs = wiki.get("sections") or []
    lang = wiki.get("lang", "ko")
    intro = secs[0]["t"] if secs and secs[0]["h"] in ("개요", "Overview") else ""
    summary = intro or (wiki_short.get("ko") or {}).get("extract", "") or a.get("bio", "")
    if len(summary) > 700:  # 요약은 문장 단위로 650자 안팎 — 나머지는 '생애와 작품 세계' 절과 위키백과 링크로
        cut, n = [], 0
        for s_ in _sentences(summary):
            if n + len(s_) > 650 and cut:
                break
            cut.append(s_)
            n += len(s_) + 1
        summary = " ".join(cut)
    chapters = []
    for i, s in enumerate([s for s in secs if s["h"] not in ("개요", "Overview")][:8], 1):
        title = s["h"].strip("= ").strip()
        b_, d_ = _year(f.get("birth", "")), _year(f.get("death", ""))
        ys = [int(y) for y in YEAR.findall(s["t"]) if (not b_ or int(y) >= b_) and (not d_ or int(y) <= d_)]
        years = "" if re.search(r"\d{4}", title) or not ys else (str(min(ys)) if min(ys) == max(ys) else f"{min(ys)}–{max(ys)}")
        chapters.append({"num": f"{i:02d}", "title": title, "years": years,
                         "lead": lead(plain(s["t"]), 160, 2), "body": s["t"]})
    # 작품을 볼 수 있는 곳 (우리 카탈로그 기준)
    where = Counter(w.get("museum_id") for w in works if w.get("museum_id"))
    places = [{"id": m, "name": dossiers.get(m, {}).get("name") or MUSEUM_NAMES.get(m, m), "city": dossiers.get(m, {}).get("city", ""), "count": n,
               "maps_url": dossiers.get(m, {}).get("maps_url", ""), "thumb": MUSEUM_THUMBS.get(m, "")} for m, n in where.most_common(6)]
    media = []
    if prof.get("p18"):
        media.append({"url": prof["p18"].replace("/1280px-", "/500px-"), "title": f"{a['name']} 초상", "desc": "위키미디어 공용 (위키데이터 P18)"})
    if prof.get("sig"):
        media.append({"url": prof["sig"], "title": "서명", "desc": "위키미디어 공용 (위키데이터 P109)"})
    for w in works[:4]:
        media.append({"url": w["thumb"], "title": w["title"], "desc": " · ".join(x for x in (str(w.get("year") or ""), w.get("museum_name") or "") if x),
                      "href": f"w/{w['id']}.html"})
    name_q = urllib.parse.quote(a["name"])
    links = []
    if wiki.get("url") or (wiki_short.get("ko") or {}).get("url"):
        links.append({"t": "위키백과", "u": wiki.get("url") or wiki_short["ko"]["url"]})
    if (wiki_short.get("en") or {}).get("url") and lang != "en":
        links.append({"t": "Wikipedia (영어)", "u": wiki_short["en"]["url"]})
    if prof.get("qid"):
        links.append({"t": "위키데이터", "u": f"https://www.wikidata.org/wiki/{prof['qid']}"})
    links += [{"t": "네이버 지식백과", "u": f"https://terms.naver.com/search.naver?query={name_q}"},
              {"t": "Google Arts & Culture", "u": f"https://artsandculture.google.com/search?q={urllib.parse.quote(a.get('name_en') or a['name'])}"},
              {"t": "유튜브 해설 찾기", "u": f"https://www.youtube.com/results?search_query={name_q}+%EC%9E%91%ED%92%88+%ED%95%B4%EC%84%A4"}]
    facts = []
    lt = life_text(f)
    places_ = (prof.get("_places") or {})

    def geo(place: dict | None, name: str) -> dict:
        """좌표가 있으면 정확한 지도·거리뷰(좁은 곳만), 없으면 이름 검색"""
        if place and place.get("lat") is not None:
            ll = f"{place['lat']},{place['lon']}"
            g = {"maps": "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(ll), "coord": [place["lat"], place["lon"]]}
            if not place.get("settlement"):
                g["street"] = f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={ll}"
            return g
        return {"maps": maps_url(name)} if name else {}

    def pname(place: dict | None) -> str:
        return (place or {}).get("ko") or (place or {}).get("en") or ""

    bp = f.get("birthplace") or pname(places_.get("birth"))
    dp = f.get("deathplace") or pname(places_.get("death"))
    burial = pname(places_.get("burial"))
    homes = [h for h in places_.get("residences", []) if pname(h)][:6]
    for k, v, g in (("생몰", lt, {}), ("출생지", bp, geo(places_.get("birth"), bp)), ("사망지", dp, geo(places_.get("death"), dp)),
                    ("묘소", burial, geo(places_.get("burial"), burial)),
                    ("국적", ", ".join(f.get("nationality", [])[:2]), {}),
                    ("직업", ", ".join(f.get("occupations", [])[:4]), {}),
                    ("사조", ", ".join(f.get("movements", [])[:4]), {}),
                    ("장르", ", ".join(f.get("genres", [])[:4]), {}),
                    ("스승", ", ".join(f.get("teachers", [])[:4]), {}),
                    ("제자", ", ".join(f.get("students", [])[:5]), {}),
                    ("영향을 받은 인물", ", ".join(f.get("influenced_by", [])[:5]), {}),
                    ("대표작", ", ".join(f.get("notable_works", [])[:8]), {})):
        if v:
            facts.append({"k": k, "v": v, **g})
    for fk, key in (("스승", "teachers"), ("제자", "students")):  # 스승·제자·대표작은 이름만이 아니라 연결(작가 페이지·작품 페이지)로
        for fact in facts:
            if fact["k"] == fk and f.get(key):
                fact["items"] = link_people(f[key][:5], a["id"])
    for fact in facts:
        if fact["k"] == "대표작" and f.get("notable_works"):
            fact["items"] = link_works(f["notable_works"][:8], works)
    if homes:  # 살았던 곳: 장소마다 지도·거리뷰
        facts.append({"k": "살았던 곳", "v": ", ".join(pname(h) for h in homes), "items": [{"v": pname(h), **geo(h, pname(h))} for h in homes]})
    src = []
    if secs or wiki_short:
        src.append("위키백과 (CC BY-SA 4.0)")
    if prof.get("qid"):
        src.append("위키데이터 (CC0)")
    page = {
        "headline": f"{a['name']}의 삶과 예술",
        "summary": summary,
        "summary_short": lead(plain(summary), 220, 2),
        "facts": facts,
        "timeline": timeline(f, secs, lang) if (f or secs) else [],
        "chapters": chapters,
        "places": places,
        "archive_media": media,
        "links": links,
        "lang": lang,
        "source": {"institution": " · ".join(src) or "렛츠아트 카탈로그", "wiki_url": wiki.get("url") or (wiki_short.get("ko") or wiki_short.get("en") or {}).get("url", "")},
    }
    return apply_ai(a["id"], page, ai or {})


def apply_ai(aid: str, page: dict, ai: dict) -> dict:
    """로컬 AI 가 다듬은 짧은 글로 바꾼다 — 원문 지문이 같을 때만 (원문 summary/body/desc 는 그대로)."""
    n = 0
    hit = ai.get((aid, "summary", ""))
    if hit and hit[0] == src_hash(page.get("summary", "")):
        page["summary_short"], n = hit[1], n + 1
    for c in page.get("chapters") or []:
        hit = ai.get((aid, "chapter", c["title"]))
        if hit and hit[0] == src_hash(c.get("body", "")):
            c["lead"], n = hit[1], n + 1
    for t in page.get("timeline") or []:
        hit = ai.get((aid, "timeline", t["year"]))
        if t.get("desc") and hit and hit[0] == src_hash(t["desc"]):
            t["title"], n = hit[1], n + 1
    if n:
        page["ai_polished"] = n  # 로컬 AI 로 다듬은 글 수 (출처 표시용)
    return page


def pick_portrait(prof: dict, wiki_short: dict, avatar: str, works: list[dict]) -> tuple[str, str, str]:
    """(히어로용 큰 초상, 뱃지용 작은 썸네일, 출처). 1순위 위키데이터 초상 → 위키백과 대표 이미지 → 작가 사전 아바타 → 자화상 작품 → 대표작."""
    p18 = (prof or {}).get("p18") or ""
    if p18:
        return p18, p18.replace("/1280px-", "/330px-"), "p18"
    page = ((wiki_short or {}).get("portrait") or {}).get("img") or ""
    if page:
        return page, page, "wikipedia"
    if avatar:
        return avatar, avatar, "avatar"
    selfp = next((w for w in works if re.search(r"자화상|self[- ]?portrait", f"{w.get('title', '')} {w.get('title_en', '')}", re.I)), None)
    if selfp:
        return selfp["img"], selfp["thumb"], "self-portrait"
    if works:
        return "", works[0]["thumb"], "work"
    return "", "", ""
