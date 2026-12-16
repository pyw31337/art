"""원문 교정 · 안전한 문장 나누기 (도슨트 자막·포커스 스크립트·요약 공용).

1) 원문 교정: 외부 원문(위키백과 등)에 들어 있는 알려진 오기를 고친다. config/text_fixes.json 에 [틀린 표현, 바른 표현] 목록.
   예) 한국어 위키백과 〈별이 빛나는 밤〉 문단의 '미영 P. 블리스'(기계 번역 오기) → '릴리 P. 블리스'(Lillie P. Bliss).
2) 문장 나누기: 마침표 뒤에서 나누되 이름 머리글자(P.)·약어(St. Dr. No. c. ca.)·소수점 뒤에서는 나누지 않는다.
   예전에는 '이 작품은 릴리 P.' / '블리스 유산의 일부로…' 처럼 이름 중간에서 자막이 끊겼다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_FIXES: list[tuple[str, str]] | None = None


def fixes() -> list[tuple[str, str]]:
    global _FIXES
    if _FIXES is None:
        try:
            data = json.loads((ROOT / "config" / "text_fixes.json").read_text(encoding="utf-8"))
            _FIXES = [(a, b) for a, b in data.get("fixes", []) if a and a != b]
        except (OSError, json.JSONDecodeError):
            _FIXES = []
    return _FIXES


def fix_text(s: str) -> str:
    if not s:
        return s
    for a, b in fixes():
        if a in s:
            s = s.replace(a, b)
    return s


# 마침표로 끝나도 문장이 끝난 게 아닌 꼬리: 라틴 대문자 머리글자(P.), 짧은 약어, 숫자 목록 번호(1.)
_NO_BREAK = re.compile(
    r"(?:^|[\s(\"'“‘《〈·,])(?:[A-Z]|[A-Z][a-z]|St|Mt|Dr|Mr|Mrs|Ms|Mme|Mlle|Jr|Sr|No|Nos|Vol|vol|pp|p|ca|c|cf|vs|etc|e\.g|i\.e|U\.S|\d{1,2})\.$"
)


def merge_fragments(parts: list[str]) -> list[str]:
    """정규식으로 나눈 조각 중 '머리글자·약어. ' 에서 잘못 끊긴 것을 다음 조각과 다시 붙인다."""
    out: list[str] = []
    carry = ""
    for p in parts:
        p = (p or "").strip()
        if not p:
            continue
        cur = (carry + " " + p).strip() if carry else p
        if _NO_BREAK.search(cur):
            carry = cur
            continue
        out.append(cur)
        carry = ""
    if carry:
        out.append(carry)
    return out


def split_sentences(text: str, pattern: str = r"(?<=[.!?。])\s+|(?<=다\.)\s*") -> list[str]:
    return merge_fragments(re.split(pattern, text or ""))
