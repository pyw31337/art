"""
음성 합성 전 발음 다듬기 + 합성 후 발음 검사

1) normalize(text): 합성기가 자주 틀리게 읽는 것을 미리 한글 읽기로 바꾼다
   - 연도·숫자: 1889년 → 천팔백팔십구 년, 73.7 cm → 칠십삼 점 칠 센티미터, 11개 → 열한 개
   - 범위: 1853~1890 → 천팔백오십삼에서 천팔백구십
   - 사용자 사전: config/pronunciation.json  {"MoMA": "모마", "생레미": "생 레미"}
   - 화면에 보이는 스크립트는 그대로 두고, 합성할 때만 바꾼다
2) score(expected, heard): 음성 인식 결과와 원문(정규화 후)의 한글·숫자 일치율 (0~1)
"""
from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DICT_PATH = ROOT / "config" / "pronunciation.json"

DIG = "영일이삼사오육칠팔구"
SMALL = ["", "십", "백", "천"]
NATIVE_1 = ["", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉"]
NATIVE_10 = ["", "열", "스물", "서른", "마흔", "쉰", "예순", "일흔", "여든", "아흔"]
NATIVE_COUNTERS = "개|명|살|마리|가지|군데|송이|그루|척|채|시간"


def sino(n: int) -> str:
    """한자어 수 읽기 (0 ~ 9999,9999)"""
    if n == 0:
        return "영"
    out = []
    for unit, div in (("억", 10**8), ("만", 10**4), ("", 1)):
        part = (n // div) % 10000 if div > 1 else n % 10000
        if not part:
            continue
        s = ""
        for i, d in enumerate(reversed(str(part).zfill(4))):
            d = int(d)
            if d:
                s = ("" if (d == 1 and i > 0) else DIG[d]) + SMALL[i] + s
        if unit == "만" and part == 1:
            s = ""
        out.append(s + unit)
    return "".join(out) or "영"


def native(n: int) -> str:
    """고유어 수 + 단위 앞 형태 (1~99): 11 → 열한"""
    if not 0 < n < 100:
        return sino(n)
    return NATIVE_10[n // 10] + NATIVE_1[n % 10]


def _num(m: re.Match) -> str:
    s = m.group(0)
    if "." in s:
        a, b = s.split(".", 1)
        return sino(int(a.replace(",", ""))) + " 점 " + "".join(DIG[int(c)] for c in b)
    return sino(int(s.replace(",", "")))


_dict_cache: dict | None = None


def user_dict() -> dict:
    global _dict_cache
    if _dict_cache is None:
        try:
            d = json.loads(DICT_PATH.read_text(encoding="utf-8"))
            _dict_cache = {k: v for k, v in d.items() if not k.startswith("_")}
        except (OSError, json.JSONDecodeError):
            _dict_cache = {}
    return _dict_cache


def normalize(text: str) -> str:
    t = text
    for k in sorted(user_dict(), key=len, reverse=True):
        if re.fullmatch(r"[A-Za-z .'-]+", k):  # 영문은 단어 단위로만 (Met 가 Metropolitan 을 바꾸지 않게)
            t = re.sub(r"(?<![A-Za-z])" + re.escape(k) + r"(?![A-Za-z])", user_dict()[k], t)
        else:
            t = t.replace(k, user_dict()[k])
    t = re.sub(r"[〈〉《》「」『』]", "", t)
    t = re.sub(r"(\d+)\s*[~∼–-]\s*(\d+)", lambda m: f"{m[1]}에서 {m[2]}", t)
    t = re.sub(r"(\d+)\s*번째", lambda m: ("첫" if m[1] == "1" else native(int(m[1]))) + " 번째", t)
    t = re.sub(r"(\d+)\s*(" + NATIVE_COUNTERS + r")", lambda m: f"{native(int(m[1]))} {m[2]}", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*cm\b", lambda m: f"{m[1]} 센티미터", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%", lambda m: f"{m[1]} 퍼센트", t)
    t = re.sub(r"(\d+)\s*(년|월|일|세기|점|층|호|위)", lambda m: f"{m[1]} {m[2]}", t)
    t = re.sub(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", _num, t)
    t = re.sub(r"\s*×\s*", " 곱하기 ", t)
    return re.sub(r"\s{2,}", " ", t).strip()


def _key(s: str) -> str:
    return re.sub(r"[^가-힣0-9]", "", s)


def score(expected: str, heard: str) -> float:
    """원문(정규화된 합성 입력)과 음성 인식 결과의 일치율. 숫자는 한글 읽기로 맞춰 비교."""
    a, b = _key(normalize(expected)), _key(normalize(heard))
    if not a:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


class Checker:
    """faster-whisper 로 방금 합성한 문장을 다시 들어 본다 (맥 CPU 에서도 빠른 small 모델)."""

    def __init__(self, model: str = "small"):
        from faster_whisper import WhisperModel
        self.m = WhisperModel(model, device="cpu", compute_type="int8")

    def heard(self, wav_path: str) -> str:
        segs, _ = self.m.transcribe(wav_path, language="ko", beam_size=3, vad_filter=False)
        return " ".join(s.text for s in segs)
