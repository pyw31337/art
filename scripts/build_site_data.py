#!/usr/bin/env python3
"""
렛츠아트 사이트 데이터 빌드 (data/v2/*)

원천 파일들을 하나의 정규화된 작품 모델로 합친 뒤, 웹이 즉시 읽을 수 있는 경량 파일로 분할한다.
페이지는 더 이상 53MB 원본을 받지 않는다.

  data/v2/manifest.json            빌드 해시 (캐시 무효화 키)
  data/v2/stats.json               실측 통계 (모든 수치는 len() 으로 계산)
  data/v2/facets.json              미술관 / 주제 / 작가 목록과 실제 작품 수
  data/v2/lists/<type>/<id>.json   액자 재생목록 & 컬렉션 그리드용 경량 목록
  data/v2/works/<nnn>.json         작품 상세 + 도슨트 스크립트 (128개 샤드)
  data/v2/search.json              검색 인덱스 (검색할 때만 지연 로딩)

원천:
  data/digital_gallery_master_db.json      ECO 디지털 갤러리 수집분 (이용조건 확인 필요 → rights=unverified)
  data/art_paintings_master_db.json        큐레이션 명작 (featured_masterpieces)
  data/expanded_art_categories_db.json     조각·동양화·판화 등 큐레이션
  data/contemporary_art_and_architecture_db.json
  data/federated_open_masterpieces.json    Met / CMA / AIC 오픈액세스 (수집기가 매일 누적)
  data/top_museums_master_catalog.json     미술관 소개 (소개문/대표 이미지만 사용, 작가 기반 가짜 매핑은 사용 안 함)
  data/master_artists_directory.json       작가 소개
  data/curated_behind_stories.json         작품 비하인드 스토리
  data/artwork_video_docent_registry.json  검증된 영상 도슨트
  data/enrich/palettes.json                실제 추출 팔레트

환경변수:
  LETSART_EXCLUDE_UNVERIFIED=1   이용조건 미확인 원천(ECO)을 사이트에서 제외
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import shutil
import unicodedata
import zlib
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
OUT = D / "v2"
SHARDS = 128


def load(name, default=None):
    try:
        return json.loads((D / name).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


# ------------------------------------------------------------------ 텍스트 유틸
EMOJI = re.compile(
    "[\U0001F000-\U0001FFFF☀-➿⬀-⯿️‍⃣←-⇿⌀-⏿]+"
)


def clean(s) -> str:
    if not s:
        return ""
    s = EMOJI.sub("", str(s))
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def sentences(text: str, limit_chars: int = 520) -> list[str]:
    text = clean(text).replace("\n", " ")
    if not text:
        return []
    parts = re.split(r"(?<=[.!?。])\s+|(?<=다\.)\s*", text)
    out, total = [], 0
    for p in parts:
        p = p.strip()
        if len(p) < 2:
            continue
        if total + len(p) > limit_chars and out:
            break
        out.append(p)
        total += len(p)
    return out


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:60]


def year_num(y):
    if y is None:
        return None
    if isinstance(y, (int, float)):
        return int(y)
    m = re.search(r"(\d{3,4})", str(y))
    return int(m.group(1)) if m else None


UNKNOWN = {"", "unknown", "unknown artist", "작가 미상", "미상", "anonymous", "none"}


def aic_size(url: str, width: int) -> str:
    """AIC IIIF 는 공개 최대 폭이 843px. 더 큰 요청은 리다이렉트되며 일부 브라우저에서 차단된다."""
    if "artic.edu/iiif" in (url or ""):
        return re.sub(r"/full/[^/]+/", f"/full/{width},/", url)
    return url


def is_unknown(name: str) -> bool:
    return (name or "").strip().lower() in UNKNOWN


def strip_paren(s: str) -> str:
    return re.sub(r"\s*\([^)]*\)\s*$", "", s or "").strip()


# ------------------------------------------------------------------ 매체 번역 (도슨트 문장용)
MEDIUM_KO = [
    (r"oil on canvas", "캔버스에 유채"),
    (r"oil on (wood|panel|oak|poplar)", "목판에 유채"),
    (r"oil on paper", "종이에 유채"),
    (r"oil on copper", "동판에 유채"),
    (r"tempera", "템페라"),
    (r"watercolou?r", "수채"),
    (r"pastel", "파스텔"),
    (r"gouache", "과슈"),
    (r"ink and colou?r on silk", "비단에 수묵채색"),
    (r"ink and colou?r on paper", "종이에 수묵채색"),
    (r"ink on (silk|paper)", "수묵"),
    (r"fresco", "프레스코"),
    (r"acrylic", "아크릴"),
    (r"woodblock", "목판화"),
    (r"bronze", "청동"),
    (r"marble", "대리석"),
]


def medium_ko(m: str) -> str:
    if not m:
        return ""
    if re.search(r"[가-힣]", m):
        return re.sub(r"\s*\([^)]*\)", "", m).strip()
    low = m.lower()
    for pat, ko in MEDIUM_KO:
        if re.search(pat, low):
            return ko
    return ""


# ------------------------------------------------------------------ 주제(테마) 정의
# 매칭 대상: 제목(국/영), 미적 요소 태그, 분류/부서/양식. 작가 약력(description)은 쓰지 않는다.
# (기존 분류기는 작가 약력까지 매칭해서 같은 작가의 모든 작품이 같은 주제로 묶였고,
#  'saint' 가 Saint-Rémy 같은 지명에 걸려 고흐 풍경이 크리스마스로 분류됐다.)
THEMES = [
    # id, 이름, 그룹, 설명, 영문 패턴, 한글 패턴
    ("spring", "봄", "season", "꽃이 피고 새싹이 돋는 계절",
     r"\bspring\b|\bblossom|\borchard|\bapril\b|\bmay\b(?= )|\bprimavera\b", r"봄|꽃놀이|매화|벚꽃|진달래"),
    ("summer", "여름", "season", "햇살과 물빛이 가득한 계절",
     r"\bsummer\b|\bbathers?\b|\bbathing\b|\bbeach\b|\bwater lil|\bsunflowers?\b|\bharvest(?!\s+moon)", r"여름|해수욕|수련|해바라기|피서"),
    ("autumn", "가을", "season", "수확과 단풍의 계절",
     r"\bautumn\b|\bfall\b(?! of)|\bharvest|\bwheat|\bhaystacks?\b|\bstacks of wheat|\bgleaners\b|\bvintage\b", r"가을|단풍|추수|낙엽|만종|이삭"),
    ("winter", "겨울", "season", "눈 덮인 고요한 풍경",
     r"\bwinter\b|\bsnow|\bskat(?:ing|ers?)\b|\bfrost|\bice\b|\bicy\b", r"겨울|눈 내|설경|설중|눈길"),
    ("christmas", "성탄", "season", "성탄과 경배의 이야기",
     r"\bnativity\b|\badoration of the (?:magi|shepherds|child|kings)\b|\bholy family\b|\bthe magi\b|\bchristmas\b|\bannunciation\b|\bflight into egypt\b",
     r"성탄|동방박사|수태고지|성가족|아기 예수|크리스마스"),
    ("night", "밤과 별", "mood", "달빛과 별빛, 밤의 정취",
     r"\bnight\b|\bnocturne\b|\bmoon(?:light|lit)?\b|\bstars?\b|\bstarry\b|\bevening\b|\btwilight\b|\bdusk\b|\bsunset\b", r"밤|달빛|별빛|별이|야경|저녁|황혼|노을|월하"),
    ("sea", "바다와 물", "subject", "바다, 강, 항구와 배",
     r"\bsea\b|\bseascape|\bocean\b|\bbeach\b|\bharbou?r\b|\bport\b|\bboats?\b|\bships?\b|\bwaves?\b|\bcoast|\bshore\b|\briver\b|\bmarine\b|\bbay\b",
     r"바다|해변|항구|파도|강변|강가|돛단배|나룻배|어선|포구|해안|뱃놀이"),
    ("flowers", "꽃과 정원", "subject", "꽃병, 정원, 꽃의 정물",
     r"\bflowers?\b|\bbouquet\b|\broses?\b|\blil(?:y|ies)\b|\birises\b|\bpeon(?:y|ies)\b|\bgarden\b|\bchrysanthemums?\b|\btulips?\b|\bpoppies\b",
     r"꽃|정원|화병|모란|국화|매화도|화훼"),
    ("portrait", "초상", "subject", "사람의 얼굴과 내면",
     r"\bportrait\b|\bself-portrait\b|\bmadame\b|\bmrs\.?\b|\bmr\.?\b|\blady\b|\bgirl\b|\bboy\b|\bwoman\b|\bman with\b|\bhead of\b",
     r"초상|자화상|부인|소녀|여인|미인도"),
    ("landscape", "풍경", "subject", "산과 들, 계곡의 풍경",
     r"\blandscape\b|\bview of\b|\bvalley\b|\bmountains?\b|\bfields?\b|\bforest\b|\bwoods\b|\bmeadow\b|\bhills?\b|\bcountryside\b",
     r"풍경|산수|계곡|들판|숲|금강산|인왕|산천|설산|산경"),
    ("stilllife", "정물", "subject", "탁자 위의 고요한 사물들",
     r"\bstill life\b|\bfruit\b|\bapples?\b|\bvase\b|\bbasket\b|\bpears?\b|\blemons?\b", r"정물|과일|사과|책가도"),
    ("myth", "신화와 성서", "subject", "신화와 성경 속 장면",
     r"\bmadonna\b|\bvirgin\b|\bchrist\b|\bcrucifixion\b|\bsaint\b(?![-‑])|\bst\.\s|\bvenus\b|\bapollo\b|\bdiana\b|\bbacchus\b|\bjupiter\b|\bmars\b|\bpsyche\b|\bcupid\b|\bjudith\b|\bdavid\b|\bmagdalen",
     r"성모|예수|그리스도|성인|비너스|신화|천사|성서|성경"),
    ("city", "도시와 일상", "subject", "거리, 카페, 사람들의 하루",
     r"\bstreet\b|\bboulevard\b|\bcaf[eé]\b|\bparis\b|\bcity\b|\bmarket\b|\bdance\b|\bdancers?\b|\bballet\b|\bcircus\b|\btheat(?:er|re)\b|\bstation\b",
     r"거리|카페|도시|시장|무희|춤|풍속|서당|씨름|빨래"),
    ("animals", "동물", "subject", "말, 새, 고양이와 호랑이",
     r"\bhorses?\b|\bdogs?\b|\bcats?\b|\bbirds?\b|\bcows?\b|\bcattle\b|\bsheep\b|\btiger\b|\blion\b|\bducks?\b|\bgeese\b|\bdeer\b|\bfish\b|\bhens?\b|\brooster\b",
     r"고양이|호랑이|사자|까치|물고기|영모|백마|군마|강아지|송아지|원숭이|두루미|기러기|화조|닭|오리"),
    ("korean", "한국의 미", "culture", "조선과 근현대 한국 미술",
     None, r"조선|한국|고려|정선|김홍도|신윤복|장승업|안견|이중섭|박수근|김환기"),
    ("asian", "동아시아", "culture", "중국과 일본의 회화와 판화",
     r"\bukiyo-?e\b|\bjapan\b|\bchina\b|\bedo period\b|\bming\b|\bqing\b|\bhokusai\b|\bhiroshige\b", r"우키요에|일본|중국|호쿠사이|히로시게"),
]
THEME_INDEX = {t[0]: t for t in THEMES}
THEME_RX = {t[0]: (re.compile(t[4], re.I) if t[4] else None, re.compile(t[5]) if t[5] else None) for t in THEMES}


COVER_HINT = {"korean": ["정선", "김홍도", "신윤복"], "asian": ["호쿠사이", "Hokusai", "Hiroshige"]}


def classify(w: dict, extra_text: str) -> list[str]:
    en = " ".join(filter(None, [w.get("title"), w.get("title_en"), extra_text]))
    ko = " ".join(filter(None, [w.get("title") if re.search(r"[가-힣]", w.get("title") or "") else "", extra_text]))
    out = []
    for tid, (rx_en, rx_ko) in THEME_RX.items():
        if (rx_en and rx_en.search(en)) or (rx_ko and rx_ko.search(ko)):
            out.append(tid)
    return out


# ------------------------------------------------------------------ 미술관
MUSEUM_ALIAS = {"chicago": "aic", "artic": "aic", "cleveland": "cma"}
EXTRA_MUSEUMS = {
    "aic": {"name_kr": "시카고 미술관", "name_en": "Art Institute of Chicago", "city": "미국 시카고",
            "description": "쇠라의 〈그랑드 자트 섬의 일요일 오후〉, 호퍼의 〈밤을 지새우는 사람들〉을 소장한 미국 대표 미술관. 퍼블릭 도메인 작품을 IIIF 고해상도로 공개합니다."},
    "cma": {"name_kr": "클리블랜드 미술관", "name_en": "Cleveland Museum of Art", "city": "미국 클리블랜드",
            "description": "6만여 점의 소장품을 CC0로 전면 개방한 오픈액세스 선도 미술관. 유럽 회화부터 아시아 미술까지 폭넓은 컬렉션을 갖추고 있습니다."},
}


def main():
    now = datetime.now(timezone.utc)
    exclude_unverified = os.environ.get("LETSART_EXCLUDE_UNVERIFIED") == "1"

    dg = load("digital_gallery_master_db.json", {}) or {}
    paint = load("art_paintings_master_db.json", {}) or {}
    expanded = load("expanded_art_categories_db.json", {}) or {}
    contemporary = load("contemporary_art_and_architecture_db.json", {}) or {}
    federated = load("federated_open_masterpieces.json", []) or []
    museums_cat = (load("top_museums_master_catalog.json", {}) or {}).get("museums", [])
    artists_dir = (load("master_artists_directory.json", {}) or {}).get("artists", [])
    stories = load("curated_behind_stories.json", {}) or {}
    docent_reg = load("artwork_video_docent_registry.json", {}) or {}
    palettes = load("enrich/palettes.json", {}) or {}
    last_run = load("state/last_collect_run.json", {}) or {}

    works: dict[str, dict] = {}
    en2ko: dict[str, str] = {}

    def remember_name(en, ko):
        en, ko = strip_paren(en), strip_paren(ko)
        if en and ko and re.search(r"[가-힣]", ko) and not is_unknown(en):
            en2ko.setdefault(en.lower(), ko)

    # ---------- 1) ECO 디지털 갤러리 (이용조건 미확인)
    if not exclude_unverified:
        for a in dg.get("artworks", []):
            remember_name(a.get("artist_name_en"), a.get("artist_name_kr"))
            tk, te = clean(a.get("title_kr")), clean(a.get("title_en"))
            desc = clean(a.get("description"))
            hist = clean(a.get("historical_background"))
            works[a["id"]] = {
                "id": a["id"], "title": tk or te, "title_en": te if te and te != tk else "",
                "artist": strip_paren(a.get("artist_name_kr")) or a.get("artist_name_en") or "",
                "artist_en": strip_paren(a.get("artist_name_en")), "year": a.get("year"),
                "medium": clean(a.get("medium")), "dims": clean(a.get("dimensions")),
                "museum_id": None, "source": "eco", "rights": "unverified",
                "source_url": a.get("external_source") or "",
                "img": a.get("image_url") or a.get("mobile_image_url"), "thumb": a.get("thumbnail_url") or a.get("image_url"),
                "artist_story": clean(a.get("behind_story")), "artist_bio": desc if desc else hist,
                "desc": "", "desc_en": "", "tags": " ".join(a.get("aesthetic_elements") or []),
                "korean": "한국" in (a.get("movement") or ""),
            }

    # ---------- 2) 큐레이션 명작/확장/현대 (R2 원본, 한국어 해설 보유)
    curated = list(paint.get("featured_masterpieces", []))
    for k, v in expanded.items():
        if k.startswith("featured_") and isinstance(v, list):
            curated += v
    for k in ("featured_contemporary_art", "featured_contemporary_architecture"):
        curated += contemporary.get(k, []) or []
    for a in curated:
        wid = a.get("id") or a.get("work_id")
        if not wid or not a.get("image_url"):
            continue
        remember_name(a.get("artist_name_en"), a.get("artist_name_kr"))
        mk = a.get("museum_key")
        mk = MUSEUM_ALIAS.get(mk, mk)
        base = works.get(wid, {})
        if base.get("source") == "eco" and mk == "eco_gallery":
            # ECO 수집분과 같은 작품: 한국어 해설만 보강
            d_ = clean(a.get("description"))
            if d_ and d_ != base.get("artist_bio"):  # ECO 해설 상당수는 작가 약력 복사본 → 작품 해설로 쓰지 않음
                base["desc"] = d_
            continue
        if mk == "eco_gallery" and exclude_unverified:
            continue
        tk, te = clean(a.get("title_kr")), clean(a.get("title_en"))
        works[wid] = {
            "id": wid, "title": tk or te, "title_en": te if te != tk else "",
            "artist": strip_paren(a.get("artist_name_kr")) or a.get("artist_name_en") or "",
            "artist_en": strip_paren(a.get("artist_name_en")), "year": a.get("year"),
            "medium": clean(a.get("medium")), "dims": clean(a.get("dimensions")),
            "museum_id": mk if mk and mk != "eco_gallery" else None,
            "museum_label": clean(a.get("museum")),
            "source": "curated" if mk != "eco_gallery" else "eco",
            "rights": "curated" if mk != "eco_gallery" else "unverified", "source_url": "",
            "img": a.get("image_url"), "thumb": a.get("thumbnail_url") or a.get("image_url"),
            "desc": clean(a.get("description")),
            "curator": real_note(a.get("curator_notes") or a.get("curator_commentary")),
            "history": clean(a.get("historical_background")),
            "desc_en": "", "tags": " ".join(a.get("aesthetic_elements") or []),
            "korean": a.get("category") == "asian_art" and ("한국" in (a.get("location") or a.get("museum") or "")),
        }

    # ---------- 3) 오픈액세스 (Met / CMA / AIC)
    for a in federated:
        if not a.get("remote_image_url"):
            continue
        src = a.get("museum_id") or a["id"].split("_")[0]
        en = strip_paren(a.get("artist_en") or a.get("artist") or "")
        ko = en2ko.get(en.lower(), "")
        works[a["id"]] = {
            "id": a["id"], "title": clean(a.get("title") or a.get("title_en")), "title_en": "",
            "artist": ko or ("작가 미상" if is_unknown(en) else en), "artist_en": "" if is_unknown(en) else en,
            "year": a.get("year"), "medium": clean(a.get("medium")), "dims": clean(a.get("dimensions")),
            "museum_id": src, "source": src, "rights": "pd" if src == "aic" else "cc0",  # AIC: Public Domain 이미지, Met·CMA: CC0
            "source_url": a.get("source_url") or "", "img": aic_size(a["remote_image_url"], 843),
            "thumb": aic_size(a.get("remote_thumb_url") or a["remote_image_url"], 400),
            "w": a.get("width"), "h": a.get("height"),
            "desc": "", "desc_en": clean(a.get("description_en") or a.get("alt_text")),
            "fun_en": clean(a.get("fun_fact_en")),
            "tags": " ".join(filter(None, [a.get("department"), a.get("classification"), a.get("style"), a.get("culture")])),
            "korean": "korea" in (a.get("culture") or "").lower(),
        }

    # ---------- 4) 작가 키, 연도, 주제, 스토리
    artist_dir = {strip_paren(x.get("name_en", "")).lower(): x for x in artists_dir}
    spec = stories.get("specific_works", {}) or {}
    spec_rx = []
    for key, v in spec.items():
        tm = [t.lower() for t in v.get("title_match", [])]
        am = [t.lower() for t in v.get("artist_match", [])]
        spec_rx.append((tm, am, clean(v.get("behind_story")), clean(v.get("source"))))

    for w in works.values():
        w["year_n"] = year_num(w.get("year"))
        name_key = w["artist_en"] or w["artist"]
        w["artist_id"] = None if is_unknown(name_key) or is_unknown(w["artist"]) else ("a-" + (slug(name_key) or hashlib.md5(name_key.encode()).hexdigest()[:10]))
        themes = classify(w, w.get("tags", ""))
        if w.get("korean") and "korean" not in themes:
            themes.append("korean")
        w["themes"] = themes
        hay_t = f"{w['title']} {w['title_en']}".lower()
        hay_a = f"{w['artist']} {w['artist_en']}".lower()
        for tm, am, story, src in spec_rx:
            if any(t in hay_t for t in tm) and any(x in hay_a for x in am):
                w["story"], w["story_src"] = story, src
                break
        reg = docent_reg.get(w["id"])
        if reg:
            w["video"] = {"title": reg.get("video_title"), "channel": reg.get("channel_name"), "url": reg.get("youtube_url")}
            w["review"] = clean(reg.get("review_summary"))
            w["takeaway"] = clean(reg.get("curator_takeaway"))
        if w["id"] in palettes:
            w["palette"] = palettes[w["id"]]

    playable = [w for w in works.values() if w.get("img")]

    # ---------- 5) 미술관 facet (실제 소장 기록만)
    mus_meta = {m["id"]: m for m in museums_cat}
    by_museum = defaultdict(list)
    for w in playable:
        if w.get("museum_id"):
            by_museum[w["museum_id"]].append(w)
    museums = []
    for mid, items in by_museum.items():
        meta = {**EXTRA_MUSEUMS.get(mid, {}), **mus_meta.get(mid, {})}
        label = meta.get("name_kr") or strip_paren(items[0].get("museum_label") or mid)
        # 대표 이미지: 미술관 사진 → 없으면 해설 있는 회화 → 회화
        rep = sorted(items, key=lambda x: (x.get("story") is None and x.get("review") is None, "painting" not in (x.get("tags") or "").lower() and x["source"] != "curated"))[0]
        cover = meta.get("image") or rep["img"]
        museums.append({
            "id": mid, "name": label, "name_en": meta.get("name_en") or "", "city": meta.get("city") or "",
            "desc": meta.get("description") or "", "count": len(items), "cover": cover,
            "thumb": rep["thumb"],
        })
        for w in items:
            w["museum_name"] = label
    museums.sort(key=lambda m: -m["count"])
    for w in playable:
        if not w.get("museum_name"):
            w["museum_name"] = strip_paren(w.get("museum_label") or "") if w.get("museum_id") else ""

    # ---------- 6) 작가 facet
    by_artist = defaultdict(list)
    for w in playable:
        if w["artist_id"]:
            by_artist[w["artist_id"]].append(w)
    artists = []
    for aid, items in by_artist.items():
        if len(items) < 2:
            continue
        en = items[0]["artist_en"]
        ko = next((i["artist"] for i in items if re.search(r"[가-힣]", i["artist"])), items[0]["artist"])
        d = artist_dir.get((en or "").lower(), {})
        items.sort(key=lambda x: (x.get("story") is None, x.get("source") == "eco" and not x.get("desc")))
        artists.append({
            "id": aid, "name": ko, "name_en": en if en != ko else "", "count": len(items),
            "life": d.get("lifespan", ""), "nation": d.get("nationality", ""), "movement": d.get("movement", ""),
            "bio": clean(d.get("description")), "avatar": d.get("avatar") or "", "thumb": items[0]["thumb"],
        })
    artists.sort(key=lambda a: -a["count"])

    # ---------- 7) 주제 facet
    by_theme = defaultdict(list)
    for w in playable:
        for t in w["themes"]:
            by_theme[t].append(w)
    themes = []
    rnd = random.Random(20261129)
    for tid, name, group, desc, *_ in THEMES:
        items = by_theme.get(tid, [])
        if not items:
            continue
        # 커버: 제목만으로도 주제에 맞는 작품 중 해설·큐레이션 보유작 우선 (태그로만 걸린 작품은 후순위)
        def by_title(x, tid=tid):
            return tid in classify({"title": x["title"], "title_en": x["title_en"]}, "")
        hint = COVER_HINT.get(tid, [])
        best = sorted(items, key=lambda x: (not any(h in x["artist"] for h in hint), not by_title(x), x["source"] not in ("curated",), x.get("story") is None and x.get("review") is None, not x.get("desc")))[0]
        themes.append({"id": tid, "name": name, "group": group, "desc": desc, "count": len(items),
                       "cover": best["img"], "thumb": best["thumb"]})

    # ---------- 8) 출력
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "works").mkdir(parents=True)

    def entry(w):
        e = {"i": w["id"], "t": w["title"], "a": w["artist"], "y": w.get("year") or "", "th": w["thumb"], "im": w["img"],
             "m": w.get("museum_name") or ""}
        if w.get("w") and w.get("h"):
            e["r"] = round(w["w"] / w["h"], 3)
        if w.get("story") or w.get("review") or w.get("desc"):
            e["s"] = 1  # 한국어 해설 보유
        return e

    def write_list(kind, lid, items, title, extra=None):
        p = OUT / "lists" / kind
        p.mkdir(parents=True, exist_ok=True)
        data = {"type": kind, "id": lid, "title": title, "count": len(items), "items": [entry(w) for w in items]}
        if extra:
            data.update(extra)
        (p / f"{lid}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    def sort_key(w):
        # 추천순: 작품 해설 > 한국어 제목 > 작가 이야기(한국어 도슨트 가능) > 연도
        return (w.get("story") is None and w.get("review") is None, not w.get("desc"),
                not re.search(r"[가-힣]", w.get("title") or ""), not w.get("artist_story"), w.get("year_n") or 9999)

    for m in museums:
        write_list("museum", m["id"], sorted(by_museum[m["id"]], key=sort_key), m["name"], {"meta": m})
    for t in themes:
        write_list("theme", t["id"], sorted(by_theme[t["id"]], key=sort_key), t["name"], {"meta": t})
    for a in artists:
        write_list("artist", a["id"], sorted(by_artist[a["id"]], key=lambda w: w.get("year_n") or 9999), a["name"], {"meta": a})

    # 하이라이트: 한국어 해설/스토리가 있는 작품 위주 (홈 히어로 & 기본 액자 재생목록)
    rich = [w for w in playable if w.get("story") or w.get("review") or (w["source"] == "curated" and w.get("desc"))]
    rest = [w for w in playable if w not in rich and (w.get("desc") or w.get("artist_story"))]
    rnd.shuffle(rest)
    highlights = rich + rest[: max(0, 120 - len(rich))]
    write_list("special", "highlights", highlights, "오늘의 명작")
    mix = playable[:]
    rnd.shuffle(mix)
    write_list("special", "mix", mix[:800], "전체 셔플")

    # 작품 상세 샤드 + 도슨트 스크립트
    shards = defaultdict(dict)
    for w in playable:
        shards[zlib.crc32(w["id"].encode()) % SHARDS][w["id"]] = detail(w)
    for n in range(SHARDS):
        (OUT / "works" / f"{n:03d}.json").write_text(json.dumps(shards.get(n, {}), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    search_rows = [[w["id"], w["title"], w["title_en"], w["artist"], w["artist_en"], w["thumb"], w.get("museum_name") or ""] for w in playable]
    (OUT / "search.json").write_text(json.dumps({"cols": ["id", "title", "title_en", "artist", "artist_en", "thumb", "museum"], "rows": search_rows},
                                                ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    facets = {"museums": museums, "themes": themes,
              "artists": [{k: a[k] for k in ("id", "name", "name_en", "count", "thumb", "avatar", "life")} for a in artists]}
    (OUT / "facets.json").write_text(json.dumps(facets, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    src_count = Counter(w["source"] for w in playable)
    stats = {
        "built_at": now.isoformat(timespec="seconds"),
        "works": len(playable),
        "with_korean_docent": sum(1 for w in playable if w.get("story") or w.get("review") or w.get("desc")),
        "museums": len(museums), "artists": len(artists), "themes": len(themes),
        "by_source": dict(src_count),
        "by_rights": dict(Counter(w["rights"] for w in playable)),
        "palettes": sum(1 for w in playable if w.get("palette")),
        "excluded_unverified": exclude_unverified,
        "last_collect": last_run,
    }
    (OUT / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    # 빌드 해시: 생성된 모든 파일 내용 기준 (내용이 바뀌면 브라우저/서비스워커 캐시가 자동 갱신됨)
    hasher = hashlib.sha256()
    for f in sorted(OUT.rglob("*.json")):
        if f.name != "stats.json":  # 빌드 시각만 바뀌는 파일은 제외
            hasher.update(f.name.encode()); hasher.update(f.read_bytes())
    h = hasher.hexdigest()[:12]
    (OUT / "manifest.json").write_text(json.dumps({"build": h, "built_at": stats["built_at"], "shards": SHARDS}), encoding="utf-8")

    # 레거시 헬스 파일도 실측값으로 갱신 (고정 100점 제거)
    srcs = (last_run.get("sources") or {}).values()
    attempted = len(list(srcs))
    succeeded = sum(1 for s in (last_run.get("sources") or {}).values() if s.get("status") == "success")
    (D / "collection_health_pulse.json").write_text(json.dumps({
        "version": "4.0.0", "last_monitored_at": stats["built_at"],
        "collector_sources_attempted": attempted, "collector_sources_succeeded": succeeded,
        "pipeline_health_score": round(succeeded / attempted * 100, 1) if attempted else None,
        "last_run_new_works": last_run.get("total_new"),
        "total_artworks_indexed": stats["works"], "by_source": stats["by_source"], "by_rights": stats["by_rights"],
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"작품 {stats['works']} · 미술관 {len(museums)} · 작가 {len(artists)} · 주제 {len(themes)} · 빌드 {h}")
    print("출처:", dict(src_count))


def detail(w: dict) -> dict:
    d = {k: w.get(k) for k in ("id", "title", "title_en", "artist", "artist_en", "artist_id", "year", "medium", "dims",
                               "museum_id", "museum_name", "source", "rights", "source_url", "img", "thumb", "themes",
                               "palette", "video", "desc_en", "story_src")}
    d = {k: v for k, v in d.items() if v not in (None, "", [])}
    # 본문 해설 (화면 표시용)
    body = []
    if w.get("story"):
        body.append({"h": "작품 이야기", "p": w["story"]})
    if w.get("review"):
        body.append({"h": "도슨트 해설", "p": w["review"]})
    if w.get("desc"):
        body.append({"h": "작품 해설", "p": w["desc"]})
    if w.get("history") and w.get("history") != w.get("desc"):
        body.append({"h": "시대 배경", "p": w["history"]})
    if w.get("curator"):
        body.append({"h": "큐레이터 노트", "p": w["curator"]})
    if w.get("artist_story"):
        body.append({"h": "작가 이야기", "p": w["artist_story"]})
    elif w.get("artist_bio"):
        body.append({"h": "작가 소개", "p": w["artist_bio"]})
    if body:
        d["body"] = body
    if w.get("fun_en"):
        d["fun_en"] = w["fun_en"]
    d["docent"] = docent_script(w)
    d["caption"] = caption(w)
    return d


def real_note(s):
    """'기법: ... 뛰어난 미학적 구성을 보여주는 작품.' 같은 자동 생성 문구는 버린다."""
    s = clean(s)
    if not s or s.startswith("기법:") or "미학적 구성을 보여주는" in s:
        return ""
    return s


def caption(w):
    """로어서드에 표시할 한 줄 요약."""
    for key in ("takeaway", "desc", "review", "story"):
        s = sentences(w.get(key) or "", 140)
        if s:
            return s[0]
    return ""


def docent_script(w: dict) -> list[dict]:
    """음성 도슨트 문장 목록. lang 별로 브라우저 TTS 음성을 고른다."""
    out = []
    title = w["title"]
    artist = w["artist"] if not is_unknown(w["artist"]) else ""
    has_ko_title = bool(re.search(r"[가-힣]", title or ""))
    t = f"〈{title}〉" if has_ko_title else title
    out.append({"l": "ko", "t": f"{artist}의 {t}입니다." if artist else f"{t}입니다."})
    y = w.get("year")
    mk = medium_ko(w.get("medium") or "")
    yy = f"{y}년" if isinstance(y, int) or (isinstance(y, str) and re.fullmatch(r"\d{3,4}", y.strip())) else (f"{y}에" if y else "")
    if yy and mk:
        out.append({"l": "ko", "t": f"{yy.rstrip('에')}, {mk}로 완성한 작품입니다." if yy.endswith("년") else f"{yy} {mk}로 완성한 작품입니다."})
    elif yy:
        out.append({"l": "ko", "t": f"{yy.rstrip('에')}에 제작되었습니다." if yy.endswith("년") else f"{yy} 제작되었습니다."})
    if w.get("museum_name"):
        out.append({"l": "ko", "t": f"현재 {w['museum_name']}에 소장되어 있습니다."})

    ko_body = w.get("story") or w.get("review") or w.get("desc") or ""
    body_s = sentences(ko_body, 560)
    if body_s:
        out += [{"l": "ko", "t": s} for s in body_s]
        if w.get("takeaway"):
            out.append({"l": "ko", "t": w["takeaway"]})
    elif w.get("artist_story") or w.get("artist_bio"):
        a = sentences(w.get("artist_story") or w.get("artist_bio"), 360)
        if a:
            out.append({"l": "ko", "t": "작가에 대해 조금 더 들려드릴게요."})
            out += [{"l": "ko", "t": s} for s in a]
    elif w.get("desc_en"):
        out.append({"l": "ko", "t": "미술관의 영문 해설을 들려드립니다."})
        out += [{"l": "en", "t": s} for s in sentences(w["desc_en"], 420)]
    return out


if __name__ == "__main__":
    main()
