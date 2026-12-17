#!/usr/bin/env python3
"""작가 사조·시대 분류 — 모든 작가를 정확히 한 카테고리에 넣는다.

예전에는 화면(core.js)에 대표 작가 id 35개만 손으로 적어 두어, 데이터가
늘어난 뒤에도 사조 합계가 27명에 머물고 조선은 id가 바뀌어 0명이 됐다.
이제 빌드 때 전체 작가를 분류해 data/v2/artist_movements.json 으로 내보낸다.

분류 순서
  1) 대표 작가 수동 지정 (인상주의·후기 인상주의·세기말 등 사조가 분명한 경우)
  2) 한국 작가 → 조선 / 한국 근현대, 아시아 작가 → 아시아 전통 / 아시아 근현대
  3) 위키데이터·작가 사전의 사조(movement) 표기
  4) 활동 시기(생몰·활동기·작품 연도 중앙값)로 나눈 시대 구간
  5) 어느 것도 알 수 없으면 '시대 미상'
그래서 카테고리 합계는 언제나 전체 작가 수와 같다.
"""
from __future__ import annotations

import re
import statistics

# 화면(assets/app/core.js MOVEMENTS)과 같은 순서·id·이름을 유지한다.
CATEGORIES = [
    ("medieval", "고대·중세"),
    ("renaissance", "르네상스"),
    ("baroque", "바로크"),
    ("joseon", "조선"),
    ("asia-traditional", "아시아 전통"),
    ("rococo", "로코코·신고전"),
    ("romantic", "낭만·사실"),
    ("impression", "인상주의"),
    ("post", "후기 인상주의"),
    ("fin", "세기말"),
    ("late19", "19세기 후반"),
    ("korean-modern", "한국 근현대"),
    ("asia-modern", "아시아 근현대"),
    ("modern", "20세기·현대"),
    ("unknown", "시대 미상"),
]
CATEGORY_IDS = {cid for cid, _ in CATEGORIES}

# 사조가 분명한 대표 작가. id가 바뀌어도 이름·사조 표기·시기로 다시 잡히도록
# 이 목록은 보조 수단일 뿐이며, 분류 전체가 여기에 기대지 않는다.
CURATED = {
    "a-claude-monet": "impression", "a-pierre-auguste-renoir": "impression",
    "a-auguste-renoir": "impression", "a-edgar-degas": "impression",
    "a-camille-pissarro": "impression", "a-alfred-sisley": "impression",
    "a-edouard-manet": "impression", "a-berthe-morisot": "impression",
    "a-mary-cassatt": "impression",
    "a-vincent-van-gogh": "post", "a-paul-cezanne": "post",
    "a-paul-gauguin": "post", "a-georges-seurat": "post",
    "a-henri-de-toulouse-lautrec": "post", "a-paul-signac": "post",
    "a-rembrandt": "baroque", "a-rembrandt-harmenszoon-van-rijn": "baroque",
    "a-johannes-vermeer": "baroque", "a-peter-paul-rubens": "baroque",
    "a-diego-velazquez": "baroque", "a-frans-hals": "baroque",
    "a-caravaggio": "baroque",
    "a-kim-hong-do": "joseon",
    "a-gustav-klimt": "fin", "a-edvard-munch": "fin", "a-egon-schiele": "fin",
    "a-leonardo-da-vinci": "renaissance", "a-sandro-botticelli": "renaissance",
    "a-albrecht-durer": "renaissance", "a-jan-van-eyck": "renaissance",
    "a-titian": "renaissance",
}

# 생몰이 비어 있어도 조선 화가로 분명한 이름 (build_site_data.JOSEON_PAINTERS와 같은 취지)
JOSEON_NAMES = (
    "김홍도", "정선", "신윤복", "강세황", "김득신", "이인문", "김정희", "심사정",
    "윤두서", "장승업", "최북", "이명기", "조희룡", "허련", "김수철", "변상벽",
    "이재관", "정약용", "안중식", "조석진", "이한철", "유숙", "김준근",
)

# 사조 표기 → 카테고리. 구체적인 표기(후기인상주의)를 일반적인 표기(인상주의)보다 먼저 본다.
MOVEMENT_RULES = [
    ("post", ("후기인상", "후기 인상", "post-impression", "postimpression", "신인상",
              "neo-impression", "점묘", "pointill", "나비파", "les nabis", "퐁타방",
              "pont-aven", "클루아조니즘", "cloisonn")),
    ("fin", ("상징주의", "symbolis", "아르누보", "art nouveau", "유겐트슈틸", "jugendstil",
             "빈 분리", "vienna secession", "secession", "세기말", "fin-de-siècle",
             "fin de siecle", "데카당", "decadent")),
    ("impression", ("인상주의", "impressionis")),
    ("modern", ("표현주의", "expressionis", "야수주의", "fauv", "입체주의", "cubis",
                "추상", "abstract", "초현실", "surreal", "다다", "dada", "팝 아트",
                "pop art", "미니멀", "minimal", "현대미술", "contemporary", "모더니즘",
                "modernis", "바우하우스", "bauhaus", "구성주의", "constructivis",
                "절대주의", "suprematis", "신조형", "de stijl", "미래주의", "futurism",
                "아르데코", "art deco", "극사실", "photoreal", "개념미술", "conceptual",
                "플럭서스", "fluxus", "포스트모던", "postmodern")),
    ("romantic", ("낭만주의", "romanticis", "사실주의", "realism", "바르비종", "barbizon",
                  "허드슨", "hudson river", "라파엘 전파", "pre-raphaelite")),
    ("rococo", ("로코코", "rococo", "신고전", "neoclassic")),
    ("baroque", ("바로크", "baroque", "네덜란드 황금", "dutch golden")),
    ("renaissance", ("르네상스", "renaissance", "매너리즘", "manneris", "초기 플랑드르",
                     "early netherlandish")),
    ("medieval", ("중세", "medieval", "고딕", "gothic", "비잔틴", "byzantine",
                  "로마네스크", "romanesque", "고대 그리스", "ancient greek",
                  "고대 로마", "ancient roman")),
    ("asia-traditional", ("우키요에", "ukiyo-e", "문인화", "남종화", "북종화")),
]

ASIA_GROUPS = {"일본", "중국"}
# '그 밖의 나라' 중 서양식 시대 구분을 그대로 쓰는 지역
WESTERN_RAW = ("브라질", "멕시코", "아르헨티나", "칠레", "페루", "캐나다", "호주",
               "뉴질랜드", "남아프리카", "brazil", "mexico", "argentina", "canada",
               "australia", "new zealand")


def _years(text) -> list[int]:
    """문자열에서 연도로 볼 수 있는 수만 뽑는다 (향년 같은 작은 수는 제외)."""
    if text is None:
        return []
    if isinstance(text, (int, float)):
        return [int(text)] if abs(int(text)) >= 100 else []
    s = str(text)
    out = []
    for m in re.finditer(r"-?\d{3,4}", s):
        y = int(m.group())
        if 100 <= abs(y) <= 2100:
            out.append(y)
    if "기원전" in s:
        out = [-abs(y) for y in out]
    return out


def _life_years(life, birth_hint, death_hint):
    """(출생, 사망, 활동 시작, 활동 끝) — 모르면 None."""
    s = str(life or "")
    ys = _years(s)
    birth = (_years(birth_hint) or [None])[0]
    death = (_years(death_hint) or [None])[0]
    if "활동기" in s and len(ys) >= 2:
        return birth, death, ys[0], ys[1]
    if birth is None and ys:
        birth = ys[0]
    if death is None and len(ys) >= 2:
        death = ys[1]
    if birth is not None and death is not None and (death < birth or death - birth > 130):
        death = None  # 뒤집힌 생몰 등 데이터 오류는 사망 연도를 버린다
    return birth, death, None, None


def _activity_year(birth, death, act_start, act_end, work_years):
    """대표 활동 연도 하나. 생몰이 없으면 작품 연도의 중앙값을 쓴다."""
    if act_start is not None and act_end is not None:
        span = act_end - act_start
        return act_start + 25 if span > 80 else (act_start + act_end) // 2
    if birth is not None:
        year = birth + 30
        if death is not None:
            year = min(year, max(birth + 15, death - 5))
        return year
    if death is not None:
        return death - 30
    ys = sorted(y for y in (work_years or [])
                if isinstance(y, (int, float)) and -3000 <= int(y) <= 2035 and int(y) != 0)
    if ys:
        return int(statistics.median(ys))
    return None


def _era(year):
    if year is None:
        return "unknown"
    if year < 1400:
        return "medieval"
    if year < 1600:
        return "renaissance"
    if year < 1750:
        return "baroque"
    if year < 1820:
        return "rococo"
    if year < 1860:
        return "romantic"
    if year < 1900:
        return "late19"
    return "modern"


def classify_artist(*, artist_id="", name="", name_en="", nation_group="", nation="",
                    movements=None, life="", birth=None, death=None, work_years=None) -> str:
    """작가 한 명을 CATEGORIES 중 하나로 분류한다 (항상 하나를 돌려준다)."""
    if artist_id in CURATED:
        return CURATED[artist_id]
    birth_y, death_y, act_start, act_end = _life_years(life, birth, death)
    year = _activity_year(birth_y, death_y, act_start, act_end, work_years)
    raw = str(nation or "")
    group = str(nation_group or "")

    # 한국 작가: 조선(1392~1910)에 형성된 세대와 근현대 세대를 가른다.
    joseon_name = any(n in str(name or "") for n in JOSEON_NAMES)
    if group == "한국" or any(k in raw for k in ("조선", "대한제국", "고려", "한국")) or joseon_name:
        if birth_y is not None:
            if birth_y < 1392:
                return "medieval"
            return "joseon" if birth_y < 1880 else "korean-modern"
        if year is not None:
            if year < 1392:
                return "medieval"
            return "joseon" if year <= 1910 else "korean-modern"
        # 생몰·작품 연도가 없는 한국 작가는 대부분 근현대 작가다 (조선 화가는
        # 생몰이 있거나 위 이름 목록에 있다). '시대 미상'에 묻지 않는다.
        return "joseon" if joseon_name else "korean-modern"

    # 일본·중국과 그 밖의 아시아 전통 회화는 서양 사조명으로 부르지 않는다.
    is_asia = group in ASIA_GROUPS or (
        group == "그 밖의 나라" and not any(k in raw.lower() for k in WESTERN_RAW))
    if is_asia:
        if year is not None and year < 0:
            return "medieval"
        if birth_y is not None:
            return "asia-modern" if birth_y >= 1870 else "asia-traditional"
        if year is not None:
            return "asia-modern" if year > 1911 else "asia-traditional"
        # 연도를 모르면 아래 사조 표기(우키요에 등)로 판단한다.

    texts = []
    for m in movements or []:
        if isinstance(m, str) and m.strip():
            texts.append(m.strip().lower())
        elif isinstance(m, (list, tuple)):
            texts.extend(str(x).strip().lower() for x in m if str(x).strip())
    for cid, keywords in MOVEMENT_RULES:
        if any(k in t for t in texts for k in keywords):
            if cid == "asia-traditional" and year is not None and year > 1911:
                return "asia-modern"
            return cid

    if is_asia:
        return "unknown"
    return _era(year)
