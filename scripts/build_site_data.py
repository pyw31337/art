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
  data/v2/search/paintings.json    검색 인덱스 · 명화 (검색할 때만 지연 로딩, 작가·미술관·썸네일 주소는 사전으로 압축)
  data/v2/search/photos.json       검색 인덱스 · 풍경 사진 (명화 결과가 모자랄 때만 로딩)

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
  data/enrich/focal.json                   작품별 초점(얼굴·돌출 영역 실측) → 목록 항목의 "f"
  data/enrich/focal_manual.json            초점 수동 보정 (실측보다 우선)

환경변수:
  LETSART_INCLUDE_UNVERIFIED=1   이용조건 미확인 원천(ECO)을 공개 카탈로그에 임시 포함
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import random
import re
import shutil
import sys
import unicodedata
import urllib.parse
import zlib
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
OUT = D / "v2"
PAGES = ROOT / "w"          # 작품별 정적 상세 페이지 (w/<작품ID>.html)
SHARDS = 128
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog as cat_lib  # noqa: E402
from lib.r2 import public_url  # noqa: E402
from lib.blurb import short_blurb  # noqa: E402
from lib.ko_artists import canon as ko_artist_canon, is_nonperson as ko_nonperson, is_unknown_en as ko_unknown_en, strip_bio as ko_strip_bio, alias as ko_alias, tidy_name as ko_tidy  # noqa: E402
from collect.photo_collector import PHOTO_THEMES  # noqa: E402
from lib import unified  # noqa: E402
PHOTO_THEME_NAMES = {t[0]: (t[1], t[2]) for t in PHOTO_THEMES}
from lib import docent as docent_lib  # noqa: E402
from lib import profiles as prof_lib  # noqa: E402
from lib import textfix  # noqa: E402
from lib import display_format as dfmt  # noqa: E402
SPOKEN: dict = {}

SITE = (cat_lib.load_json(ROOT / "config" / "site.json", {}) or {}).get("base_url", "https://pyw31337.github.io/art/")
WRITTEN: set[Path] = set()


def write_if_changed(path: Path, text: str):
    """내용이 같으면 파일을 건드리지 않는다 → 매일 빌드해도 git 변경량이 실제 바뀐 만큼만 생김."""
    path.parent.mkdir(parents=True, exist_ok=True)
    WRITTEN.add(path.resolve())
    try:
        if path.read_text(encoding="utf-8") == text:
            return
    except OSError:
        pass
    path.write_text(text, encoding="utf-8")


def dump(path: Path, data, pretty=False):
    write_if_changed(path, json.dumps(data, ensure_ascii=False, indent=2 if pretty else None, separators=None if pretty else (",", ":")))


def remove_stale(root: Path, pattern: str):
    for f in root.rglob(pattern):
        if f.resolve() not in WRITTEN:
            f.unlink()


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
    # 원천(위키데이터 등)에 HTML 엔티티가 그대로 들어온다 — Q27980514의 영어 레이블
    # 'Vulcan &#32; and&#32; Maia'. 화면에 &#32;가 보이지 않게 빌드 때 한 번 풀어 준다.
    s = html.unescape(str(s))
    s = EMOJI.sub("", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = dfmt.tidy_space(s, zero_width=False)  # NBSP·전각 공백 정리 (제로폭 문자는 도슨트 문장 해시 보존을 위해 표시 정제 단계에서만 제거)
    return textfix.fix_text(s)  # 원문의 알려진 오기 교체 (config/text_fixes.json)


def sentences(text: str, limit_chars: int = 520) -> list[str]:
    text = clean(text).replace("\n", " ")
    if not text:
        return []
    parts = textfix.split_sentences(text)  # 'P.' 같은 이름 머리글자·약어에서는 나누지 않는다
    merged = []
    for p in parts:  # 한국어 문장 속 머리글자('로스앤젤레스의 J. 폴 게티')에서 끊긴 것은 다음 문장과 잇는다
        if merged and re.search(r"(?:^|\s)[A-Z]\.$", merged[-1].strip()):
            merged[-1] = merged[-1].rstrip() + " " + p.lstrip()
        else:
            merged.append(p)
    parts = merged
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
    s = str(y).strip()
    if not s:
        return None
    # 기원전 / BCE / BC 표기 처리 (예: "330-320 BCE", "about 2495–2345 BCE", "기원전 500년")
    m_bc = re.search(r"(?:기원전\s*(\d{1,4})|(\d{1,4})\s*(?:[–\-~]|to)?\s*\d{0,4}\s*B\.?C\.?E?\.?)", s, re.I)
    if m_bc:
        v = int(m_bc.group(1) or m_bc.group(2))
        return -v if v > 0 else v
    m_neg = re.match(r"^(-\d{1,4})\b", s)
    if m_neg:
        return int(m_neg.group(1))
    m = re.search(r"(\d{3,4})", s)
    if m:
        v = int(m.group(1))
        if v <= 2035:
            return v
    m_c = re.search(r"(\d{1,2})(?:st|nd|rd|th)\s+century", s, re.I)
    if m_c:
        c = int(m_c.group(1))
        v = (c - 1) * 100 + 50
        return -v if re.search(r"B\.?C\.?E?\.?", s, re.I) else v
    return None


UNKNOWN = {"", "unknown", "unknown artist", "작가 미상", "미상", "anonymous", "none"}


def aic_size(url: str, width: int) -> str:
    """AIC IIIF 는 공개 최대 폭이 843px. 더 큰 요청은 리다이렉트되며 일부 브라우저에서 차단된다."""
    if "artic.edu/iiif" in (url or ""):
        return re.sub(r"/full/[^/]+/", f"/full/{width},/", url)
    return url


def safe_link(url: str | None) -> str:
    """https 이고 기본 포트인 주소만 '원문 보기'로 연결한다."""
    url = (url or "").strip()
    return url if re.match(r"^https://[^/:]+(/|$)", url) else ""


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



sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import ko_title_rules as ko_rules  # noqa: E402
_MT_PATH = Path(__file__).resolve().parents[1] / "data" / "enrich" / "ko_titles_mt.json"
mt_titles = json.loads(_MT_PATH.read_text(encoding="utf-8")).get("titles", {}) if _MT_PATH.exists() else {}
# 번역기가 제목을 따옴표로 감싼 경우('수확자들', 『주사위 놀이』) 벗긴다
mt_titles = {k: re.sub(r"^[『「‘'\"“]+|[』」’'\"”]+$", "", v).strip() for k, v in mt_titles.items()}


EMU_NOIMG = "590a15ac5efb6ff522dac2a29ea544bb49ac3f109ac2466a501178fe34cc6a7c"  # e뮤지엄 '이미지가 없습니다' 기본 그림 (R2 blob 해시)


def generate_ko_title(title: str) -> str:  # (사용 안 함 — 한 단어로 줄이는 예전 규칙. ko_title_rules 로 교체 2026-12-03)
    """공식 한글명이 없을 때 규칙으로 한글 제목을 만든다. 원제는 항상 병기된다.
    모든 작품이 한글 제목을 갖도록 최대한 생성한다."""
    if not title:
        return ""
    t = title.strip()
    # 확장된 패턴 (유명 작품 + 흔한 주제)
    rules = [
        (r"(?i)\bthe starry night\b", "별이 빛나는 밤"),
        (r"(?i)\bsunflowers?\b", "해바라기"),
        (r"(?i)\bwater lilies\b", "수련"),
        (r"(?i)\bthe scream\b", "절규"),
        (r"(?i)\bimpression, sunrise\b", "인상, 해돋이"),
        (r"(?i)\bself[- ]portrait\b", "자화상"),
        (r"(?i)\bportrait of\b", "초상"),
        (r"(?i)\blandscape\b", "풍경"),
        (r"(?i)\bstill life\b", "정물"),
        (r"(?i)\bnude\b", "누드"),
        (r"(?i)\bflowers?\b", "꽃"),
        (r"(?i)\bsea\b|\bseascape\b|\bocean\b", "바다"),
        (r"(?i)\bmountain\b", "산"),
        (r"(?i)\briver\b", "강"),
        (r"(?i)\bcity\b", "도시"),
        (r"(?i)\bstreet\b", "거리"),
        (r"(?i)\bbridge\b", "다리"),
        (r"(?i)\bchurch\b|\bcathedral\b", "성당"),
        (r"(?i)\bgarden\b", "정원"),
        (r"(?i)\bforest\b|\bwoods\b", "숲"),
        (r"(?i)\bsunset\b|\bsunrise\b", "일출"),
        (r"(?i)\bmoon\b|\bfull moon\b", "달"),
        (r"(?i)\bnight\b", "밤"),
        (r"(?i)\bwinter\b", "겨울"),
        (r"(?i)\bspring\b", "봄"),
        (r"(?i)\bsummer\b", "여름"),
        (r"(?i)\bautumn\b|\bfall\b", "가을"),
        (r"(?i)\brain\b", "비"),
        (r"(?i)\bsnow\b", "눈"),
        (r"(?i)\bwoman\b|\bgirl\b", "여인"),
        (r"(?i)\bman\b", "남자"),
        (r"(?i)\bchild\b|\bchildren\b", "아이"),
        (r"(?i)\bfamily\b", "가족"),
        (r"(?i)\bmother\b", "어머니"),
        (r"(?i)\bhorse\b", "말"),
        (r"(?i)\bdog\b", "개"),
        (r"(?i)\bcat\b", "고양이"),
        (r"(?i)\bbird\b", "새"),
        (r"(?i)\btree\b", "나무"),
        (r"(?i)\bhouse\b|\bhome\b", "집"),
        (r"(?i)\bwindow\b", "창"),
        (r"(?i)\btable\b", "탁자"),
        (r"(?i)\bvase\b", "꽃병"),
        (r"(?i)\bbook\b", "책"),
        (r"(?i)\bmusic\b", "음악"),
        (r"(?i)\bdance\b", "춤"),
        (r"(?i)\bwar\b|\bbattle\b", "전쟁"),
        (r"(?i)\bpeace\b", "평화"),
        (r"(?i)\blove\b", "사랑"),
        (r"(?i)\bdeath\b", "죽음"),
        (r"(?i)\bangel\b", "천사"),
        (r"(?i)\bvirgin\b|\bmadonna\b", "성모"),
        (r"(?i)\bchrist\b|\bjesus\b", "그리스도"),
        (r"(?i)\bsaint\b", "성인"),
    ]
    for pat, ko in rules:
        if re.search(pat, t):
            return ko
    # 여전히 없으면 원제를 정리해 한글 제목으로 사용 (너무 길면 자름)
    cleaned = re.sub(r"\s*\(.*?\)\s*", " ", t).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) > 40:
        cleaned = cleaned[:35].rsplit(" ", 1)[0] + "…"
    return cleaned if cleaned else t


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
MUSEUM_ALIAS = {"chicago": "aic", "artic": "aic", "cleveland": "cma",
                "british_museum": "fitzwilliam"}  # 예전 큐레이션 'british_museum' 항목은 실제로 피츠윌리엄 박물관 소장작

# ------------------------------------------------------------------ 이용조건 단계 (기본 추천·셔플은 확인된 작품부터)
# 0: 미술관이 CC0·퍼블릭 도메인으로 공개 (메트·클리블랜드·시카고)
# 1: 렛츠아트 큐레이션 (R2 원본, 각 미술관 공개 이미지)
# 2: 이용조건 확인 중 (ECO 디지털 갤러리) → 데이터는 그대로 두고, 기본 노출 순서만 뒤로 보낸다
RIGHTS_TIER = {"cc0": 0, "pd": 0, "open": 0, "kogl": 0, "curated": 1}


def rights_tier(w: dict) -> int:
    return RIGHTS_TIER.get(w.get("rights") or "", 2)


# 통합 테마·주제 목록 한 파일에 담는 최대 작품 수 (목록 파일 크기·저장소 용량 관리 — 좋은 작품부터 담는다)
THEME_MAX = 1500
TOPIC_MAX = 800
# 배경화면(wp-*) 목록 상한 — Pexels 수집 확대(2026-12-20)로 1500 을 금방 넘어서 별도 상한을 둔다.
# 수만 장까지 늘어나도 화면이 목록 전체를 한 번에 받지 않도록 **테마별 샤딩**한다(2026-12-21).
#  · lists/theme/wp-*.json      인덱스(첫 페이지 items + meta.orient_counts·pages·page_size)
#  · lists/wp/<wp-id>/<n>.json  n≥1 이후 페이지 샤드 (WALLPAPER_PAGE_SIZE 장씩)
# wallpapers.html 은 인덱스만 먼저 받고 스크롤할 때 샤드를 이어 받는다(LA.listShard).
# 액자(frame.html)·컬렉션은 기존처럼 LA.list(ref) 로 전체 페이지를 합쳐 받는다.
WALLPAPER_THEME_MAX = 50000
WALLPAPER_PAGE_SIZE = 600

# 작품이 이보다 적은 소장처는 '미술관' 목록 맨 위에 따로 세우지 않고 '큐레이션 명작' 한 묶음으로 보여준다
MINOR_MUSEUM_MAX = 49

# ------------------------------------------------------------------ 액자 적합도: 공예·유물 분리
# 액자 화면에는 회화·드로잉·판화가 어울린다. 검·유리병·필사본 낱장 같은 입체·유물은 '공예·유물' 컬렉션으로 따로 둔다.
OBJECT_DEPTS = re.compile(r"medieval art|applied arts|greek and roman|arts of greece|textiles?|decorative art|arms and armor|"
                          r"musical instruments|egyptian|ancient near eastern|costume|islamic art|arts of the americas|"
                          r"african art|oceania|sculpture and decorative", re.I)
OBJECT_CLASS = re.compile(r"furniture|musical instrument|vessel|ceramics?|glass|metalwork|arms|armor|textile|jewelry|coin|"
                          r"sculpture|vase|manuscript", re.I)
OBJECT_MEDIUM = re.compile(r"\b(glass|ceramic|porcelain|stoneware|earthenware|faience|terracotta|bronze|steel|iron|silver|gilt|"
                           r"enamel|(?<!on )ivory(?! (?:wove|laid|paper|card))|jade|marble|alabaster|limestone|wool|linen|cotton|lacquer|parchment|vellum|bone|shell)\b", re.I)
PAINT_DEPTS = re.compile(r"painting|prints|drawings|photograph|modern and contemporary", re.I)
PAINT_MEDIUM = re.compile(r"\b(oil|tempera|watercolou?r|gouache|pastel|acrylic|fresco|canvas|panel|ink|chalk|graphite|"
                          r"charcoal|crayon|woodblock|etching|lithograph|engraving|drawing)\b", re.I)


def is_object(dept: str, cls: str, medium: str) -> bool:
    """회화가 아닌 입체·유물로 보이는지 (부서·분류·재료 표기 기준 추정)."""
    dept, cls, medium = dept or "", cls or "", medium or ""
    if PAINT_DEPTS.search(dept) and not (OBJECT_CLASS.search(cls) and "paint" not in cls.lower()):
        return False  # 회화·판화·드로잉 부서 (상아·에나멜에 그린 세밀 초상화도 회화)
    painted = bool(PAINT_MEDIUM.search(medium)) or "paint" in cls.lower() or "drawing" in cls.lower() or "print" in cls.lower()
    if re.search(r"parchment|vellum", medium, re.I):
        return True  # 필사본 낱장은 그림이 있어도 액자 기본 재생에서는 뺀다
    if OBJECT_CLASS.search(cls) and "paint" not in cls.lower():
        return True
    if OBJECT_DEPTS.search(dept) and not painted:
        return True
    return bool(OBJECT_MEDIUM.search(medium)) and not painted
# 소장처 id 정정: 데이터 원천이 잘못 붙인 id 를 실제 소장처로 돌린다.
#  louvre_paris — id 는 루브르처럼 보이지만 expanded_art_categories_db 의 로댕 작품이 쓰던 키다(표시 이름도 '파리 로댕 미술관').
MUSEUM_ALIASES = {
    "louvre_paris": "rodin",
}

EXTRA_MUSEUMS = {
    "europeana": {"name_kr": "유로피아나", "name_en": "Europeana", "city": "유럽 여러 기관",
                  "description": "유럽 3,000여 문화기관의 디지털 소장품을 한곳에 모은 EU 문화유산 플랫폼. 퍼블릭 도메인·CC0·CC BY 처럼 자유롭게 쓸 수 있는 이미지만 모았습니다 (제공 기관은 작품마다 표시)."},
    "smithsonian": {"name_kr": "스미소니언 협회 (기타 소장품)", "name_en": "Smithsonian Institution", "city": "미국 워싱턴 D.C.",
                    "description": "스미소니언 박물관들의 오픈액세스 CC0 소장품 가운데 미술관 밖(자연사·기록 등)에서 온 이미지."},
    "si_african": {"name_kr": "스미소니언 국립 아프리카 미술관", "name_en": "National Museum of African Art", "city": "미국 워싱턴 D.C.",
                   "description": "아프리카 전통·현대 미술을 모은 스미소니언 미술관. 오픈액세스 CC0 이미지."},
    "si_nmaahc": {"name_kr": "스미소니언 국립 흑인 역사문화 박물관", "name_en": "National Museum of African American History and Culture", "city": "미국 워싱턴 D.C.",
                  "description": "미국 흑인의 역사와 문화를 사진·기록으로 전하는 국립 박물관. 오픈액세스 CC0 이미지."},
    "si_nmah": {"name_kr": "스미소니언 국립 미국사 박물관", "name_en": "National Museum of American History", "city": "미국 워싱턴 D.C.",
                "description": "미국의 생활사·디자인·사진을 모은 국립 박물관. 오픈액세스 CC0 이미지."},
    "si_saam": {"name_kr": "스미소니언 미국 미술관", "name_en": "Smithsonian American Art Museum", "city": "미국 워싱턴 D.C.",
                "description": "미국 미술 300여 년을 아우르는 스미소니언의 미술관. 오픈액세스 CC0 이미지."},
    "si_npg": {"name_kr": "스미소니언 국립 초상화 갤러리", "name_en": "National Portrait Gallery", "city": "미국 워싱턴 D.C.",
               "description": "미국을 만든 사람들의 초상을 모은 국립 갤러리. 오픈액세스 CC0 이미지."},
    "si_asian": {"name_kr": "스미소니언 국립 아시아 미술관", "name_en": "National Museum of Asian Art", "city": "미국 워싱턴 D.C.",
                 "description": "프리어·새클러 갤러리 — 중국·일본·한국·이슬람 미술. 오픈액세스 CC0 이미지."},
    "si_cooper": {"name_kr": "쿠퍼 휴잇 스미소니언 디자인 박물관", "name_en": "Cooper Hewitt", "city": "미국 뉴욕",
                  "description": "미국 유일의 국립 디자인 박물관 — 오브제·포스터·벽지·드로잉. 오픈액세스 CC0 이미지."},
    "si_hirshhorn": {"name_kr": "허시혼 미술관", "name_en": "Hirshhorn Museum and Sculpture Garden", "city": "미국 워싱턴 D.C.",
                     "description": "스미소니언의 현대미술관과 조각 정원. 오픈액세스 CC0 이미지."},
    "aic": {"name_kr": "시카고 미술관", "name_en": "Art Institute of Chicago", "city": "미국 시카고",
            "description": "쇠라의 〈그랑드 자트 섬의 일요일 오후〉, 호퍼의 〈밤을 지새우는 사람들〉을 소장한 미국 대표 미술관. 퍼블릭 도메인 작품을 IIIF 고해상도로 공개합니다."},
    "nga": {"name_kr": "워싱턴 내셔널 갤러리", "name_en": "National Gallery of Art", "city": "미국 워싱턴 D.C.",
            "description": "다빈치의 〈지네브라 데 벤치〉를 소장한, 미국을 대표하는 국립미술관. 오픈액세스 이미지 6만여 점을 CC0로 공개합니다."},
    "cma": {"name_kr": "클리블랜드 미술관", "name_en": "Cleveland Museum of Art", "city": "미국 클리블랜드",
            "description": "6만여 점의 소장품을 CC0로 전면 개방한 오픈액세스 선도 미술관. 유럽 회화부터 아시아 미술까지 폭넓은 컬렉션을 갖추고 있습니다."},
}


# 시대 (id, 이름, 시작 연도, 끝 연도, 범위, 설명) — 범위 western: 한국·동아시아 제외 / korean: 한국의 미 주제만
ERAS = [
    ("renaissance", "르네상스", 1400, 1599, "western", "원근법과 인체, 신과 인간의 이야기"),
    ("baroque", "바로크", 1600, 1749, "western", "빛과 어둠, 극적인 순간"),
    ("joseon", "조선 후기", 1700, 1910, "korean", "진경산수와 풍속화"),
    ("rococo", "로코코와 신고전", 1750, 1819, "western", "우아한 살롱과 고전의 부활"),
    ("romantic", "낭만과 사실", 1820, 1859, "western", "격정의 낭만, 있는 그대로의 사실"),
    ("impression", "인상주의 시대", 1860, 1899, "western", "빛과 색, 도시와 야외의 순간"),
    ("modern", "20세기", 1900, 1970, "western", "형태와 색의 해방"),
]

# 제작 연도가 적히지 않은 한국 회화 중 조선 후기 화가 작품 (활동기로 시대를 정한다)
JOSEON_PAINTERS = ("김홍도", "정선", "신윤복", "강세황", "김득신", "이인문", "김정희", "심사정", "윤두서", "장승업", "최북", "이명기", "조희룡", "허련", "전기", "김수철", "변상벽", "이재관")


def main():
    now = datetime.now(timezone.utc)
    # Fail closed: 작품 이용조건이 검증되지 않은 ECO 자료는 공개 산출물에서 기본 제외한다.
    # 원본 수집 데이터는 유지하며, 명시적인 1회 검토 작업에서만 INCLUDE_UNVERIFIED=1로 포함한다.
    exclude_unverified = os.environ.get("LETSART_INCLUDE_UNVERIFIED") != "1"

    dg = {} if exclude_unverified else (load("digital_gallery_master_db.json", {}) or {})
    paint = load("art_paintings_master_db.json", {}) or {}
    expanded = load("expanded_art_categories_db.json", {}) or {}
    contemporary = load("contemporary_art_and_architecture_db.json", {}) or {}
    federated = list(cat_lib.load_catalog().values())   # 시드 + 모든 수집 노드 원장 (작품 ID 로 중복 제거)
    media_map = cat_lib.load_media()                     # 노드가 외장하드·R2 에 저장한 이미지
    wiki_works = load("enrich/wiki_works.json", {}) or {}
    ko_dict = load_ko_titles()
    ko_manual_keys = {(a_, title_key(en_)) for a_, rows_ in (cat_lib.load_json(ROOT / "config/ko_titles_manual.json", {}) or {}).items() if not a_.startswith("_") for en_ in rows_}
    ko_cols = load_ko_cols()
    wiki_artists = load("enrich/wiki_artists.json", {}) or {}
    audio_map = load_audio()
    SPOKEN.update(docent_lib.load_spoken())  # 로컬 LLM 이 다듬은 구어체 스크립트
    DESC_KO_AI.update(docent_lib.load_desc_ko_ai())  # 미술관 영문 해설의 AI 한국어 번역
    videos = load("media/youtube_videos.json", {}) or {}
    manual_links = (load("media/manual_links.json", {}) or {}).get("links", [])
    museums_cat = (load("top_museums_master_catalog.json", {}) or {}).get("museums", [])
    artists_dir = (load("master_artists_directory.json", {}) or {}).get("artists", [])
    stories = load("curated_behind_stories.json", {}) or {}
    docent_reg = load("artwork_video_docent_registry.json", {}) or {}
    palettes = load("enrich/palettes.json", {}) or {}
    # 작품별 초점(주인공 위치): scripts/enrich/focal_points.py 실측 + focal_manual.json 수동 보정(우선)
    focal = load("enrich/focal.json", {}) or {}
    for k, v in (load("enrich/focal_manual.json", {}) or {}).items():
        if isinstance(v, list) and len(v) >= 6:
            focal[k] = [round(float(x), 3) for x in v[:6]] + [3]
    last_run = cat_lib.latest_collect_run()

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
            # 표시 정제(원본 raw 보존): 영문 원제가 제목 칸에 그대로 든 경우 원제 하나만,
            # description=historical_background 겹침은 뒤의 표시 정제 패스에서 한 번만 남긴다.
            tk, te = dfmt.canonical_title(clean(a.get("title_kr")), clean(a.get("title_en")))
            works[a["id"]] = {
                "id": a["id"], "title": tk, "title_en": te,
                "artist": strip_paren(a.get("artist_name_kr")) or a.get("artist_name_en") or "",
                "artist_en": strip_paren(a.get("artist_name_en")), "year": a.get("year"),
                "medium": dfmt.format_medium(clean(a.get("medium"))), "dims": dfmt.format_dimensions(clean(a.get("dimensions"))),
                "museum_id": None, "source": "eco", "rights": "unverified",
                # ECO 원문 주소는 http + 8020 포트라 브라우저 보안 경고가 뜨고 끊기기 쉽다 → 링크하지 않고 공식 검색 링크로 안내
                "source_url": safe_link(a.get("external_source")),
                "img": a.get("image_url") or a.get("mobile_image_url"), "thumb": a.get("thumbnail_url") or a.get("image_url"),
                "artist_story": clean(a.get("behind_story")),
                "desc": clean(a.get("description")), "history": clean(a.get("historical_background")),
                # 자동 생성 감상 포인트('기법: … 미학적 구성을 보여주는 작품.')는 curator_note 가 '' 로 숨긴다
                "curator": dfmt.curator_note(a.get("curator_notes") or a.get("curator_commentary")),
                "desc_en": "", "tags": " ".join(a.get("aesthetic_elements") or []),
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

    # ---------- 2-2) 조각 명작 (렛츠아트가 고른 목록 · 위키미디어 공용의 자유 이용 사진)
    #  미술관 API 에 없는 대표 조각(베일을 쓴 그리스도, 베르니니, 카노바, 로댕 …)을 한국어 해설과 함께 넣는다.
    #  사진 주소·라이선스는 scripts/enrich/commons_sculptures.py 가 공용 API 로 확인해 적어 둔 값을 그대로 쓴다.
    sculpt_db = load("curated_sculptures.json", {}) or {}

    def _own(u):
        """위키미디어 주소 → 자체 보관본(assets/sculpt/<sha256 앞 12자>.webp). 보관본이 없으면 원래 주소."""
        if not u:
            return u
        rel = "assets/sculpt/" + hashlib.sha256(u.encode()).hexdigest()[:12] + ".webp"
        return rel if (ROOT / rel).exists() else u
    sculpt_works: list[dict] = []
    for a in sculpt_db.get("sculptures", []):
        if not a.get("img") or not a.get("id"):
            continue
        wid = a["id"]
        rights = a.get("rights") or "open"
        title_ko, title_en = clean(a.get("title_kr")), clean(a.get("title_en"))
        artist_ko, artist_en = strip_paren(a.get("artist_name_kr")), strip_paren(a.get("artist_name_en"))
        remember_name(artist_en, artist_ko)
        w_ = {
            "id": wid, "title": title_ko or title_en, "title_en": title_en if title_en != (title_ko or title_en) else "",
            "artist": artist_ko or artist_en or "작가 미상", "artist_en": artist_en,
            "year": a.get("year"), "medium": clean(a.get("medium")), "dims": clean(a.get("dimensions")),
            "museum_id": a.get("museum_key") or None, "museum_label": clean(a.get("museum")),
            "source": "wd", "rights": rights,
            "source_url": a.get("source_url") or a.get("image_page") or "",
            "img": _own(a.get("img")), "thumb": _own(a.get("thumb")), "w": a.get("w"), "h": a.get("h"),
            "desc": clean(a.get("description")), "desc_en": "", "curator": real_note(a.get("curator_notes")),
            "tags": " ".join(a.get("aesthetic_elements") or []), "genre": "sculpture",
            "fame": a.get("fame") or 60, "object": True,  # 조각은 회화 목록(오늘의 명작·셔플)에 섞지 않는다
            "image_page": a.get("image_page") or "",
            "license": a.get("license") if rights in ("open", "kogl") else "",
            "credit": a.get("credit") or "", "license_url": a.get("license_url") or "",
            "korean": "대한민국" in (a.get("location") or ""), "subj": [], "origin": "",
        }
        works[wid] = w_
        sculpt_works.append(w_)

    # 잘못 올라간 대표 이미지 교정 (config/image_fixes.json) — 예전 이미지로 잰 초점은 버린다
    try:
        image_fixes = json.loads((ROOT / "config" / "image_fixes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        image_fixes = {}
    for wid, fx in image_fixes.items():
        if wid.startswith("_") or wid not in works or not isinstance(fx, dict):
            continue
        works[wid]["img"] = fx.get("img") or works[wid]["img"]
        works[wid]["thumb"] = fx.get("thumb") or fx.get("img") or works[wid]["thumb"]
        focal.pop(wid, None)

    # ---------- 3) 오픈액세스 (Met / CMA / AIC)
    try:
        aic_commons = json.loads((ROOT / "data/enrich/aic_commons.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        aic_commons = {}
    # Met 원본 주소 재해석 (scripts/node/letsart_node.py 가 404 때 API 로 다시 찾아 남긴 노드별 파일)
    # 미술관 CDN 주소를 그대로 보여 주는 기관(Met)은 예전 주소가 죽으면 화면이 깨지므로, 다시 찾은 주소를 쓴다.
    met_urls: dict = {}
    for f in sorted((D / "enrich" / "met_image_urls").glob("*.jsonl")):
        for rec in cat_lib.read_jsonl(f):
            if rec.get("id") and rec.get("url"):
                met_urls[rec["id"]] = rec
    for a in federated:
        if not a.get("remote_image_url"):
            continue
        src = a.get("museum_id") or a["id"].split("_")[0]
        prefix = a["id"].split("_")[0]   # 수집 출처 (met·aic·cma·nga·wd)
        en = strip_paren(a.get("artist_en") or a.get("artist") or "")
        ko = en2ko.get(en.lower(), "")
        if a.get("artist") and re.search(r"[가-힣]", a.get("artist") or "") and not is_unknown(a["artist"]):
            ko = ko or strip_paren(a["artist"])  # 위키데이터 한국어 작가 이름
            remember_name(en, a["artist"])
        m = media_map.get(a["id"])
        mu = met_urls.get(a["id"]) or {}
        img = aic_size(mu.get("url") or a["remote_image_url"], 843)
        thumb = aic_size(mu.get("thumb") or mu.get("url") or a.get("remote_thumb_url") or a["remote_image_url"], 400)
        if m and m.get("r2"):  # 노드가 R2 에 올린 RULE #74 WebP 가 있으면 그것을 쓴다 (더 크고 빠름)
            img = public_url(f"att/v1/blobs/{m['sha256']}.webp")
            thumb = public_url(f"att/v1/blobs/{m['thumb_sha256']}.webp")
        elif m and m.get("thumb_r2"):  # 미술관 CDN 기관: 원화는 미술관 주소, 목록 썸네일만 R2 (RULE #78-3)
            thumb = public_url(f"att/v1/blobs/{m['thumb_sha256']}.webp")
        elif prefix == "aic" and aic_commons.get(a["id"]):
            # AIC 이미지 서버는 브라우저에서 자주 막힌다(403) → 같은 작품의 위키미디어 공용 사본 (scripts/enrich/aic_commons.py)
            img, thumb = aic_commons[a["id"]]["im"], aic_commons[a["id"]]["th"]
        lic = (a.get("license") or "").lower()
        # cc0 · pd(퍼블릭 도메인) · open(원화는 퍼블릭 도메인, 사진 파일이 CC BY/BY-SA — 출처 표시)
        rights = ("cc0" if "cc0" in lic else "pd" if ("public domain" in lic or src == "aic") else "open" if lic.startswith("cc by")
                  else "kogl" if lic.startswith("kogl") else "cc0")  # kogl: 공공누리 (e뮤지엄) — 유형은 license
        if prefix == "emu" and re.search(r"교과용도서|학사자료|학습용교구|교수자료|교재|참고서|지도서", a.get("classification") or ""):
            continue  # 교과서·교구·학사자료는 미술 작품이 아니다 (scripts/collect/emuseum_collector.py 도 같은 기준으로 새로 받지 않는다)
        t_ko, t_en = clean(a.get("title") or a.get("title_en")), clean(a.get("title_en"))
        genre = a.get("genre") or ""
        if prefix == "si":
            # 스미소니언: 미술·사진·디자인 유닛만 미술관으로, 그 밖(식물표본·시설 등)은 '스미소니언'으로 묶는다
            src = {"si_nmaa": "si_asian", "si_fsg": "si_asian"}.get(src, src)
            if src not in EXTRA_MUSEUMS and src not in ("si_african", "si_nmaahc", "si_nmah"):
                src = "smithsonian"
        works[a["id"]] = {
            "id": a["id"], "title": t_ko, "title_en": t_en if t_en and t_en != t_ko else "",
            "artist": ko or ("작가 미상" if is_unknown(en) else en), "artist_en": "" if is_unknown(en) else en,
            "year": a.get("year"), "medium": clean(a.get("medium")), "dims": clean(a.get("dimensions")),
            "museum_id": MUSEUM_ALIAS.get(src, src), "source": prefix, "rights": rights,  # AIC·위키미디어 공용: 퍼블릭 도메인, Met·CMA·NGA: CC0
            "subj": list(dict.fromkeys((a.get("subjects") or []) + (a.get("subjects_ko") or []) + (a.get("genre_wd") or []))),
            "genre": genre, "object_name": a.get("object_name") or "",
            "origin": " ".join(filter(None, [a.get("culture"), a.get("style"), a.get("school"), a.get("origin")])),
            "fame": a.get("fame") or (30 if a.get("highlight") else 0), "image_page": a.get("image_page") or "",
            "license": a.get("license") if rights in ("open", "kogl") else "", "credit": a.get("credit") or "", "license_url": a.get("license_url") or "",
            "no_crop": bool(a.get("no_crop")), "museum_label": a.get("museum") or "", "topics_kw": a.get("topics_kw") or [],
            "title_hanja": a.get("title_cn") or "",
            "source_url": a.get("source_url") or "", "img": img, "thumb": thumb, "r2": bool(m and m.get("r2")),
            "w": (m or {}).get("w") or a.get("width"), "h": (m or {}).get("h") or a.get("height"),
            "desc": clean(a.get("desc")) if prefix == "emu" else "", "desc_en": clean(a.get("description_en") or a.get("alt_text")),
            "fun_en": clean(a.get("fun_fact_en")),
            "tags": " ".join(filter(None, [a.get("department"), a.get("classification"), a.get("style"), a.get("culture")])),
            "korean": bool(a.get("korean")) or "korea" in (a.get("culture") or "").lower(),
            "object": genre in ("object", "sculpture") or (genre not in ("painting", "photo_art", "print") and is_object(a.get("department"), a.get("classification"), a.get("medium"))),
        }
        if (m or {}).get("lowres"):
            # 유럽아나 기관 원본이 닫혀 유럽아나 보관 미리보기(400px)로 올린 작품 — 화면이 원화처럼 크게 쓰지 않게 알린다
            works[a["id"]]["lowres"] = True

    # ---------- 4) 작가 키, 연도, 주제, 스토리
    artist_dir = {strip_paren(x.get("name_en", "")).lower(): x for x in artists_dir}
    spec = stories.get("specific_works", {}) or {}
    spec_rx = []
    for key, v in spec.items():
        tm = [t.lower() for t in v.get("title_match", [])]
        am = [t.lower() for t in v.get("artist_match", [])]
        spec_rx.append((tm, am, clean(v.get("behind_story")), clean(v.get("source"))))

    story_uses: Counter = Counter()
    ko_dup = Counter()  # 우리 카탈로그에 같은 (작가, 영어 제목) 작품이 둘 이상이면 자동 매칭으로는 어느 것인지 알 수 없다
    for w_ in works.values():
        en_ = w_.get("title_en") if re.search(r"[가-힣]", w_.get("title") or "") else w_.get("title")
        if w_.get("artist_id") and en_:
            ko_dup[(w_["artist_id"], title_key(en_))] += 1
    for w in works.values():
        w["year_n"] = year_num(w.get("year"))
        w["artist"] = clean(w.get("artist")) or w.get("artist") or ""   # 원천 작가명의 &middot; 같은 엔티티
        w["artist_en"] = clean(w.get("artist_en")) or w.get("artist_en") or ""
        if ko_unknown_en(w["artist"]) is False and ko_unknown_en(w["artist_en"]) is False:  # 이름 뒤에 붙은 생몰·국적·출생지를 떼어 같은 사람을 한 작가로 모은다
            w["artist"], w["artist_en"] = ko_tidy(ko_strip_bio(w["artist"])), ko_tidy(ko_strip_bio(w["artist_en"]))
        _c = ko_artist_canon(w["artist"]) or ko_alias(w["artist"]) or ko_alias(w["artist_en"])
        if _c:  # 출처마다 다른 한국 화가 표기를 한 작가로 모은다
            w["artist"], w["artist_en"] = _c
        if ko_nonperson(w["artist"]) or ko_nonperson(w["artist_en"]) or ko_unknown_en(w["artist"]) or ko_unknown_en(w["artist_en"]):  # 기관·판본 종류는 작가가 아니다
            w["artist"], w["artist_en"] = "작가 미상", ""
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
                story_uses[story] += 1
                break
        reg = docent_reg.get(w["id"])
        if reg:
            w["video"] = {"title": reg.get("video_title"), "channel": reg.get("channel_name"), "url": reg.get("youtube_url")}
            w["review"] = clean(reg.get("review_summary"))
            w["takeaway"] = clean(reg.get("curator_takeaway"))
            official = reg.get("official_catalog") or {}
            official_url = urllib.parse.urlsplit(str(official.get("url") or ""))
            if (not w.get("source_url") and official_url.scheme == "https"
                    and official_url.hostname and not official_url.username and not official_url.password):
                w["source_url"] = official_url.geturl()
        if w["id"] in palettes:
            w["palette"] = palettes[w["id"]]
        ww = wiki_works.get(w["id"]) or {}
        if ww.get("ko"):
            w["wiki_ko"] = ww["ko"]
        if ww.get("en"):
            w["wiki_en"] = ww["en"]
        if ww.get("ko_label") and not re.search(r"[가-힣]", w["title"]):
            # 위키데이터 한국어 제목이 있으면 한국어 제목으로, 원제는 부제로
            w["title_en"], w["title"] = w["title"], ww["ko_label"]
        # 한국어 제목 사전 (위키데이터 작가별 작품 + 수동 사전): 영어 원제로 찾아 한국어 제목·별칭을 붙인다
        en_title = w.get("title_en") if re.search(r"[가-힣]", w["title"] or "") else w["title"]
        ko_k = (w.get("artist_id") or "", title_key(en_title))
        kos = None if (ko_dup.get(ko_k, 0) > 1 and ko_k not in ko_manual_keys) else ko_dict.get(ko_k)
        kos = kos or ko_dict.get(("*", title_key(en_title)))
        if kos:
            if not re.search(r"[가-힣]", w["title"] or ""):
                w["title_en"], w["title"] = w["title"], kos[0]
            # 별칭 중 '자화상' 같은 흔한 이름은 빼고 (다른 작품 영상까지 끌어온다)
            w["ko_aliases"] = [k for k in kos if k != w["title"] and k not in GENERIC_TITLES and len(k.replace(" ", "")) >= 3]
        # 한자 제목 → 한글 읽기를 제목으로, 한자 원제는 부제로 ('三仙圖' → '삼선도')
        kor = prof_lib.hanja_to_hangul(w["title"])
        if kor:
            w["title_hanja"] = w["title"]
            if not w.get("title_en"):
                w["title_en"] = w["title"]
            w["title"] = kor
        # 빈 한글 제목 채우기 (원제는 title_en 으로 항상 병기): ① 정형 제목·단순 구조 규칙 — 확실할 때만 (scripts/lib/ko_title_rules.py)
        # ② 번역 사전(data/enrich/ko_titles_mt.json — DeepL·Google 번역, title_ko_src='mt') — 둘 다 없으면 원제 그대로 (틀린 한국어보다 원제)
        if not re.search(r"[가-힣]", w.get("title") or ""):
            src_en = w.get("title_en") or w.get("title") or ""
            gen, how = ko_rules.ko_title(src_en), "rule"
            if not gen:
                gen, how = mt_titles.get(src_en.strip()), "mt"
            if gen and how == "rule":
                if not w.get("title_en"):
                    w["title_en"] = w["title"]
                w["title"] = gen
                w["title_ko_src"] = how
            elif gen:
                # 기계 번역은 제목 자리에 넣지 않는다 — 공식 한글명이 아니고 번역기마다 달라 혼란을 준다(2026-12-03 영우님).
                # 원제를 제목으로 두고, 작품 페이지에 '참고 번역(기계 번역)'으로만 따로 보여 준다.
                w["title_ko_ref"] = gen
        # 소장처 후보 (위키데이터 P195): 영어 원제 또는 한국어 제목으로
        w["_col"] = ko_cols.get((w.get("artist_id") or "", title_key(en_title))) or ko_cols.get((w.get("artist_id") or "", ko_key(w["title"])))
        wa = wiki_artists.get(w["artist_id"] or "") or {}
        if wa.get("ko") and w.get("artist") and not re.search(r"[가-힣]", w["artist"]):
            # 영어 이름만 있는 작가 → 한국어 위키백과 문서 제목을 한국어 이름으로 (예: Goya → 프란시스코 고야)
            ko_name = re.sub(r"\s*\(.*?\)\s*", "", wa["ko"].get("title") or "").strip()
            if re.search(r"[가-힣]", ko_name) and len(ko_name) <= 30:
                w["artist_en"] = w.get("artist_en") or w["artist"]
                w["artist"] = ko_name
        if wa.get("ko"):
            w["artist_wiki_ko"] = wa["ko"]
        if wa.get("en"):
            w["artist_wiki_en"] = wa["en"]

    # e뮤지엄이 사진 없는 소장품에 내려주는 기본 그림('이미지가 없습니다', 90×90 카메라)이 썸네일 칸에 저장된 작품을 바로잡는다:
    # 원본 이미지가 따로 있으면 그것을 썸네일로(임시 — 노드가 작은 썸네일을 만들면 교체), 원본도 기본 그림이면 사진 없는 작품으로 뺀다.
    for w in works.values():
        if w.get("id", "").startswith("emu_") and EMU_NOIMG in (w.get("thumb") or ""):
            if EMU_NOIMG in (w.get("img") or "") or not w.get("img"):
                w["img"] = w["thumb"] = None
            else:
                w["thumb"] = w["img"]
    merged = merge_same_works(works, media_map, focal)
    playable = [w for w in works.values() if w.get("img") and w["id"] not in merged]
    # 제목 키워드로 붙인 이야기가 여러 작품에 같이 붙으면 (예: 모네 '수련' 연작) '작품 이야기'가 아니라 '연작 이야기'로 표시
    for w in works.values():
        if w.get("story") and story_uses[w["story"]] > 1:
            w["story_shared"] = True
    # 빌드 메모리 회수: 합친 뒤로 다시 쓰지 않는 원천 사전(수만 건)은 놓아 준다 (4GB 러너에서도 빌드가 끝나게)
    import gc
    del dg, paint, expanded, contemporary, federated, wiki_works, ko_dict, ko_manual_keys, ko_cols, stories, docent_reg, artists_dir, spec, spec_rx, works
    gc.collect()

    # ---------- 5) 미술관 facet (실제 소장 기록만)
    mus_meta = {m["id"]: m for m in museums_cat}
    # 세계 미술관(config/open_museums.json): 이름·도시·소개·건물 사진
    open_mus = {m["id"]: m for m in (cat_lib.load_json(ROOT / "config/open_museums.json", {}) or {}).get("museums", [])}
    for mid, om in open_mus.items():
        base = {"name_kr": om["name"], "name_en": om.get("name_en") or "", "city": om.get("city") or "",
                "description": om.get("desc") or ""}
        mus_meta[mid] = {**base, **{k: v for k, v in mus_meta.get(mid, {}).items() if v}} if mid in mus_meta else base
    # e뮤지엄 소장처 이름이 세계 미술관 목록에 있으면(예: 국립중앙박물관 → nmk) 같은 미술관으로 합친다
    om_by_name = {strip_paren(om["name"]).split(" ", 1)[-1]: mid for mid, om in open_mus.items()}
    for w in playable:
        if w["id"].startswith("emu_") and om_by_name.get(w.get("museum_label")):
            w["museum_id"] = om_by_name[w["museum_label"]]
    # 같은 이름의 소장처가 여러 id 로 쪼개져 있으면(예: 대구교육박물관 emu_…002·003) 작품이 많은 id 로 합친다
    emu_ids: dict[str, dict[str, int]] = defaultdict(dict)
    for w in playable:
        mid = w.get("museum_id") or ""
        if mid.startswith("emu_") and w.get("museum_label"):
            emu_ids[w["museum_label"]][mid] = emu_ids[w["museum_label"]].get(mid, 0) + 1
    emu_canon = {mid: max(ids, key=ids.get) for ids in emu_ids.values() for mid in ids}
    for w in playable:
        mid = w.get("museum_id") or ""
        if mid in emu_canon:
            w["museum_id"] = emu_canon[mid]
    # 잘못 붙은 소장처 id 정정 (MUSEUM_ALIASES)
    for w in playable:
        if w.get("museum_id") in MUSEUM_ALIASES:
            w["museum_id"] = MUSEUM_ALIASES[w["museum_id"]]
    by_museum = defaultdict(list)
    for w in playable:
        if w.get("museum_id"):
            by_museum[w["museum_id"]].append(w)
    museums = []
    for mid, items in by_museum.items():
        meta = {**EXTRA_MUSEUMS.get(mid, {}), **mus_meta.get(mid, {})}
        label = meta.get("name_kr") or strip_paren(items[0].get("museum_label") or mid)
        # 대표 이미지: 미술관 사진 → 없으면 해설 있는 회화 → 회화
        def _ratio_bad(x):  # 두루마리처럼 아주 길쭉한 그림은 카드에서 띠처럼 흐려진다
            return bool(x.get("w") and x.get("h")) and not (0.6 <= x["w"] / x["h"] <= 2.2)
        rep = sorted(items, key=lambda x: (_ratio_bad(x), x.get("story") is None and x.get("review") is None, "painting" not in (x.get("tags") or "").lower() and x["source"] != "curated"))[0]
        cover = meta.get("image") or rep["img"]
        museums.append({
            "id": mid, "name": label, "name_en": meta.get("name_en") or "", "city": meta.get("city") or "",
            "desc": meta.get("description") or "", "count": len(items), "cover": cover,
            "thumb": rep["thumb"], "short": short_blurb(meta.get("description") or "", mid),
        })
        for w in items:
            w["museum_name"] = label
    museums.sort(key=lambda m: -m["count"])
    for m in museums:
        if m["count"] <= MINOR_MUSEUM_MAX:
            m["minor"] = 1  # 작품이 적은 소장처: 화면에서는 '큐레이션 명작' 묶음 안에서 보여준다
    # 미술관 카드·히어로는 '건물 사진'으로 (작품 사진이면 미술관 페이지인지 알기 어렵다)
    # 1순위 우리 서버(R2)에 만든 WebP, 2순위 위키미디어 표준 썸네일 (config/museums_visit.json 의 photo)
    visit_cfg = cat_lib.load_json(ROOT / "config/museums_visit.json", {}) or {}
    for mid, om in open_mus.items():  # 방문 정보가 없는 새 미술관은 위키데이터 값(공식 사이트·건물 사진)으로
        if mid not in visit_cfg:
            visit_cfg[mid] = {k: v for k, v in {"name": om["name"], "name_en": om.get("name_en"), "city": om.get("city"),
                                                 "url": om.get("url"), "qid": (om.get("qids") or [None])[-1] if mid == "louvre" else (om.get("qids") or [None])[0],
                                                 "photo": om.get("photo")}.items() if v}
    mus_cache = cat_lib.load_json(ROOT / "data/enrich/avatar_cache.json", {}) or {}
    museum_photo_src = {}
    auto_photo = cat_lib.load_json(ROOT / "data/enrich/museum_photos_auto.json", {}) or {}  # scripts/enrich/museum_photos_wiki.py (위키데이터·위키백과 대표 이미지)
    tour_photo = cat_lib.load_json(ROOT / "data/enrich/museum_photos_tour.json", {}) or {}  # scripts/enrich/museum_photos_tourapi.py (한국관광공사 · 공공누리 제1유형)
    commons_photo = cat_lib.load_json(ROOT / "data/enrich/museum_photos_commons.json", {}) or {}
    user_photo = (cat_lib.load_json(ROOT / "data/enrich/museum_photos_user.json", {}) or {}).get("photos", {})  # 사용자가 직접 준 건물 사진(공공기관·관광공사 출처)
    for m in museums:
        mname_ = re.sub(r"\s*\(.*?\)", "", m["name"]).strip()
        photo = (visit_cfg.get(m["id"]) or {}).get("photo") or (auto_photo.get(mname_) or {}).get("photo")
        if not photo and not (user_photo.get(m["id"]) or {}).get("url") and (commons_photo.get(m["id"]) or {}).get("photo"):
            photo = commons_photo[m["id"]]["photo"]  # 위키미디어 공용 검색(museum_photos_commons.py)
        if not photo and (user_photo.get(m["id"]) or {}).get("url"):
            url_ = user_photo[m["id"]]["url"]
            museum_photo_src[m["id"]] = url_
            hit_ = mus_cache.get("museum:" + m["id"]) or {}
            m["cover"], m["thumb"] = (hit_["url"], hit_.get("thumb") or hit_["url"]) if hit_.get("url") and hit_.get("src") == url_ else (url_, url_)  # 우리 서버(R2) 보관본이 있으면 그것을
            m["building_photo"] = 1
            m["photo_credit"] = user_photo[m["id"]].get("credit")
            continue
        if not photo and (tour_photo.get(mname_) or {}).get("url"):  # 위키미디어 사진이 없는 곳 — 관광공사 사진(전체 주소)
            url_ = tour_photo[mname_]["url"]
            museum_photo_src[m["id"]] = url_
            hit_ = mus_cache.get("museum:" + m["id"]) or {}
            m["cover"], m["thumb"] = (hit_["url"], hit_.get("thumb") or hit_["url"]) if hit_.get("url") and hit_.get("src") == url_ else (url_, url_)
            m["building_photo"] = 1
            m["photo_credit"] = tour_photo[mname_].get("credit")
            continue
        if not photo:
            continue
        src = prof_lib.commons_file_thumb(photo, 1920)
        museum_photo_src[m["id"]] = src
        hit = mus_cache.get("museum:" + m["id"]) or {}
        if hit.get("url") and hit.get("src") == src:
            m["cover"], m["thumb"] = hit["url"], hit.get("thumb") or hit["url"]
        else:
            m["cover"], m["thumb"] = prof_lib.commons_file_thumb(photo, 1280), prof_lib.commons_file_thumb(photo, 500)
        m["building_photo"] = 1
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
        wa = wiki_artists.get(aid) or {}
        bio = clean(d.get("description")) or " ".join(sentences((wa.get("ko") or {}).get("extract", ""), 320))
        artists.append({
            "id": aid, "name": ko, "name_en": en if en != ko else "", "count": len(items),
            "life": d.get("lifespan", ""), "nation": d.get("nationality", ""), "movement": d.get("movement", ""),
            "bio": bio, "avatar": d.get("avatar") or "", "thumb": items[0]["thumb"],
            # 컬렉션 히어로 배경: 1순위 초상화(위키백과 대표 이미지, 없으면 작가 사전 아바타), 2순위 대표작
            "portrait": wm_size((wa.get("portrait") or {}).get("img") or "", 1280), "portrait_r": portrait_ratio(wa.get("portrait")),
            "cover": items[0]["img"],
            "wiki": (wa.get("ko") or wa.get("en") or {}).get("url", ""),
        })
    artists.sort(key=lambda a: -a["count"])
    # 작가 프로필(위키데이터·위키백과) → 초상 우선 썸네일, 생몰 보정, 작가별 '삶과 예술' 페이지
    profiles = cat_lib.load_json(ROOT / "data/enrich/artist_profiles.json", {}) or {}
    # 작가 장소 좌표 (scripts/enrich/artist_places.py) → 작가 페이지 지도·거리뷰
    for aid_, pl_ in (cat_lib.load_json(ROOT / "data/enrich/artist_places.json", {}) or {}).items():
        if aid_ in profiles:
            profiles[aid_]["_places"] = pl_
    avatar_cache = cat_lib.load_json(ROOT / "data/enrich/avatar_cache.json", {}) or {}
    avatar_src = {}
    for a in artists:
        pr = profiles.get(a["id"]) or {}
        wa = wiki_artists.get(a["id"]) or {}
        if wa.get("portrait"):
            wa = {**wa, "portrait": {**wa["portrait"], "img": wm_size(wa["portrait"].get("img", ""), 1280)}}
        big, small, how = prof_lib.pick_portrait(pr, wa, a.get("avatar", ""), by_artist[a["id"]])
        a["portrait"], a["avatar"], a["portrait_src"] = big, small or a.get("avatar", ""), how
        # 작가 썸네일: 우리 서버(R2)에 만들어 둔 240px WebP 가 있으면 그것 (원본 주소가 같을 때만)
        avatar_src[a["id"]] = a["avatar"]
        cached = avatar_cache.get(a["id"]) or {}
        if cached.get("url") and cached.get("src") == a["avatar"]:
            a["avatar"] = cached["url"]
        if pr.get("p18_orig") and how == "p18":
            a["portrait_orig"] = pr["p18_orig"]
        lt = prof_lib.life_text((pr.get("facts") or {}))
        if lt and (not a.get("life") or "미상" in a["life"]):
            a["life"] = lt
        if not a.get("nation") and (pr.get("facts") or {}).get("nationality"):
            a["nation"] = pr["facts"]["nationality"][0]
    link_videos(playable, artists, videos, manual_links)

    # ---------- 7) 주제 facet
    by_theme = defaultdict(list)
    for w in playable:
        if w.get("object"):
            continue  # 공예·유물은 주제 액자에서 빼고 '공예·유물' 컬렉션으로 (액자 적합도)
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

    # ---------- 7-1) 풍경 사진 갤러리 (명화와 별도, '사진 갤러리' 주제 묶음)
    photos = load_photos()
    photo_themes = []
    for tid, (name, desc) in PHOTO_THEME_NAMES.items():
        items = [p for p in photos if tid in p["themes"]]
        if not items:
            continue
        by_theme[tid] = items
        best = min(items, key=lambda x: (x["q"], x["photo_source"] != "commons", -(x.get("orig_w") or x.get("w") or 0)))
        photo_themes.append({"id": tid, "name": name, "group": "photo", "desc": desc, "count": len(items), "cover": best["img"], "thumb": best["thumb"]})
    themes = photo_themes + themes
    everything = playable + photos

    # ---------- 7-1b) 통합 갤러리: 장르 · 주제어(개념) · 새 테마 (명화·근현대·조각·작가 사진·공예·풍경/주제 사진을 함께)
    vocab = unified.load_vocab()
    matcher = unified.Matcher(vocab)
    tcfg = unified.load_themes_cfg()
    wd_origin = load("enrich/wd_origin.json", {}) or {}
    for w in everything:
        if w.get("kind") == "photo":
            # 검색어(topic_q)를 태그로 쓰면 느슨한 검색 결과가 모두 그 주제로 잡힌다 → 제목·설명으로만.
            # Pexels 배경화면은 수집기가 붙인 실제 태그가 있어 주제어·검색에 쓴다.
            w["subj"] = (w.get("wp_tags") or [])[:24] if w.get("wallpaper") else []
        else:
            nat = " ".join(((profiles.get(w.get("artist_id") or "") or {}).get("facts") or {}).get("nationality") or [])
            w["origin"] = " ".join(filter(None, [w.get("origin"), wd_origin.get(w["id"]), nat, "korean 한국" if w.get("korean") else "",
                                                 "japanese" if "asian" in (w.get("themes") or []) and re.search(r"ukiyo|hokusai|hiroshige|japan", (w.get("tags") or "") + w.get("title_en", ""), re.I) else ""]))
        w["genre_code"] = unified.genre_of(w)
        w["kw"] = unified.tag_item(w, matcher)
        w["nsfw"] = unified.is_sensitive(w)
    # 표시 직전 문자열 정제 (원본 raw 파일은 건드리지 않는다) — 표시 정제 조사(2026-12-30) art 항목
    # 장르·주제어 분류(unified.genre_of·tag_item)는 원문 재료로 끝낸 뒤에 정제한다 — 재료 'Lithograph' 같은 분류 단서를 유지한다
    normalize_display_fields(everything)
    theme_ids = {t["id"]: t for t in themes}
    new_theme_counts = {}
    ev_by_id = {w["id"]: w for w in everything}
    ev_by_id.update({old: ev_by_id[keep] for old, keep in merged.items() if keep in ev_by_id})  # 설정에 적힌 옛 ID 도 통하게
    tcfg_by_id = {t["id"]: t for t in tcfg.get("themes", [])}
    def wallpaper_order(items):
        """배경화면 목록 순서: 해상도 좋은 것 우선 단계 안에서 가로·세로를 번갈아 — 액자와 탐색이 비율을 골고루 보여 준다."""
        by_o = {"l": [], "p": [], "s": []}
        for p_ in sorted(items, key=lambda x: (-min(int(x.get("orig_w") or 0), int(x.get("orig_h") or 0)), zlib.crc32(x["id"].encode()))):
            o_ = p_.get("orient") or "l"
            by_o["p" if o_ == "portrait" else "s" if o_ == "square" else "l"].append(p_)
        # pop(0) 은 O(n) — 수만 장이면 O(n²) 로 빌드가 멈춘다 → deque.popleft() 로 O(n) 교대
        ql, qp, qs = deque(by_o["l"]), deque(by_o["p"]), deque(by_o["s"])
        out_ = []
        while ql or qp:
            if ql:
                out_.append(ql.popleft())
            if qp:
                out_.append(qp.popleft())
        return out_ + list(qs)

    for t in tcfg.get("themes", []):
        is_wp = bool(t.get("wallpaper")) or t.get("group") == "wallpaper"
        if is_wp:
            # 배경화면 테마: Pexels 배경화면만 (수집기 분류 결과 그대로) — 명화·다른 사진은 섞지 않는다
            members = [w for w in photos if w.get("wallpaper") and (t.get("wallpaper_all") or t["id"] in (w.get("themes") or []))]
        else:
            members = unified.theme_members(t, everything)
            members = [w for w in members if not w.get("wallpaper")]  # 배경화면은 '배경화면' 그룹에만
        # 큐레이션: pin_ids(맨 앞에 둘 작품) · cover_ids(대표 이미지 후보, 앞에서부터) — config/themes.json
        # 목록 맨 앞 순서는 pin_ids, 대표 이미지만 cover_ids — 둘을 따로 둔 테마도 있다 (예: 조각)
        pins = [ev_by_id[i] for i in (list(t.get("pin_ids") or []) + list(t.get("cover_ids") or [])) if i in ev_by_id]
        if pins:
            pin_set = {w["id"] for w in pins}
            members = list({w["id"]: w for w in pins}.values()) + [w for w in members if w["id"] not in pin_set]
        if t["id"] in theme_ids:  # 예전 주제(예: 성탄)는 그룹·이름을 새 정의로 바꾸고 작품을 합친다
            old_ids = {w["id"] for w in by_theme[t["id"]]}
            members = by_theme[t["id"]] + [w for w in members if w["id"] not in old_ids]
        if len(members) < 12:
            new_theme_counts[t["id"]] = len(members)
            continue
        full_n = len(members)  # 상한으로 잘라 넣기 전 실제 매칭 수 (테마 count 는 전체 수를 센다)
        npin = len(pins)
        if is_wp:
            members = members[:npin] + wallpaper_order(members[npin:])[:WALLPAPER_THEME_MAX - npin]
        else:
            members = members[:npin] + unified.interleave(sorted(members[npin:], key=unified.quality), key=lambda w: w.get("genre_code"))[:THEME_MAX - npin]
        by_theme[t["id"]] = members
        meta = {"id": t["id"], "name": t["name"], "group": t["group"], "desc": t.get("desc", ""), "count": full_n if is_wp else len(members), "mixed": 1}
        if is_wp:
            meta["wallpaper"] = 1
            if t.get("wallpaper_all"):
                meta["wallpaper_all"] = 1
            oc = {"l": 0, "p": 0, "s": 0}
            for w_ in members:
                o_ = w_.get("orient") or "l"
                oc["p" if o_ == "portrait" else "s" if o_ == "square" else "l"] += 1
            meta["sharded"] = 1
            meta["page_size"] = WALLPAPER_PAGE_SIZE
            meta["pages"] = max(1, (len(members) + WALLPAPER_PAGE_SIZE - 1) // WALLPAPER_PAGE_SIZE)
            meta["orient_counts"] = oc
        if t["id"] in theme_ids:
            theme_ids[t["id"]].update(meta)
        else:
            themes.append(meta)
            theme_ids[t["id"]] = meta
        new_theme_counts[t["id"]] = full_n if is_wp else len(members)
    # 테마 대표 이미지: 또렷한 큰 썸네일 + 주인공(얼굴) 초점 — '초상' 썸네일이 몸통만 보이던 문제
    for t in themes:
        items = by_theme.get(t["id"]) or []
        pool = [w for w in items[:400] if not w.get("object") or t["group"] in ("genre", "daily")]
        best = unified.pick_cover(pool or items[:400], focal, prefer_face=t["id"] in ("portrait",))
        fixed = [ev_by_id[i] for i in ((tcfg_by_id.get(t["id"]) or {}).get("cover_ids") or []) if i in ev_by_id]
        if fixed:
            best = fixed[0]
            t["cover_fixed"] = 1  # 사람이 고른 대표 이미지 — 화면 후처리(scripts/ui/postbuild.py)도 바꾸지 않는다
        if best:
            t["cover"], t["thumb"] = best["img"], unified.sharp_thumb(best)
            t["cover_id"] = best["id"]
            hero = hero_wide(pool, best, everything, media_map, focal) if t["group"] != "photo" else None
            if hero:
                t["hero"] = hero
            fp = focal.get(best["id"])
            if fp and fp[6] != 0:
                t["f"] = [round(x, 2) for x in fp[:6]] + [fp[6]]
    print("통합 테마:", {k: v for k, v in new_theme_counts.items()})

    # ---------- 7-2) 미술관 방문 정보 · 작품 소장처 · 작가 페이지
    visit = {k: v for k, v in visit_cfg.items() if not k.startswith("_")}
    dossiers = prof_lib.museum_dossiers(visit, museums)
    n_hold = Counter()
    emu = (cat_lib.load_json(ROOT / "data/enrich/emuseum.json", {}) or {}).get("matches") or {}
    for w in playable:
        col = w.pop("_col", None)
        hold = prof_lib.holding_for(w, dossiers, col, (w.get("wiki_ko") or {}).get("extract", ""), emu.get(w["id"]))
        if hold:
            w["holding"] = hold
            n_hold[hold["src"]] += 1
        else:
            w["find_links"] = prof_lib.search_links(w["title"], w.get("artist") or "")
    (OUT / "artists").mkdir(parents=True, exist_ok=True)
    # 작가 페이지용 연결 사전: 미술관 건물 사진·이름, 작가 이름 → 작가 ID (스승·제자 연결)
    prof_lib.MUSEUM_THUMBS = {m["id"]: m["thumb"] for m in museums if m.get("building_photo") and m.get("thumb")}
    prof_lib.MUSEUM_NAMES = {m["id"]: m["name"] for m in museums}
    prof_lib.ARTIST_NAMES = {}
    for a_ in sorted(artists, key=lambda x: x.get("count", 0)):  # 작품 많은 작가가 같은 이름을 차지
        for nm_ in (a_.get("name"), a_.get("name_en")):
            if nm_:
                prof_lib.ARTIST_NAMES[prof_lib._nk(nm_)] = a_["id"]
    ai_sum = prof_lib.load_ai_summaries(ROOT)  # 집 아이맥·회사 맥미니의 로컬 AI 가 다듬은 요약 (scripts/enrich/summarize_profiles.py)
    keep_pages = set()
    for a in artists:
        page = prof_lib.artist_page(a, profiles.get(a["id"]) or {}, wiki_artists.get(a["id"]) or {}, by_artist[a["id"]], dossiers, ai_sum)
        if a.get("portrait"):
            page["portrait"] = a["portrait"]
            if a.get("portrait_orig"):
                page["portrait_orig"] = a["portrait_orig"]
        fn = slug_file(a["id"])
        keep_pages.add(fn)
        dump(OUT / "artists" / fn, page)
    for old in (OUT / "artists").glob("*.json"):
        if old.name not in keep_pages:
            old.unlink()
    dump(OUT / "artist_avatars.json", {a["id"]: a["avatar"] for a in artists if a.get("avatar")})
    # 작가 국적 → 국가 묶음 (둘러보기 '작가' 탭의 국적 필터). 국적이 비면 이름으로 판단한다 (scripts/lib/nation.py)
    from lib.nation import nation_group
    artist_nations = {a["id"]: nation_group(a.get("nation", ""), a.get("name", ""), a.get("name_en", "")) for a in artists}
    dump(OUT / "artist_nations.json", artist_nations)
    # 작가 사조·시대 분류 (둘러보기 '작가' 탭·홈 작가 탭). 전체 작가를 정확히 한 카테고리에
    # 넣으므로 카테고리 합계 = 전체 작가 수다 (scripts/lib/movement.py).
    from lib.movement import CATEGORIES as MOVEMENT_CATEGORIES, classify_artist
    artist_movements = {}
    for a in artists:
        facts = (profiles.get(a["id"]) or {}).get("facts") or {}
        artist_movements[a["id"]] = classify_artist(
            artist_id=a["id"], name=a.get("name", ""), name_en=a.get("name_en", ""),
            nation_group=artist_nations.get(a["id"], ""), nation=a.get("nation", ""),
            movements=[a.get("movement") or ""] + list(facts.get("movements") or []),
            life=a.get("life", ""), birth=facts.get("birth"), death=facts.get("death"),
            work_years=[w.get("year_n") for w in by_artist.get(a["id"], [])])
    dump(OUT / "artist_movements.json", artist_movements)
    _mv_counts = Counter(artist_movements.values())
    print(f"작가 사조·시대 분류 {len(artist_movements):,}명 = "
          + " · ".join(f"{name} {_mv_counts.get(cid, 0):,}" for cid, name in MOVEMENT_CATEGORIES))
    dump(OUT / "artist_avatar_sources.json", avatar_src)  # scripts/media/cache_avatars.py 가 R2 WebP 로 만든다
    dump(OUT / "museum_photo_sources.json", museum_photo_src)  # 같은 스크립트가 건물 사진도 R2 WebP 로
    dump(OUT / "museum_dossiers.json", dossiers)
    print(f"소장처 {sum(n_hold.values()):,}점 {dict(n_hold)} · 작가 페이지 {len(keep_pages)} · 초상 {sum(1 for a in artists if a.get('portrait_src') in ('p18', 'wikipedia', 'avatar'))}명")

    # ---------- 8) 출력
    (OUT / "works").mkdir(parents=True, exist_ok=True)

    def entry(w):
        e = {"i": w["id"], "t": w["title"], "a": w["artist"], "y": w.get("year") or "", "th": w["thumb"], "im": w["img"],
             "m": w.get("museum_name") or ""}
        if w.get("w") and w.get("h"):
            e["r"] = round(w["w"] / w["h"], 3)
        if has_ko_docent(w):
            e["s"] = 1  # 한국어 해설 보유
        if w.get("title_hanja"):
            e["h"] = w["title_hanja"]  # 한자 원제 (e뮤지엄 소장처 매칭·검색용)
        if w.get("kind") == "photo":
            e["q"] = w["q"]  # 재생 순서 단계 (액자 셔플도 단계 안에서만 섞는다)
        elif rights_tier(w) == 2:
            e["u"] = 1  # 이용조건 확인 중 (화면에서 표시·기본 노출 순서 뒤로)
        if w.get("object"):
            e["o"] = 1  # 공예·유물 (액자 기본 재생에서 뒤로)
        if w.get("no_crop"):
            e["nc"] = 1  # 자르기·확대·시네마틱 금지 — 전체 맞춤으로만 (공공누리 제3·4유형 변경금지)
        if w.get("genre_code") and w["genre_code"] != "painting":
            e["g"] = w["genre_code"]  # 장르 (modern·print·sculpture·photo_art·object·photo·contemporary — 없으면 명화)
        if w.get("wallpaper"):
            # 배경화면 메타: 분위기 테마 목록(wp-*) · 방향(종횡비 r로도 알 수 있지만 명시) · Pexels 출처 표시
            e["wp"] = 1
            e["wt"] = [x for x in (w.get("themes") or []) if str(x).startswith("wp-")]
            e["wo"] = {"portrait": "p", "landscape": "l"}.get(w.get("orient") or "", "s")
            e["m"] = "Pexels"
            if w.get("colors"):
                e["cs"] = w["colors"][:3]
        fp = focal.get(w["id"])
        if fp and fp[6] != 0:
            e["f"] = [round(x, 2) for x in fp[:6]] + [fp[6]]  # 초점 [cx,cy,x0,y0,x1,y1,k] — 액자·썸네일이 주인공 중심으로 자른다
        return e

    def write_list(kind, lid, items, title, extra=None):
        p = OUT / "lists" / kind
        p.mkdir(parents=True, exist_ok=True)
        data = {"type": kind, "id": lid, "title": title, "count": len(items), "items": [entry(w) for w in items]}
        if extra:
            data.update(extra)
        dump(p / f"{lid}.json", data)

    def wp_entry(w):
        """배경화면 목록 전용 경량 항목 — 목록이 수만 장이 되므로 반복 필드를 덜어 낸다.
        i·t·a·th·r·wp·wt·wo 만 저장하고, im(2400px Pexels CDN 주소)·m("Pexels") 등은
        화면(core.js)이 th 에서 파생한다(wt: 분위기 테마, wo: 방향)."""
        e = {"i": w["id"], "t": w["title"], "a": w["artist"], "th": w["thumb"]}
        if w.get("w") and w.get("h"):
            e["r"] = round(w["w"] / w["h"], 3)
        e["wp"] = 1
        e["wt"] = [x for x in (w.get("themes") or []) if str(x).startswith("wp-")]
        e["wo"] = {"portrait": "p", "landscape": "l"}.get(w.get("orient") or "", "s")
        return e

    def write_wallpaper_list(t, items):
        """배경화면 테마를 페이지 샤드로 나눠 쓴다. lists/theme/<id>.json 은 0쪽 + 메타(인덱스),
        1쪽부터는 lists/wp/<id>/<n>.json — wallpapers.html 은 받은 쪽만 메모리에 둔다."""
        ents = [wp_entry(w) for w in items]
        ps = WALLPAPER_PAGE_SIZE
        pages = max(1, (len(ents) + ps - 1) // ps)
        base = f"wp/{t['id']}"
        dump(OUT / "lists" / "theme" / f"{t['id']}.json", {
            "type": "theme", "id": t["id"], "title": t["name"], "count": len(ents),
            "sharded": 1, "page_size": ps, "pages": pages, "shard_base": base, "meta": t,
            "items": ents[:ps]})
        for n in range(1, pages):
            dump(OUT / "lists" / base / f"{n}.json", {
                "type": "theme", "id": t["id"], "title": t["name"], "page": n, "pages": pages,
                "page_size": ps, "count": len(ents), "items": ents[n * ps:(n + 1) * ps]})

    def sort_key(w):
        # 추천순: 회화 먼저(공예·유물은 뒤) > 이용조건 확인된 작품 > 작품 해설 > 한국어 제목 > 작가 이야기 > 연도
        return (bool(w.get("object")), rights_tier(w) == 2,
                w.get("story") is None and w.get("review") is None, not w.get("desc"),
                not re.search(r"[가-힣]", w.get("title") or ""), not w.get("artist_story"), w.get("year_n") or 9999)

    for m in museums:
        write_list("museum", m["id"], sorted(by_museum[m["id"]], key=sort_key), m["name"], {"meta": m})
    for t in themes:
        items = by_theme[t["id"]]
        if t.get("wallpaper"):
            write_wallpaper_list(t, items)
            continue
        if not t.get("mixed"):
            items = sorted(items, key=sort_key) if t["group"] != "photo" else photo_order(items)
        write_list("theme", t["id"], items, t["name"], {"meta": t})
    for a in artists:
        write_list("artist", a["id"], sorted(by_artist[a["id"]], key=lambda w: w.get("year_n") or 9999), a["name"], {"meta": a})

    # 주제 목록 (검색어 → 개념 → 명화·사진·오브제 전부): lists/topic/<개념>.json — 화면 검색이 이 목록을 그대로 보여주고 액자로 재생한다
    by_kw = defaultdict(list)
    for w in everything:
        if w.get("nsfw"):
            continue  # 주제 목록은 액자로 바로 재생되므로 노출이 큰 작품은 뺀다 (검색 결과에는 남음)
        for c in w.get("kw") or []:
            by_kw[c].append(w)
    topic_index = []
    for c in vocab:
        items = by_kw.get(c["id"]) or []
        if not items:
            continue
        items = unified.interleave(sorted(items, key=unified.quality), key=lambda w: w.get("genre_code"))[:TOPIC_MAX]
        best = unified.pick_cover(items[:200], focal)
        gcount = Counter(w.get("genre_code") for w in by_kw[c["id"]])
        meta = {"id": c["id"], "name": c["ko"][0], "ko": c["ko"], "en": c["en"], "count": len(by_kw[c["id"]]),
                "genres": dict(gcount), "cover": best["img"], "thumb": unified.sharp_thumb(best)}
        fp = focal.get(best["id"])
        if fp and fp[6] != 0:
            meta["f"] = [round(x, 2) for x in fp[:6]] + [fp[6]]
        write_list("topic", c["id"], items, c["ko"][0], {"meta": meta})
        topic_index.append({k: meta[k] for k in ("id", "name", "count", "genres", "thumb")})

    # 하이라이트: 한국어 해설/스토리가 있는 작품 위주 (홈 히어로 & 기본 액자 재생목록)
    # 순서: ① 이용조건이 확인된 작품(CC0·퍼블릭 도메인·큐레이션) 중 해설 있는 작품 → ② 확인된 회화 중 미술관 영문 해설·위키백과가
    #       있는 작품으로 300점까지 채움 → ③ 이용조건 확인 중(ECO) 작품은 맨 뒤 (지우지 않고 순서만 뒤로, 목록에 u=1 표시)
    paintings = [w for w in playable if not w.get("object")]
    rich = [w for w in paintings if w.get("story") or w.get("review") or (w["source"] == "curated" and w.get("desc")) or w.get("wiki_ko")]
    rich_ok = sorted([w for w in rich if rights_tier(w) < 2], key=lambda w: (rights_tier(w), w.get("story") is None and w.get("review") is None))
    rich_ids = {w["id"] for w in rich}
    fill = [w for w in paintings if rights_tier(w) == 0 and w["id"] not in rich_ids
            and (w.get("wiki_en") or w.get("desc_en")) and re.search(r"[가-힣]", w.get("title") or "")]
    seen_fill = {w["id"] for w in fill}
    fill += [w for w in paintings if rights_tier(w) == 0 and w["id"] not in rich_ids and w["id"] not in seen_fill and (w.get("wiki_en") or w.get("desc_en"))]
    fill = fill[: max(0, 300 - len(rich_ok))]
    rnd.shuffle(fill)
    rich_unv = [w for w in rich if rights_tier(w) == 2]
    rest = [w for w in paintings if w["id"] not in rich_ids and rights_tier(w) == 2 and (w.get("desc") or w.get("artist_story"))]
    rnd.shuffle(rest)
    highlights = rich_ok + fill + rich_unv + rest[: max(0, 120 - len(rich_ok) - len(fill) - len(rich_unv))]
    write_list("special", "highlights", highlights, "오늘의 명작")
    # 조각 명작 — 손으로 고른 대표 조각만 모은 목록 (홈 '조각 액자'·액자 재생목록이 그대로 쓴다)
    if sculpt_works:
        write_list("special", "sculpture", sculpt_works, "조각 명작",
                   {"meta": {"desc": "베일을 쓴 그리스도부터 로댕까지, 세계의 대표 조각",
                             "cover_id": sculpt_works[0]["id"], "thumb_id": sculpt_works[0]["id"]}})
    # 전체 셔플도 이용조건이 확인된 회화로 (모자라면 나머지로 채움)
    mix_ok = [w for w in paintings if rights_tier(w) < 2]
    rnd.shuffle(mix_ok)
    mix_rest = [w for w in paintings if rights_tier(w) == 2]
    rnd.shuffle(mix_rest)
    write_list("special", "mix", (mix_ok + mix_rest)[:800], "전체 셔플")
    # 큐레이션 명작: 작품이 적은 소장처(루브르·프라도·MoMA 등)와 렛츠아트 큐레이션을 한 묶음으로
    minor_ids = {m["id"] for m in museums if m.get("minor")}
    masterpieces = sorted([w for w in playable if w.get("museum_id") in minor_ids or w["source"] == "curated"], key=sort_key)
    write_list("special", "masterpieces", masterpieces, "큐레이션 명작",
               {"meta": {"desc": "루브르·프라도·MoMA 등 여러 미술관의 대표작을 한곳에 모았습니다.", "museums": sorted(minor_ids)}})
    # 공예·유물: 액자 기본 재생에서 뺀 입체·유물·필사본 (미술관 컬렉션에서는 그대로 볼 수 있음)
    objects = sorted([w for w in playable if w.get("object")], key=sort_key)
    # 대표 이미지: 고해상도·이용조건 확인·미술관 대표 소장품 (예전 AIC IIIF 썸네일은 화면에서 안 뜨던 경우가 있었다)
    obj_cover = unified.pick_cover([w for w in objects if w.get("source") in ("met", "nga", "cma")][:300] or objects[:300], focal)
    write_list("special", "objects", objects, "공예·유물", {"meta": {"desc": "칼·유리·도자기·필사본 낱장처럼 액자보다 전시실이 어울리는 소장품"}})

    # 시대 묶음: 홈 '시대로 걷기' · 탐색 '시대' 탭 · 연대순 액자 (config/eras.json 기반, 연도순)
    era_cfg_raw = cat_lib.load_json(ROOT / "config/eras.json", {}) or {}
    era_defs = era_cfg_raw.get("eras") or [
        {"id": eid, "name": name, "from": y0, "to": y1, "scope": scope, "desc": desc}
        for eid, name, y0, y1, scope, desc in ERAS
    ]
    era_index = []
    for ed in era_defs:
        eid = ed["id"]
        name = ed["name"]
        y0, y1 = ed["from"], ed["to"]
        scope = ed.get("scope") or "western"
        desc = ed.get("desc") or ""
        pool = playable if ed.get("include_objects") else paintings
        def in_scope(w, scope=scope):
            th = set(w.get("themes") or [])
            if scope == "all":
                return True
            if scope == "korean":
                return "korean" in th
            if scope == "asian":
                return "asian" in th and "korean" not in th
            return not th & {"korean", "asian"}
        items = [w for w in pool if in_scope(w) and ((w.get("year_n") is not None and y0 <= w["year_n"] <= y1)
                 or (scope == "korean" and w.get("year_n") is None and any(n in (w.get("artist") or "") for n in JOSEON_PAINTERS)))]
        if len(items) < 12:
            continue
        items.sort(key=lambda w: (w.get("year_n") if w.get("year_n") is not None else 9999, sort_key(w)))
        top = [n for n, _ in Counter(w["artist"] for w in items if not is_unknown(w["artist"])).most_common(4)]
        pinned = next((w for w in items if w["id"] == ed.get("cover_id")), None) if ed.get("cover_id") else None
        best = pinned or sorted(items, key=lambda w: (
            "artic.edu/iiif" in (w.get("thumb") or ""),
            rights_tier(w) == 2,
            bool(w.get("object")),
            w["source"] != "curated",
            w.get("story") is None,
            not w.get("wiki_ko"),
            not w.get("desc"),
        ))[0]
        meta = {
            "id": eid,
            "name": name,
            "name_en": ed.get("name_en") or "",
            "from": y0,
            "to": y1,
            "period": ed.get("period") or f"{y0}–{y1}",
            "scope": scope,
            "desc": desc,
            "summary": ed.get("summary") or desc,
            "overview": ed.get("overview") or None,
            "count": len(items),
            "artists": top,
            "cover": best["img"],
            "thumb": best["thumb"],
        }
        if pinned:
            meta["cover_fixed"] = True
        if focal.get(best["id"]) and focal[best["id"]][6] != 0:
            meta["f"] = [round(x, 2) for x in focal[best["id"]][:6]] + [focal[best["id"]][6]]
        hero = hero_wide(items, best, everything, media_map, focal)
        if hero:
            meta["hero"] = hero
        write_list("era", eid, items, name, {"meta": meta})
        era_index.append(meta)
    dump(OUT / "eras.json", {"eras": era_index})

    # 작품 상세 샤드 + 도슨트 스크립트
    shards = defaultdict(dict)
    details = {}
    for w in everything:
        dd = detail(w, audio_map)
        details[w["id"]] = dd
        shards[zlib.crc32(w["id"].encode()) % SHARDS][w["id"]] = dd
    for old, keep in merged.items():  # 즐겨찾기·공유 주소에 남은 옛 ID → 합쳐진 작품의 상세
        if keep in details:
            shards[zlib.crc32(old.encode()) % SHARDS][old] = details[keep]
    # 화면(assets/app/*.js)이 읽지 않는 필드는 샤드에서 뺀다 — 작품 페이지는 빌드할 때 details 로 다 쓰고,
    # 방문 안내(holding)·검색 링크(find_links)·원본 페이지(image_page)·원문 주소(source_url)는 w/ 페이지 안에 이미 들어가 있다.
    # 108k점 × 세 필드 ≈ 30MB 를 배포본에서 덜어낸다.
    SITE_UNUSED = ("holding", "find_links", "image_page", "source_url")
    for n in range(SHARDS):
        dump(OUT / "works" / f"{n:03d}.json",
             {k: {kk: vv for kk, vv in v.items() if kk not in SITE_UNUSED} for k, v in shards.get(n, {}).items()})

    # 도슨트 하이라이트: 녹음된 음성 해설이 있는 작품 → 작품 이야기가 있는 한국어 해설 작품 (홈·탐색 '도슨트' 탭)
    #   d: 녹음 길이(초) · e: 대본 길이로 어림한 재생 시간(초, 기기 음성 기준) · n: 해설 문장 수 (기본 정보 줄 제외)
    def docent_entry(w):
        e = entry(w)
        dd = details[w["id"]]
        lines = [l for l in dd.get("docent") or [] if l.get("g") != "meta"]
        e["n"] = len(lines)
        if dd.get("audio") and dd["audio"].get("dur"):
            e["d"] = round(dd["audio"]["dur"] / 1000)
        else:
            e["e"] = round(sum(len(l["t"]) / (14 if l.get("l") == "en" else 6.8) + 0.45 for l in dd.get("docent") or []))
        return e
    docent_works = [w for w in paintings if details[w["id"]].get("audio")]
    docent_works.sort(key=lambda w: (rights_tier(w) == 2, w["source"] != "curated"))
    seen_doc = {w["id"] for w in docent_works}
    docent_works += sorted([w for w in paintings if w["id"] not in seen_doc and w.get("story") and has_ko_docent(w)],
                           key=lambda w: (rights_tier(w) == 2, w["source"] != "curated", w.get("year_n") or 9999))
    docent_works = docent_works[:400]
    dl = OUT / "lists" / "special"
    dump(dl / "docent.json", {"type": "special", "id": "docent", "title": "도슨트 하이라이트", "count": len(docent_works),
                              "meta": {"desc": "음성 해설과 포커스 스크립트가 있는 작품", "with_audio": len(seen_doc)},
                              "items": [docent_entry(w) for w in docent_works]})

    # 작품별 정적 상세 페이지 + 사이트맵
    import render_pages  # scripts/render_pages.py
    theme_names = {t["id"]: t["name"] for t in themes}
    # LETSART_PAGES=none → data/v2 만 만든다. git 이 추적하는 파일(사이트맵 등)은 건드리지 않는다 (맥 노드의 보강 입력용).
    # LETSART_PAGES=new → 아직 없는 작품 페이지만 새로 쓴다 (전체 3만여 장을 다시 쓰지 않는다).
    pages_mode = os.environ.get("LETSART_PAGES", "all")
    for w in (everything if pages_mode != "none" else []):
        page = PAGES / f"{w['id']}.html"
        wd = details[w["id"]]   # 이름을 detail 로 두면 main() 의 detail() 함수를 가려 UnboundLocalError 가 난다
        # 사진은 상세 페이지를 액자모드로 넘기는 작은 안내로 쓴다 (배포 1GB 아래 유지, 2026-12-12).
        # LETSART_PAGES=new 여도 사진은 항상 다시 쓴다 — 예전 4KB짜리 사진 페이지가 남으면 용량이 되돌아간다.
        if wd.get("kind") == "photo":
            write_if_changed(page, render_pages.photo_frame_page(wd, SITE))
            continue
        if pages_mode == "new" and page.exists():
            WRITTEN.add(page.resolve())
            continue
        write_if_changed(page, render_pages.work_page(wd, theme_names, SITE))
    for old, keep in (merged.items() if pages_mode != "none" else []):
        if keep in details:
            write_if_changed(PAGES / f"{old}.html", render_pages.moved_page(details[keep], SITE))
    if pages_mode == "all":
        remove_stale(PAGES, "*.html")
    # 사진 상세는 액자모드로 넘어가는 안내 페이지라 사이트맵에는 넣지 않는다 (색인 대상은 액자모드 화면)
    urls = [SITE, SITE + "explore.html"] + [f"{SITE}w/{w['id']}.html" for w in everything if details[w["id"]].get("kind") != "photo"]
    urls += [f"{SITE}collection.html?type={k}&amp;id={i}" for k, coll in (("museum", museums), ("theme", themes), ("artist", artists), ("era", era_index)) for i in [c["id"] for c in coll]]
    # 사이트맵: Google은 파일당 50,000개까지만 읽는다. 5만 개 단위로 나누고
    # sitemap.xml은 인덱스로 남겨 기존 주소가 그대로 유효하게 한다.
    # (다음 빌드부터 적용된다 — 이 PR에서는 생성 코드만 바꾼다.)
    SITEMAP_MAX = 50000
    chunks = [urls[i:i + SITEMAP_MAX] for i in range(0, len(urls), SITEMAP_MAX)] or [[]]
    for n, part in enumerate(chunks if pages_mode != "none" else [], 1):
        write_if_changed(ROOT / f"sitemap-{n}.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                         + "\n".join(f"<url><loc>{u}</loc></url>" for u in part) + "\n</urlset>\n")
    if pages_mode != "none":
        write_if_changed(ROOT / "sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                         + "\n".join(f"<sitemap><loc>{SITE}sitemap-{n}.xml</loc></sitemap>" for n in range(1, len(chunks) + 1)) + "\n</sitemapindex>\n")

    # 검색 인덱스 (v2): 예전 search.json(8.2MB)을 ① 명화 ② 사진 두 파일로 나누고, 반복되는 작가·미술관·썸네일 주소 앞부분은
    # 사전(번호)으로 바꿔 크기를 줄인다. 화면은 명화 인덱스부터 받아 바로 검색하고, 사진 인덱스는 필요할 때만 받는다.
    kw_index = {c["id"]: i for i, c in enumerate(vocab)}
    # 조각(part): 한 파일 14,000행까지 (파일당 수 MB 이하 — 화면은 필요한 조각만 차례로 받는다).
    # 'paintings'·'photos' 첫 조각 이름은 예전 화면 호환을 위해 그대로 둔다.
    search_parts = []

    def write_parts(name, items, per=14000):
        items = sorted(items, key=unified.quality)
        for n in range(0, max(1, len(items)), per):
            part = name if n == 0 else f"{name}-{n // per + 1}"
            write_search_index(OUT / "search", items[n:n + per], part, kw_index)
            search_parts.append(part)
    classic = [w for w in playable if not w.get("object") and w.get("genre_code") == "painting"]
    modern = [w for w in playable if not w.get("object") and w.get("genre_code") != "painting"]
    write_parts("paintings", classic)
    write_parts("modern", modern)
    write_parts("objects", [w for w in playable if w.get("object")])
    write_parts("photos", photos)
    dump(OUT / "search" / "vocab.json", {"v": 1, "parts": search_parts, "genres": unified.GENRES,
                                         "concepts": [{"id": c["id"], "ko": c["ko"], "en": c["en"], "n": len(by_kw.get(c["id"]) or [])} for c in vocab]})
    # 날씨·명절 달력: 홈·액자가 오늘 날씨(Open-Meteo, 키 불필요)·날짜에 맞는 테마를 고른다
    today = now.date().isoformat()
    periods = [x for x in (cat_lib.load_json(ROOT / "config/holidays.json", {}) or {}).get("periods", []) if x["to"] >= today][:40]
    live_theme_ids = {t["id"] for t in themes}
    dump(OUT / "calendar.json", {"weather": [x for x in unified.WEATHER if x["theme"] in live_theme_ids],
                                 "holidays": [x for x in periods if x["theme"] in live_theme_ids],
                                 "open_meteo": "https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current=weather_code,is_day",
                                 "default_place": {"name": "서울", "lat": 37.5665, "lon": 126.978}})

    groups = [dict(g) for g in tcfg.get("groups", [])]
    facets = {"museums": museums, "themes": themes,
              "theme_groups": [g for g in groups if any(t.get("group") == g["id"] for t in themes)],
              "genres": [{"id": g, "name": n, "count": sum(1 for w in everything if w.get("genre_code") == g)} for g, n in unified.GENRES.items()],
              "topics": sorted(topic_index, key=lambda x: -x["count"]),
              "collections": [
                  {"id": "special:sculpture", "name": "조각 명작", "count": len(sculpt_works),
                   "thumb": unified.sharp_thumb(sculpt_works[0]) if sculpt_works else "", "cover": (sculpt_works[0]["img"] if sculpt_works else "")},
                  {"id": "special:masterpieces", "name": "큐레이션 명작", "count": len(masterpieces),
                   "thumb": (masterpieces[0]["thumb"] if masterpieces else ""), "cover": (masterpieces[0]["img"] if masterpieces else ""),
                   "museums": sorted(minor_ids)},
                  {"id": "special:objects", "name": "공예·유물", "count": len(objects),
                   "thumb": unified.sharp_thumb(obj_cover) if obj_cover else "", "cover": (obj_cover["img"] if obj_cover else "")},
              ],
              "artists": [{k: a[k] for k in ("id", "name", "name_en", "count", "thumb", "avatar", "life")} for a in artists]}
    dump(OUT / "facets.json", facets)
    # 홈·액자·배경화면·설정은 필터용 전체 facets(작가 5,153명 포함 gzip 약 680KB)를 매번 받지 않는다.
    # 기본 묶음(facets-core: 미술관·테마·그룹·장르·컬렉션, gzip 약 45KB)만 먼저 받고, 작가 목록(facets-artists, gzip 약 540KB)은
    # 작가 섹션·작가 탭에 들어갈 때, 전체 필터(facets.json)는 탐색 화면(explore)에서만 받는다.
    dump(OUT / "facets-core.json", {k: facets[k] for k in ("museums", "themes", "theme_groups", "genres", "collections")})
    dump(OUT / "facets-artists.json", {"artists": facets["artists"]})
    dump(OUT / "facets-artists-top.json", {"artists": facets["artists"][:60]})  # 설정 화면의 재생 소스 고르기

    src_count = Counter(w["source"] for w in playable)

    # R2 전환율: 작품 레코드의 실제 이미지 주소(원화 img · 썸네일 thumb) 호스트로 센다.
    # 예전에는 w["r2"] 플래그(노드가 원화를 올린 federated 작품만 참)만 봐서 큐레이션·위키데이터 작품이
    # 이미 r2.dev 를 쓰고 있어도 0 으로 나왔다. 지금은 주소를 직접 본다.
    r2_host = urllib.parse.urlsplit(public_url("")).netloc

    def on_r2(u: str | None) -> bool:
        host = urllib.parse.urlsplit(u or "").netloc
        return bool(host) and (host == r2_host or host.endswith(".r2.dev"))

    stats = {
        "built_at": now.isoformat(timespec="seconds"),
        "works": len(playable),
        "photos": len(photos),
        "photos_by_source": dict(Counter(p["photo_source"] for p in photos)),
        "photos_by_tier": {str(k): v for k, v in sorted(Counter(p["q"] for p in photos).items())},
        "with_korean_docent": sum(1 for w in playable if has_ko_docent(w)),
        "with_wikipedia": sum(1 for w in playable if w.get("wiki_ko") or w.get("wiki_en")),
        "with_voice_audio": sum(1 for w in playable if details[w["id"]].get("audio")),
        "with_videos": sum(1 for w in playable if w.get("videos")),
        "images_on_r2": sum(1 for w in playable if on_r2(w.get("img")) or on_r2(w.get("thumb"))),
        "images_on_r2_original": sum(1 for w in playable if on_r2(w.get("img"))),  # 원화(img)까지 R2인 작품
        "museums": len(museums), "artists": len(artists), "themes": len(themes),
        "by_genre": dict(Counter(w.get("genre_code") for w in everything)),
        "museums_50plus": sum(1 for m in museums if m["count"] >= 50),
        "topics": len(topic_index),
        "by_source": dict(src_count),
        "by_rights": dict(Counter(w["rights"] for w in playable)),
        "highlights": len(highlights),
        "highlights_unverified": sum(1 for w in highlights if rights_tier(w) == 2),
        "objects": len(objects),
        "major_museums": sum(1 for m in museums if not m.get("minor")),
        "palettes": sum(1 for w in playable if w.get("palette")),
        "excluded_unverified": exclude_unverified,
        "last_collect": last_run,
    }
    dump(OUT / "stats.json", stats, pretty=True)
    WRITTEN.add((OUT / "manifest.json").resolve())
    remove_stale(OUT, "*.json")
    # 빌드 해시: 생성된 모든 파일 내용 기준 (내용이 바뀌면 브라우저/서비스워커 캐시가 자동 갱신됨)
    hasher = hashlib.sha256()
    for f in sorted(OUT.rglob("*.json")):
        if f.name not in ("stats.json", "manifest.json"):  # 빌드 시각만 바뀌는 파일은 제외
            hasher.update(f.name.encode()); hasher.update(f.read_bytes())
    h = hasher.hexdigest()[:12]
    old = load("v2/manifest.json", {}) or {}
    if old.get("build") != h:
        (OUT / "manifest.json").write_text(json.dumps({"build": h, "built_at": stats["built_at"], "shards": SHARDS}), encoding="utf-8")

    # 레거시 헬스 파일도 실측값으로 갱신 (고정 100점 제거)
    srcs = (last_run.get("sources") or {}).values()
    attempted = len(list(srcs))
    succeeded = sum(1 for s in (last_run.get("sources") or {}).values() if s.get("status") == "success")
    if pages_mode != "none":
        (D / "collection_health_pulse.json").write_text(json.dumps({
            "version": "4.0.0", "last_monitored_at": stats["built_at"],
            "collector_sources_attempted": attempted, "collector_sources_succeeded": succeeded,
            "pipeline_health_score": round(succeeded / attempted * 100, 1) if attempted else None,
            "last_run_new_works": last_run.get("total_new"),
            "total_artworks_indexed": stats["works"], "by_source": stats["by_source"], "by_rights": stats["by_rights"],
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"작품 {stats['works']} · 미술관 {len(museums)} · 작가 {len(artists)} · 주제 {len(themes)} · 빌드 {h}")
    print("출처:", dict(src_count))


def write_search_index(folder: Path, items: list[dict], name: str, kw_index: dict | None = None):
    """검색 인덱스 한 조각. rows: [id, 제목, 원제, 작가번호, 미술관번호, 썸네일 앞부분번호, 썸네일 나머지]
    썸네일 나머지에서 마지막 조각이 바로 앞 조각을 다시 담고 있으면 그 부분을 '*' 로 줄인다
    (위키미디어: …/File.jpg/500px-File.jpg → …/File.jpg/500px-*). 화면(core.js)이 같은 규칙으로 되돌린다."""
    def ancestors(u):
        return [u[: i + 1] for i, ch in enumerate(u) if ch == "/" and i > 8]
    anc_count = Counter(a for w in items for a in ancestors(w.get("thumb") or ""))
    artists: dict[tuple, int] = {}
    museums: dict[str, int] = {}
    prefixes: dict[str, int] = {}
    rows = []
    for w in items:
        ak = (w.get("artist") or "", w.get("artist_en") or "")
        ai = artists.setdefault(ak, len(artists))
        mi = museums.setdefault(w.get("museum_name") or "", len(museums))
        th = w.get("thumb") or ""
        anc = [a for a in ancestors(th) if anc_count[a] >= 20]
        pre = anc[-1] if anc else th[: th.rfind("/") + 1]
        rest = th[len(pre):]
        segs = rest.split("/")
        if len(segs) >= 2 and segs[-2] and segs[-2] in segs[-1] and "*" not in rest:
            segs[-1] = segs[-1].replace(segs[-2], "*", 1)
            rest = "/".join(segs)
        pi = prefixes.setdefault(pre, len(prefixes))
        title_en = w.get("title_en") or ""
        # v2 뒤에 붙인 열 (예전 화면은 앞 7열만 읽는다): 주제어 번호들, 장르, 큰 이미지(썸네일 주소와의 차이), 가로/세로 비, 연도
        kw = " ".join(str(kw_index[c]) for c in (w.get("kw") or []) if kw_index and c in kw_index)
        ratio = round(w["w"] / w["h"], 2) if w.get("w") and w.get("h") else ""
        rows.append([w["id"], w["title"] or "", title_en if title_en != w["title"] else "", ai, mi, pi, rest,
                     kw, unified.GENRE_CODE.get(w.get("genre_code") or "painting", 0), unified.diff_url(th, w.get("img") or ""), ratio,
                     str(w.get("year") or "")[:12]])
    dump(folder / f"{name}.json", {"v": 2, "cols": ["id", "title", "title_en", "artist", "museum", "thumb_prefix", "thumb_rest",
                                                    "kw", "genre", "img_diff", "ratio", "year"],
                                   "artists": [list(k) for k in artists], "museums": list(museums), "prefixes": list(prefixes),
                                   "rows": rows})


def merge_same_works(works: dict, media_map: dict, focal: dict) -> dict[str, str]:
    """config/same_works.json: 두 번 등록된 같은 그림을 하나로. {뺄 작품: 남길 작품} 을 돌려준다.
    남길 작품은 해설·음성이 있지만 그림이 폭 1280px 사본이라, 뺄 작품의 큰 그림(폭 1500px 이상)을 가져다 쓴다."""
    out = {}
    for keep, olds in (load_json_config("same_works.json") or {}).items():
        w = works.get(keep)
        if keep.startswith("_") or not w or not w.get("img"):
            continue
        for old in olds:
            o = works.get(old)
            if not o:
                continue
            out[old] = keep
            w["source_url"] = w.get("source_url") or o.get("source_url")
            m = media_map.get(old) or {}
            if m.get("r2") and max(m.get("w") or 0, m.get("h") or 0) >= 1500 and m["sha256"] in (o.get("img") or "") and not w.get("merged_from"):
                w["merged_from"] = old
                w["img"], w["thumb"] = o["img"], o.get("thumb") or w["thumb"]
                media_map[keep] = m
                f = focal.get(keep)
                if focal.get(old) and not (f and f[6] == 3 and focal[old][6] != 3):  # 손으로 고친 초점은 지킨다
                    focal[keep] = focal[old]
    return out


def load_json_config(name: str):
    return cat_lib.load_json(ROOT / "config" / name, {})


def hero_wide(items: list[dict], cover: dict | None, everything: list[dict], media_map: dict, focal: dict) -> dict | None:
    """시대·테마 머리말에 까는 큰 그림. 대표 그림(cover)이 넓은 화면에서 흐려지는 두 곳
    (폭 1280px 로 줄여 둔 featured/ 사본, 843px 만 주는 시카고 미술관)에서 왔을 때만 같은 작품의 큰 사본 → 같은 묶음에서 해설이 있는 가로 그림 순으로 고른다.
    대표 그림을 함부로 바꾸지 않는 이유: 테마 분류에는 어긋난 작품이 섞여 있어 '봄'에 총살 장면이 걸리기도 한다."""
    if not cover or not (cover.get("merged_from") or re.search(r"/featured/|artic\.edu", cover.get("img") or "")):
        return None

    def wide(w, least):
        m = media_map.get(w["id"]) or {}
        return bool(m.get("r2") and (m.get("w") or 0) >= least and m["sha256"] in (w.get("img") or ""))

    name = lambda t: re.sub(r"\s*\(.*?\)", "", t or "")  # noqa: E731  ('인왕제색도 (국보)' → '인왕제색도')

    def same(w):  # '인왕제색도/정선' 과 '정선 필 인왕제색도/겸재 정선' 은 같은 그림
        return all(len(a) > 1 and len(b) > 1 and (a in b or b in a) for a, b in
                   ((name(w["title"]), name(cover["title"])), (w["artist"], cover["artist"])))

    # 세로 그림은 넓은 머리말에서 한 토막만 보인다(시녀들은 어두운 천장만) → 가로 그림만
    ratio = lambda w: media_map[w["id"]]["w"] / (media_map[w["id"]].get("h") or 1)  # noqa: E731
    ok = [w for w in everything if wide(w, 1600) and ratio(w) >= 1.2 and same(w)]
    if not ok:
        ok = [w for w in items if wide(w, 1800) and 1.25 <= ratio(w) <= 2.2
              and not w.get("nsfw") and not w.get("object") and rights_tier(w) != 2 and w.get("kind") != "photo"
              and (w.get("story") or w.get("wiki_ko"))]
    if not ok:
        return None
    best = min(ok, key=lambda w: (not w.get("story"), not w.get("wiki_ko"), not w.get("review"), not w.get("desc"), unified.quality(w)))
    f = focal.get(best["id"])
    # 얼굴(1)·사람이 고친(3) 초점만 믿는다. 자동 추정은 넓은 화면에서 다리만 남기도 해서 조금 위쪽을 기본으로 쓴다
    f = [round(x, 2) for x in f[:6]] + [f[6]] if f and f[6] in (1, 3) else [0.5, 0.4, 0.5, 0.4, 0.5, 0.4, 0]
    return {"i": best["id"], "t": best["title"], "a": best["artist"], "im": best["img"], "f": f}


def load_audio() -> dict[str, list[dict]]:
    """노드들이 만든 음성 도슨트 (R2 에 올라간 것만). 작품당 최신 순."""
    out = defaultdict(list)
    for node in cat_lib.all_nodes_on_disk():
        for rec in cat_lib.read_jsonl(cat_lib.node_dir(node) / "audio.jsonl"):
            if rec.get("r2"):
                out[rec["id"]].append(rec)
    preferred = (cat_lib.load_json(ROOT / "config" / "voice.json", {}) or {}).get("node_provider", "chatterbox")
    for v in out.values():
        # 같은 스크립트에 음성이 여럿이면: 맥에서 만든 자연스러운 음성(node_provider) 우선, 그다음 최신
        v.sort(key=lambda r: (r.get("provider") == preferred, r.get("at") or ""), reverse=True)
    return out


def has_ko_docent(w: dict) -> bool:
    return bool(w.get("story") or w.get("review") or w.get("desc") or w.get("wiki_ko"))


# ------------------------------------------------------------------ 외부 해설 영상 연결
def title_key(t: str | None) -> str:
    """영어 제목 비교용: 악센트·괄호·구두점·관사를 떼고 소문자로."""
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", t)
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = re.sub(r"^(the|a|an|le|la|les|l|el|il|lo|der|die|das|de|het) ", "", t.strip())
    return re.sub(r"\s+", " ", t).strip()


def slug_file(aid: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", aid) + ".json"


def ko_key(t: str | None) -> str:
    return re.sub(r"[^가-힣a-z0-9]+", "", (t or "").lower())


def load_ko_cols() -> dict:
    """(작가ID, 영어 제목 키 | 한국어 제목 키) → 위키데이터 소장처 {ko, en, qid}."""
    out = {}
    auto = cat_lib.load_json(ROOT / "data/enrich/ko_titles.json", {}) or {}
    for aid, rows in (auto.get("works") or {}).items():
        for r in rows:
            if len(r) > 2 and r[2]:
                if r[0]:
                    out.setdefault((aid, title_key(r[0])), r[2])
                for k in r[1]:
                    out.setdefault((aid, ko_key(k)), r[2])
    return out


def load_ko_titles() -> dict:
    """(작가ID, 정규화 영어 제목) → [한국어 제목, 별칭…]. 수동 사전이 위키데이터보다 앞선다. 작가ID '*' 는 작가 무관."""
    out: dict = {}
    seen_ko: dict = defaultdict(set)  # (작가, 영어 제목) → 서로 다른 한국어 이름들 — 둘 이상이면 어느 작품인지 알 수 없어 붙이지 않는다
    auto = cat_lib.load_json(ROOT / "data/enrich/ko_titles.json", {}) or {}
    for aid, rows in (auto.get("works") or {}).items():
        for r in rows:
            en, kos = r[0], r[1]
            k = (aid, title_key(en))
            if k[1]:
                seen_ko[k].add(kos[0] if kos else "")
            if k[1] and k not in out:
                out[k] = list(kos)
    # 위키데이터 전수(ko_titles_wd_all.py): 한국어 이름이 있는 모든 작품 — 창작자 QID 로 우리 작가와 잇는다
    wd_all = cat_lib.load_json(ROOT / "data/enrich/ko_titles_wd_all.json", {}) or {}
    q2a: dict = {}
    for a_, q_ in (auto.get("artist_qid") or {}).items():
        q2a.setdefault(q_, []).append(a_)
    for q, ko, en, cr, _ids in wd_all.get("items", []):
        if en and ko and cr in q2a and re.search(r"[가-힣]", ko):
            for a_ in q2a[cr]:
                k = (a_, title_key(en))
                if k[1]:
                    seen_ko[k].add(ko)
                if k[1] and k not in out:
                    out[k] = [ko]
    ambiguous = {k for k, v in seen_ko.items() if len(v) > 1}
    for k in ambiguous:
        out.pop(k, None)
    if ambiguous:
        print(f"[ko_titles] 같은 작가·같은 영어 제목에 한국어 이름이 여럿이라 붙이지 않은 것 {len(ambiguous)}건")
    manual = cat_lib.load_json(ROOT / "config/ko_titles_manual.json", {}) or {}
    for aid, rows in manual.items():
        if aid.startswith("_"):
            continue
        for en, kos in rows.items():
            k = (aid, title_key(en))
            out[k] = list(dict.fromkeys(list(kos) + out.get(k, [])))
    return out


GENERIC_TITLES = {"자화상", "풍경", "정물", "초상", "무제", "누드", "습작", "꽃", "여인", "소녀", "수태고지", "성모자", "십자가", "십자가 처형",
                  "동방박사의 경배", "성가족", "목욕하는 여인들", "해바라기", "수련", "바다", "겨울", "봄", "여름", "가을"}


def link_videos(playable, artists, videos: dict, manual: list):
    """영상 제목·설명에 작품 제목/작가 이름이 들어 있으면 연결한다.
    - 작가: 전체 이름 또는 성(마지막 단어, 2자 이상이며 다른 작가와 겹치지 않을 때)
    - 작품: 한국어 제목 3자 이상. 흔한 제목(자화상·수련 등)이거나 같은 제목이 여러 점이면 작가 이름도 함께 나와야 한다."""
    alias = {}
    last_count = Counter()
    for a in artists:
        if re.search(r"[가-힣]", a["name"]):
            last_count[a["name"].split()[-1]] += 1
    for a in artists:
        names = set()
        if re.search(r"[가-힣]", a["name"]):
            names.add(a["name"])
            last = a["name"].split()[-1]
            if len(last) >= 2 and last_count[last] == 1:
                names.add(last)
        if a.get("name_en") and len(a["name_en"]) > 6:
            names.add(a["name_en"])
        alias[a["id"]] = names
    by_title = defaultdict(list)
    for w in playable:
        for raw in [w["title"]] + list(w.get("ko_aliases") or []):
            t = re.sub(r"\s*\(.*?\)\s*", "", raw or "").strip("〈〉《》 ")
            if re.search(r"[가-힣]", t) and len(t) >= 3 and w not in by_title[t]:
                by_title[t].append(w)
    work_links, artist_links = defaultdict(list), defaultdict(list)
    for vid, v in videos.items():
        vt, vd = v.get("title") or "", v.get("description") or ""
        in_title_artists = {aid for aid, names in alias.items() if any(n in vt for n in names)}
        any_artists = in_title_artists | {aid for aid, names in alias.items() if any(n in vd for n in names)}
        for aid in in_title_artists:  # 작가 연결은 영상 제목에 이름이 있을 때만 (설명란 언급은 잡음이 많음)
            artist_links[aid].append(vid)
        # 작품 연결은 영상 '제목'에 작품명이 있을 때만 (설명란은 다른 작품·해시태그가 많아 잡음이 큼)
        hits = [t for t in by_title if t in vt]
        # 긴 제목이 맞으면 그 안에 든 짧은 제목은 버린다 ('귀에 붕대를 감은 자화상' ⊃ '자화상')
        hits = [t for t in hits if not any(t != u and t in u for u in hits)]
        for t in hits:
            ws = by_title[t]
            # 흔한 제목·여러 점이 같은 제목·짧은 제목(공백 빼고 6자 미만)은 그 작가 이름이 영상 제목이나 설명에 있어야 한다
            generic = t in GENERIC_TITLES or len(ws) > 1 or len(t.replace(" ", "")) < 6
            for w in ws:
                if vid in work_links[w["id"]]:
                    continue
                # 흔한 제목('자화상' 등)은 작가가 영상 '제목'에 나와야 한다 (설명란 언급만으로는 다른 화가의 자화상일 수 있음)
                need = in_title_artists if t in GENERIC_TITLES else any_artists
                if not generic or w["artist_id"] in need:
                    work_links[w["id"]].append(vid)
    def card(vid):
        v = videos[vid]
        return {"id": vid, "title": v.get("title"), "channel": v.get("channel"), "published": (v.get("published") or "")[:10],
                "platform": "youtube", "url": f"https://www.youtube.com/watch?v={vid}"}
    for w in playable:
        own = sorted(set(work_links.get(w["id"], [])), key=lambda x: videos[x].get("published") or "", reverse=True)[:4]
        rel = [x for x in sorted(set(artist_links.get(w["artist_id"] or "", [])), key=lambda x: videos[x].get("published") or "", reverse=True) if x not in own][:3]
        if own or rel:
            w["videos"] = {"work": [card(x) for x in own], "artist": [card(x) for x in rel]}
    for m in manual:  # 직접 등록한 링크 (TikTok, Instagram, 네이버TV 등)
        targets = [w for w in playable if w["id"] == m.get("work_id") or (m.get("artist_id") and w["artist_id"] == m.get("artist_id"))]
        for w in targets:
            w.setdefault("videos", {"work": [], "artist": []})
            key = "work" if w["id"] == m.get("work_id") else "artist"
            item = {"title": m.get("title"), "channel": m.get("channel"), "platform": m.get("platform", "link"), "url": m["url"]}
            if not any(x["url"] == item["url"] for x in w["videos"][key]):
                w["videos"][key].insert(0, item)
    print(f"외부 해설 영상 {len(videos)}개 → 작품 연결 {len(work_links)}점 · 작가 연결 {len(artist_links)}명")


def tts_clean(s: str) -> str:
    """읽기 어색한 괄호 속 원어·생몰년, 각주 표시를 뺀다 (화면 표시는 원문 그대로)."""
    s = re.sub(r"\s*\([^()]*\)", "", s)
    s = re.sub(r"\[[^\]]*\]", "", s)
    return re.sub(r"\s{2,}", " ", s).strip()


PHOTO_SOURCES = {"commons": "Wikimedia Commons", "nasa": "NASA", "pexels": "Pexels", "unsplash": "Unsplash", "nps": "미국 국립공원관리청(NPS)"}
# 액자 재생 순서 단계 (작을수록 먼저). 같은 단계 안에서는 출처를 골고루 섞는다.
#   0 알찬 사진·Unsplash/Pexels  1 NPS·NASA  2 우수 사진·분류 모름  3 원본 긴 변 3000px 미만(전문 사진 서비스 제외)
PHOTO_TIER = {"featured": 0, "pro": 0, "nps": 1, "nasa": 1, "quality": 2, "other": 2}
LOWRES_EDGE = 3000


def portrait_ratio(p: dict | None):
    if p and p.get("w") and p.get("h"):
        return round(p["w"] / p["h"], 3)
    return None


def orient_of(w, h) -> str:
    """사진 방향 — 세로(모바일·피봇) / 가로(데스크톱·TV) / 정사각."""
    try:
        w, h = float(w), float(h)
    except (TypeError, ValueError):
        return ""
    if not w or not h:
        return ""
    return "portrait" if h >= w * 1.05 else "landscape" if w >= h * 1.05 else "square"


def photo_rank(grade: str | None, ow, oh) -> int:
    tier = PHOTO_TIER.get(grade or "", 2)
    if grade not in ("pro", "nasa") and ow and oh and max(int(ow), int(oh)) < LOWRES_EDGE:
        tier = 3
    return tier


def photo_order(items: list[dict]) -> list[dict]:
    """단계 순서대로, 단계 안에서는 출처를 번갈아 (같은 출처 사진이 몰리지 않게). 매 빌드 같은 순서."""
    out = []
    for tier in sorted({p["q"] for p in items}):
        by_src = defaultdict(list)
        for p in sorted((p for p in items if p["q"] == tier), key=lambda x: zlib.crc32(x["id"].encode())):
            by_src[p["photo_source"]].append(p)
        queues = sorted(by_src.values(), key=len, reverse=True)
        while any(queues):
            for qu in queues:
                if qu:
                    out.append(qu.pop(0))
    return out


def wm_size(url: str, width: int) -> str:
    """위키미디어 썸네일은 표준 폭(500, 960, 1280, 1920, 3840 …)만 빠르게 캐시된다. 추적용 쿼리도 뗀다."""
    url = (url or "").split("?")[0] if "wikimedia.org" in (url or "") else url
    url = url.replace("https://thumb.wikimedia.org/", "https://upload.wikimedia.org/")
    if "upload.wikimedia.org/wikipedia/commons/thumb/" in url:
        return re.sub(r"/\d+px-", f"/{width}px-", url)
    m = re.match(r"https://upload\.wikimedia\.org/wikipedia/commons/([0-9a-f])/([0-9a-f]{2})/([^/]+)$", url or "")
    if m:  # 원본 주소 → 표준 썸네일 주소
        return f"https://upload.wikimedia.org/wikipedia/commons/thumb/{m[1]}/{m[2]}/{m[3]}/{width}px-{m[3]}"
    return url


def load_photos() -> list[dict]:
    """노드들이 모은 풍경 사진 (data/catalog/<node>/photos.jsonl), 사진 ID 로 중복 제거."""
    if os.environ.get("LETSART_NO_PHOTOS") == "1":  # 작품 데이터만 빠르게 확인할 때 (사진 갤러리는 빼고 빌드)
        return []
    seen, out = set(), []
    grades = cat_lib.load_json(ROOT / "data/media/photo_grades.json", {}) or {}
    us_meta = cat_lib.load_json(ROOT / "data/enrich/unsplash_meta.json", {}) or {}  # Unsplash 사진가 프로필 링크 보강 (scripts/collect/unsplash_collector.py)
    for node in cat_lib.all_nodes_on_disk():
        for r in cat_lib.read_ledger(cat_lib.node_dir(node) / "photos.jsonl"):
            if r["id"] in seen or not r.get("img"):
                continue
            seen.add(r["id"])
            g = grades.get(r["id"]) or {}
            if g.get("g") == "gone":
                continue  # 원본이 공용에서 지워진 사진
            um = us_meta.get(r["id"]) or {}
            if um.get("gone"):
                continue  # Unsplash 에서 내려간 사진
            grade = r.get("grade") or g.get("g") or {"unsplash": "pro", "pexels": "pro", "nasa": "nasa"}.get(r.get("source"))
            ow, oh = r.get("orig_w") or g.get("ow"), r.get("orig_h") or g.get("oh")
            title = re.sub(r"^\d+[\s_-]+|\s*\((?:cropped|edited)\)", "", clean(r.get("title") or "")).strip() or "Untitled"
            src = PHOTO_SOURCES.get(r.get("source"), r.get("source", ""))
            themes_r = r.get("themes") or []
            is_wall = bool(r.get("wallpaper")) or any(str(t).startswith("wp-") for t in themes_r)
            out.append({
                "id": r["id"], "kind": "photo", "photo_source": r.get("source"), "title": title, "title_en": "",
                "artist": clean(r.get("creator")) or src, "artist_en": "", "artist_id": None, "year": None, "year_n": None,
                "medium": "사진", "dims": "", "museum_id": None, "museum_name": "", "source": "photo", "rights": r.get("license") or "",
                "license_url": r.get("license_url"), "source_label": src, "source_url": r.get("source_url") or "",
                "img": wm_size(r["img"], 1920), "thumb": wm_size(r.get("thumb") or r["img"], 500), "w": r.get("w"), "h": r.get("h"),
                "desc_en": clean(r.get("desc_en")), "desc_ko": clean(r.get("desc_ko")), "themes": themes_r, "tags": "", "korean": False,
                "grade": grade, "orig_w": ow, "orig_h": oh, "q": photo_rank(grade, ow, oh),
                "topics": r.get("topics") or [], "topic_q": r.get("topic_q") or "",
                "creator_url": r.get("creator_url") or um.get("creator_url") or "",
                "unsplash_url": r.get("unsplash_url") or ("https://unsplash.com/?utm_source=letsart&utm_medium=referral" if r.get("source") == "unsplash" else ""),
                # 배경화면(월페이퍼) 메타: 방향·테마·색·태그 — 액자·배경화면 탐색 화면이 쓴다
                "wallpaper": is_wall, "orient": r.get("orient") or (orient_of(w_, h_) if (w_ := r.get("orig_w") or r.get("w")) and (h_ := r.get("orig_h") or r.get("h")) else ""),
                "colors": r.get("colors") or [], "wp_tags": [clean(t) for t in (r.get("tags") or []) if isinstance(t, str)][:24],
                "px_created": r.get("px_created") or "",
            })
    return out


def photo_detail(w: dict) -> dict:
    credit = f"사진 {w['artist']} · {w['rights']} · {w['source_label']}"
    d = {k: w.get(k) for k in ("id", "title", "artist", "img", "thumb", "themes", "source_url", "desc_en", "license_url", "source_label",
                               "creator_url", "unsplash_url")}
    d = {k: v for k, v in d.items() if v not in (None, "", [])}
    d.update({"kind": "photo", "source": "photo", "rights": w["rights"], "medium": "사진", "caption": credit, "credit": credit})
    if w.get("photo_source") == "unsplash":
        # Unsplash 가이드라인: 'Photo by <사진가> on Unsplash' — 사진가 프로필·Unsplash 링크(utm) 함께
        d["credit"] = d["caption"] = f"Photo by {w['artist']} on Unsplash"
        d["credit_links"] = [{"t": w["artist"], "u": w.get("creator_url") or w.get("source_url") or ""},
                             {"t": "Unsplash", "u": w.get("unsplash_url")}]
        d["license"] = "Unsplash License"
    lines = [{"l": "ko", "t": f"지금 보시는 사진은 {w['title']}입니다." if re.search(r"[가-힣]", w["title"]) else "지금 보시는 풍경 사진입니다."},
             {"l": "ko", "t": f"{w['source_label']}에 공개된 {w['artist']}의 사진이에요."}]
    if w.get("desc_ko"):
        lines.append({"l": "ko", "t": w["desc_ko"]})
    en = [tts_clean(x) for x in sentences(w.get("desc_en") or "", 320)]
    if en:
        lines.append({"l": "ko", "t": "사진에 붙은 설명을 원문 그대로 들려드릴게요."})
        lines += [{"l": "en", "t": x} for x in en if len(x) > 3]
    d["docent"] = lines
    return d


def detail(w: dict, audio_map: dict) -> dict:
    if w.get("kind") == "photo":
        return photo_detail(w)
    d = {k: w.get(k) for k in ("id", "title", "title_en", "artist", "artist_en", "artist_id", "year", "medium", "dims",
                               "museum_id", "museum_name", "source", "rights", "source_url", "img", "thumb", "themes",
                               "palette", "video", "desc_en", "story_src", "videos", "holding", "find_links", "title_hanja",
                               "image_page", "genre_code", "license", "credit", "license_url", "no_crop", "title_ko_ref")}
    d = {k: v for k, v in d.items() if v not in (None, "", [])}
        # 주제어(subj)·양식/문화권(origin: 문화권+양식+유파)·작품 종류(object_name)는 수집 때 이미 있던 값이라
    # 상세에만 싣는다. 한 글자 조각·중복은 표시용으로 거르고, 값이 없으면 키를 만들지 않는다.
    subj, seen_subj = [], set()
    for s in w.get("subj") or []:
        s = clean(s) if isinstance(s, str) else ""
        if len(s) < 2 or s.lower() in seen_subj:
            continue
        seen_subj.add(s.lower())
        subj.append(s)
    if subj:
        d["subj"] = subj[:12]
    if clean(w.get("origin")):
        d["origin"] = clean(w.get("origin"))
    if clean(w.get("object_name")):
        d["object_name"] = clean(w.get("object_name"))
    body, sources = [], []
    if w.get("story"):
        body.append({"h": "연작 이야기 (같은 제목의 여러 작품 공통)" if w.get("story_shared") else "작품 이야기", "p": w["story"]})
    if w.get("wiki_ko"):
        body.append({"h": "위키백과", "p": w["wiki_ko"]["extract"]})
        sources.append({"t": "위키백과 (CC BY-SA 4.0)", "u": w["wiki_ko"]["url"]})
    if w.get("review"):
        body.append({"h": "도슨트 해설", "p": w["review"]})
    if w.get("desc"):
        body.append({"h": "작품 해설", "p": w["desc"]})
    if w.get("history") and w.get("history") != w.get("desc"):
        body.append({"h": "시대 배경", "p": w["history"]})
    if w.get("curator"):
        body.append({"h": "큐레이터 노트", "p": w["curator"]})
    # 작가 소개 문단은 같은 작가의 모든 작품이 함께 쓰는 글이다 → 작품 해설(body)에 섞지 않고 'artist_note' 로 따로 둔다
    # (화면에서는 '작가에 대하여'로 구분해 보여주고, 작품 설명·검색 요약으로 쓰지 않는다)
    if w.get("artist_story"):
        d["artist_note"] = {"h": "작가 이야기", "p": w["artist_story"]}
    elif w.get("artist_wiki_ko"):
        d["artist_note"] = {"h": "작가 이야기", "p": " ".join(sentences(w["artist_wiki_ko"]["extract"], 700))}
        sources.append({"t": "위키백과 · 작가 (CC BY-SA 4.0)", "u": w["artist_wiki_ko"]["url"]})
    elif w.get("artist_bio"):
        d["artist_note"] = {"h": "작가 소개", "p": w["artist_bio"]}
    if w.get("wiki_en") and not w.get("wiki_ko"):
        d["wiki_en"] = dfmt.clean_prose(" ".join(sentences(w["wiki_en"]["extract"], 900)))
        sources.append({"t": "Wikipedia (CC BY-SA 4.0)", "u": w["wiki_en"]["url"]})
    for b in body:
        b["p"] = dfmt.clean_prose(textfix.fix_text(b["p"]))  # 원문 오기 교정 + 각주 [1]·NBSP 정리
    if d.get("artist_note"):
        d["artist_note"]["p"] = dfmt.clean_prose(textfix.fix_text(d["artist_note"]["p"]))
    if body:
        d["body"] = body
    if sources:
        d["sources"] = sources
    if w.get("fun_en"):
        d["fun_en"] = w["fun_en"]
    lines, is_spoken = docent_lib.effective(w["id"], docent_script(w), SPOKEN,
                                            {r.get("lines_hash") for r in audio_map.get(w["id"], [])})
    d["docent"] = lines
    if is_spoken:
        d["spoken"] = 1
    d["caption"] = caption(w)
    d["rich"] = 1 if (w.get("story") or w.get("review") or w.get("wiki_ko") or w.get("desc")) else 0
    if w.get("object"):
        d["object"] = 1
    lh = docent_lib.lines_hash(lines)
    for rec in audio_map.get(w["id"], []):
        if rec.get("lines_hash") == lh:
            ext = rec.get("ext", "mp3")
            d["audio"] = {"url": public_url(f"att/v1/blobs/{rec['sha256']}.{ext}"), "marks": rec["marks"], "dur": rec.get("dur_ms"), "voice": rec.get("voice")}
            break
    return d


def normalize_display_fields(items: list[dict]) -> None:
    """표시 직전 정제 — 표시 정제 조사(2026-12-30) art 항목을 모든 작품에 적용한다(원본 raw 불변).

    - 제목과 원제가 같으면 원제 한 번만
    - 자동 생성 큐레이터 노트(감상 포인트 템플릿)는 숨김
    - description 과 historical_background 의 같은/겹치는 문단은 한 번만
    - 산문의 위키 각주 [1] 제거, NBSP·제로폭 문자 정리
    - 규격 '30.2 cm × 39.4 cm' → '30.2 × 39.4cm', 재료의 영문 병기 괄호 제거
    """
    for w in items:
        w["title"], w["title_en"] = dfmt.canonical_title(w.get("title"), w.get("title_en"))
        if w.get("desc") or w.get("history"):
            w["desc"], w["history"] = dfmt.dedupe_background(w.get("desc"), w.get("history"))
        if w.get("curator"):
            w["curator"] = dfmt.curator_note(w["curator"])
        for k in ("desc", "history", "curator", "story", "review", "takeaway", "artist_story", "artist_bio", "desc_en", "fun_en"):
            if w.get(k):
                w[k] = dfmt.clean_prose(w[k])
        # wiki_ko·wiki_en 원문은 바로 정제하지 않는다 — 도슨트 대본(음성 해설)의 문장 해시가 그대로 맞아야 기존 녹음이 살아 있다.
        # 화면 본문은 detail() 이 문단을 만들 때 clean_prose 로 정제한다.
        w["dims"] = dfmt.format_dimensions(w.get("dims"))
        w["medium"] = dfmt.format_medium(w.get("medium"))
        w["artist"] = dfmt.tidy_space(w.get("artist"))
        w["artist_en"] = dfmt.tidy_space(w.get("artist_en"))


def real_note(s):
    """'기법: ... 뛰어난 미학적 구성을 보여주는 작품.' 같은 자동 생성 문구는 버린다."""
    return dfmt.curator_note(s)


def caption(w):
    """로어서드에 표시할 한 줄 요약."""
    for key in ("takeaway", "desc", "review", "story"):
        s = sentences(w.get(key) or "", 140)
        if s:
            return s[0]
    return ""


DESC_KO_AI: dict[str, dict] = {}


def docent_script(w: dict) -> list[dict]:
    """음성 도슨트 문장 목록 {l: 'ko'|'en', t: 문장}.

    구성: 작품 소개 → 제작 연도·재료 → 소장처 → 작품 이야기 → (부족하면) 위키백과 작품 설명 → 해설 →
          (그래도 짧으면) 작가 이야기 → (한국어 자료가 없으면) 미술관·위키백과 영문 해설(영어 음성)"""
    # 각 문장에 묶음 표시 g 를 붙인다 (음성 MP3 매칭용 해시는 l·t 만 보므로 기존 음성은 그대로 유효)
    #   meta: 제목·연도·소장처 같은 기본 정보 / artist: 작가 소개 (같은 작가 작품마다 반복) / en: 영문 원문
    #   액자는 기본 정보뿐인 작품은 도슨트를 건너뛰고, 같은 작가 소개는 한 번만 읽는다.
    out = []
    title = w["title"]
    artist = w["artist"] if not is_unknown(w["artist"]) else ""
    has_ko_title = bool(re.search(r"[가-힣]", title or ""))
    if has_ko_title:
        t = f"〈{title}〉"
        out.append({"l": "ko", "t": f"{artist}의 {t}입니다." if artist else f"{t}입니다.", "g": "meta"})
    elif title and re.search(r"[A-Za-z]", title):
        # 영문 제목을 한국어 음성이 읽으면 어색하다 → 제목은 영어 음성으로, 작가 소개는 한국어로 나눠 읽는다
        out.append({"l": "en", "t": title.rstrip(".") + ".", "g": "meta"})
        out.append({"l": "ko", "t": f"{artist}의 작품입니다." if artist else "작가 미상의 작품입니다.", "g": "meta"})
    else:
        out.append({"l": "ko", "t": f"{artist}의 {title}입니다." if artist else f"{title}입니다.", "g": "meta"})
    y = w.get("year")
    mk = medium_ko(w.get("medium") or "")
    yy = f"{y}년" if isinstance(y, int) or (isinstance(y, str) and re.fullmatch(r"\d{3,4}", y.strip())) else (f"{y}에" if y else "")
    if yy and mk:
        # 조사 '로/으로': 받침이 없거나 ㄹ 받침이면 '로', 그 밖의 받침이면 '으로' (대리석으로 · 청동으로 · 도자기로)
        _last = next((c for c in reversed(mk) if re.match(r"[가-힣]", c)), "")
        _jong = (ord(_last) - 0xAC00) % 28 if _last else 0
        ro = "로" if _jong in (0, 8) else "으로"
        out.append({"l": "ko", "t": f"{yy.rstrip('에')}, {mk}{ro} 완성한 작품입니다." if yy.endswith("년") else f"{yy} {mk}{ro} 완성한 작품입니다.", "g": "meta"})
    elif yy:
        out.append({"l": "ko", "t": f"{yy.rstrip('에')}에 제작되었습니다." if yy.endswith("년") else f"{yy} 제작되었습니다.", "g": "meta"})
    if w.get("museum_name"):
        out.append({"l": "ko", "t": f"현재 {w['museum_name']}에 소장되어 있습니다.", "g": "meta"})

    body: list[str] = []
    tags: list[str] = []
    budget = 900

    # g: 포커스 스크립트 챕터 이름의 근거 (story 작품 이야기 · wiki 백과사전 · note 해설 · take 한 줄 정리)
    def add(text, limit, tag):
        nonlocal budget
        for snt in sentences(text or "", min(limit, budget)):
            snt = tts_clean(snt)
            if len(snt) > 3 and snt not in body:
                body.append(snt)
                tags.append(tag)
                budget -= len(snt)

    add(w.get("story"), 600, "story")
    if budget > 200:
        add((w.get("wiki_ko") or {}).get("extract"), 480, "wiki")
    if budget > 200 and not w.get("story"):
        add(w.get("review"), 300, "note")
    if budget > 200:
        add(w.get("desc"), 300, "note")
    out += [{"l": "ko", "t": x, "g": g} for x, g in zip(body, tags)]
    if w.get("takeaway") and body:
        out.append({"l": "ko", "t": textfix.fix_text(w["takeaway"]), "g": "take"})

    ko_chars = sum(len(x) for x in body)
    # 한국어 해설이 없으면 미술관 영문 해설의 AI 번역을 쓴다 (원문 해시가 일치할 때만, 번역임을 밝힌다)
    ai = DESC_KO_AI.get(w.get("id"))
    if ko_chars < 120 and ai and w.get("desc_en") and ai.get("src_hash") == docent_lib.en_hash(w["desc_en"]):
        ai_s = [tts_clean(x) for x in sentences(ai["text"], 700) if len(x) > 3]
        if ai_s:
            out.append({"l": "ko", "t": "미술관의 영문 해설을 한국어로 옮긴 내용입니다.", "g": "note"})
            out += [{"l": "ko", "t": x, "g": "note"} for x in ai_s]
            ko_chars += sum(len(x) for x in ai_s)
    if ko_chars < 250:
        artist_text = w.get("artist_story") or (w.get("artist_wiki_ko") or {}).get("extract") or w.get("artist_bio")
        a = [tts_clean(x) for x in sentences(artist_text or "", 420)]
        if a:
            out.append({"l": "ko", "t": "작가 이야기를 조금 더 들려드릴게요." if not body else "이 작품을 그린 작가는 어떤 사람이었을까요.", "g": "artist"})
            out += [{"l": "ko", "t": x, "g": "artist"} for x in a if len(x) > 3]
            ko_chars += sum(len(x) for x in a)
    if ko_chars < 120:
        en = w.get("desc_en") or (w.get("wiki_en") or {}).get("extract") or (w.get("artist_wiki_en") or {}).get("extract")
        en_s = [tts_clean(x) for x in sentences(en or "", 480)]
        if en_s:
            out.append({"l": "ko", "t": "미술관과 백과사전의 영문 해설을 원문 그대로 들려드릴게요.", "g": "en"})
            out += [{"l": "en", "t": x, "g": "en"} for x in en_s if len(x) > 3]
    return out


if __name__ == "__main__":
    main()
    # 화면용 후처리: 카드 대표 썸네일(고화질·초점) 고르기 + 기존 데이터로 만드는 무드·문화권 테마 (scripts/ui/postbuild.py)
    sys.path.insert(0, str(Path(__file__).resolve().parent / "ui"))
    import postbuild  # noqa: E402
    postbuild.run(OUT)
    # 미술 용어 사전 (사조·장르·기법 — 편집 원고 + 위키 보충 + 이 카탈로그의 작가·작품): scripts/build_glossary.py
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_glossary  # noqa: E402
    build_glossary.main()
