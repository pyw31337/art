"""표시 계층 문자열 정제 — 원본 raw 데이터는 바꾸지 않는다.

전 서비스 데이터 포맷 정제 조사(2026-12-30)의 art 항목을 빌드 표시 직전에 적용한다.

  - title_kr 에 영문 원제가 그대로 들어가 제목과 원제가 같은 경우 → 원제 하나만 표시
  - 기계적으로 반복되는 감상 포인트(큐레이터 노트 템플릿) → 숨김
  - description 과 historical_background 가 같은 글(또는 한쪽이 다른 쪽의 앞부분) → 한 번만
  - 본문 위키 각주 [1] 제거, NBSP·제로폭 문자 정리
  - 규격 "30.2 cm × 39.4 cm" → "30.2 × 39.4cm"
  - 한국어 재료 뒤에 붙은 영문 병기 "캔버스에 유채 (Oil on canvas)" → "캔버스에 유채"
"""
from __future__ import annotations

import re
import unicodedata

_HANGUL_RE = re.compile(r"[가-힣]")
_ZERO_WIDTH_RE = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")
_FOOTNOTE_RE = re.compile(r"[ \t]*\[\d{1,2}\]")
# "30.2 cm × 39.4 cm" / "243.8cm x 182.8cm" → "30.2 × 39.4cm"
_DIM_CM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*cm\s*[×xX]\s*(\d+(?:\.\d+)?)\s*cm")
# 한국어 설명이 앞에 있고 영문 원어만 괄호로 병기한 재료: "캔버스에 유채 (Oil on canvas)"
_MEDIUM_EN_RE = re.compile(r"^(?P<base>.*[가-힣].*?)\s*\((?P<en>[A-Za-z][A-Za-z0-9 ,.'&/\-]*)\)\s*$")
# 자동 생성 감상 포인트: "기법: Oil on canvas. 규격: … 분야의 뛰어난 미학적 구성을 보여주는 작품."
_TEMPLATE_NOTE_RE = re.compile(r"^(?:기법\s*[:：]|.*미학적 구성을 보여주는 작품)", re.S)


def tidy_space(s, zero_width: bool = True) -> str:
    """NBSP·전각 공백·제로폭 문자를 정리하고 가로 공백을 한 칸으로.

    zero_width=False 는 빌드의 clean() 용 — 도슨트 대본 문장 해시(기존 음성·구어체 녹음 매칭)가
    흔들리지 않게 제로폭 문자는 건드리지 않고 NBSP·전각 공백만 정리한다.
    """
    if s is None:
        return ""
    s = str(s).replace("\u00a0", " ").replace("\u3000", " ")
    if zero_width:
        s = _ZERO_WIDTH_RE.sub("", s)
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def strip_footnotes(s) -> str:
    """산문에서 위키 각주 [1]·[12] 를 떼어 낸다: '고흐의 작품이다.[1]' → '고흐의 작품이다.'"""
    if not s:
        return ""
    s = _FOOTNOTE_RE.sub("", s)
    return re.sub(r"[ \t]{2,}", " ", s).strip()


def clean_prose(s) -> str:
    """표시용 산문 정리: 공백 정리 → 각주 제거."""
    return strip_footnotes(tidy_space(s))


def canonical_title(title, title_en="") -> tuple[str, str]:
    """(표시 제목, 부제로 보여 줄 원제).

    제목과 원제가 같으면(대소문자·공백 차이 포함) 원제를 한 번만 보여 준다.
    한글 제목이 있으면 지금처럼 원제를 부제로 함께 둔다.
    """
    t, te = tidy_space(title), tidy_space(title_en)
    if not t:
        return te, ""
    if te:
        a = unicodedata.normalize("NFKC", t).casefold()
        b = unicodedata.normalize("NFKC", te).casefold()
        if a == b:
            return t, ""
    return t, te


def is_template_curator_note(s) -> bool:
    """'기법: … 분야의 뛰어난 미학적 구성을 보여주는 작품.' 같은 자동 생성 문구인가."""
    s = tidy_space(s)
    return bool(s) and bool(_TEMPLATE_NOTE_RE.match(s))


def curator_note(s) -> str:
    """큐레이터 노트 — 자동 생성 템플릿이면 숨긴다(빈 문자열)."""
    s = clean_prose(s)
    return "" if is_template_curator_note(s) else s


def _norm_for_dup(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().casefold()


def _strip_leading_text(full: str, prefix: str) -> str | None:
    """full 이 prefix 로 시작하면(공백 차이 무시) prefix 뒤의 나머지. 아니면 None."""
    words = _norm_for_dup(prefix).split(" ")
    if not words or words == [""]:
        return None
    pat = re.compile(r"\s+".join(re.escape(w) for w in words), re.I)
    m = pat.match(full)
    if not m:
        return None
    return full[m.end():].lstrip(" \n\t-—·.…")


def dedupe_background(desc, hist) -> tuple[str, str]:
    """description(작품 해설)과 historical_background(시대 배경)의 중복을 덜어 낸다.

    - 둘이 같으면 한쪽만 남긴다.
    - 한쪽이 다른 쪽으로 시작하면 그 앞부분을 한 번만 남긴다.
    """
    d, h = clean_prose(desc), clean_prose(hist)
    if not d or not h:
        return d, h
    nd, nh = _norm_for_dup(d), _norm_for_dup(h)
    if nd == nh:
        return d, ""
    if nh.startswith(nd):
        rest = _strip_leading_text(h, d)
        if rest is not None:
            return d, rest
    if nd.startswith(nh):
        rest = _strip_leading_text(d, h)
        if rest is not None:
            return rest, h
    return d, h


def format_dimensions(s) -> str:
    """규격 표기를 통일한다: '30.2 cm × 39.4 cm' → '30.2 × 39.4cm'."""
    s = tidy_space(s)
    if not s:
        return ""
    s = _DIM_CM_RE.sub(lambda m: f"{m.group(1)} × {m.group(2)}cm", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def format_medium(s) -> str:
    """한국어 재료 뒤의 영문 병기 괄호를 덜어 낸다: '캔버스에 유채 (Oil on canvas)' → '캔버스에 유채'.

    영문 재료만 있는 해외 미술관 기록('Steel, iron and brass')은 그대로 둔다.
    """
    s = tidy_space(s)
    if not s:
        return ""
    m = _MEDIUM_EN_RE.match(s)
    if m and _HANGUL_RE.search(m.group("base")):
        return m.group("base").rstrip(" ,·")
    return s
