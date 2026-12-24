"""
도슨트 스크립트 공용 규칙 — 빌드(build_site_data.py)와 음성 합성(generate_docent_audio.py)이
반드시 같은 스크립트를 고르도록 한곳에 둔다.

  원본 스크립트: 빌드가 자료(큐레이션·위키백과·미술관 해설)로 조립한 문어체 문장들
  구어체 스크립트: 로컬 LLM(애플 온디바이스 AI / Ollama)이 원본을 도슨트 말투로 다듬은 것
                   data/enrich/spoken/<node>.jsonl  {id, src_hash, lines:[{l,t,p?}], model, at}
  → 원본이 그대로일 때(src_hash 일치)만 구어체를 쓴다. 원본이 바뀌면 자동으로 원본으로 돌아가고 다시 다듬는다.

각 문장 {l: 'ko'|'en', t: 문장, p?: 문장 뒤 쉼(ms)}
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPOKEN_DIR = ROOT / "data" / "enrich" / "spoken"


# ------------------------------------------------------------------ 영문 해설 → 한국어 (AI 번역)
DESC_KO_DIR = ROOT / "data" / "enrich" / "desc_ko_ai"
EN_MAX = 1400


def en_clip(text: str) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    if len(t) <= EN_MAX:
        return t
    cut = t[:EN_MAX]
    i = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[: i + 1] if i > 400 else cut


def en_hash(text: str) -> str:
    return hashlib.sha256(en_clip(text).encode()).hexdigest()[:16]


def load_desc_ko_ai() -> dict[str, dict]:
    """작품ID → {src_hash, text}. 노드별 파일을 합치고 같은 작품은 가장 최근 것."""
    out: dict[str, dict] = {}
    if DESC_KO_DIR.exists():
        for f in sorted(DESC_KO_DIR.glob("*.jsonl")):
            for line in f.read_text(encoding="utf-8").splitlines():
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if r.get("id") and r.get("text") and (r["id"] not in out or (r.get("at") or "") > (out[r["id"]].get("at") or "")):
                    out[r["id"]] = r
    return out


def lines_hash(lines: list[dict]) -> str:
    return hashlib.sha256(json.dumps([[x.get("l"), x.get("t")] for x in lines], ensure_ascii=False).encode()).hexdigest()[:16]


def join_initials(lines: list[dict]) -> list[dict]:
    """머리글자('J.')에서 끊긴 줄은 다음 줄과 잇는다."""
    out: list[dict] = []
    for x in lines:
        if out and out[-1].get("l") == x.get("l") and re.search(r"(?:^|\s)[A-Z]\.$", out[-1].get("t", "").strip()):
            out[-1] = {**out[-1], "t": out[-1]["t"].rstrip() + " " + x.get("t", "").lstrip()}
        else:
            out.append(x)
    return out


def load_spoken() -> dict[str, list[dict]]:
    """모든 노드의 구어체 결과 {작품ID: [결과…]} — 최근 것이 앞.
    한 작품에 여러 결과가 있다. 어느 것이 지금 원문을 다듬은 것인지는 src_hash 로 effective() 가 고른다."""
    out: dict[str, list[dict]] = {}
    if not SPOKEN_DIR.exists():
        return out
    for f in sorted(SPOKEN_DIR.glob("*.jsonl")):
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if r.get("id") and r.get("lines"):
                    out.setdefault(r["id"], []).append(r)
    for rows in out.values():
        rows.sort(key=lambda r: r.get("at") or "", reverse=True)
    return out


def effective(work_id: str, original: list[dict], spoken: dict[str, list[dict]],
              voiced: set[str] | frozenset = frozenset()) -> tuple[list[dict], bool]:
    """(실제로 읽을 문장들, 구어체 여부). original 은 다듬기 전 원문이어야 한다.

    voiced: 이 작품에서 이미 녹음이 있는 대본 해시들. 같은 원문을 다듬은 결과가 여럿이면 녹음이 있는 것을 쓰고,
    원문 녹음만 있으면 원문을 쓴다 — 대본을 바꿔 멀쩡한 녹음을 버리지 않는다."""
    original = join_initials(original)
    h = lines_hash(original)
    options = [join_initials(r["lines"]) for r in spoken.get(work_id, []) if r.get("src_hash") == h]
    for lines in options:
        if lines_hash(lines) in voiced:
            return lines, True
    if h in voiced or not options:
        return original, False
    return options[0], True


# ------------------------------------------------------------------ 쉼(pause) 규칙
def default_pause(i: int, line: dict, lines: list[dict]) -> int:
    """문장 뒤 쉼 길이(ms). 사람 도슨트처럼 소개 묶음 뒤·질문 뒤·언어 전환 앞에서 더 길게 쉰다."""
    if "p" in line:
        return int(line["p"])
    if i == len(lines) - 1:
        return 0
    t = line["t"].strip()
    nxt = lines[i + 1]
    if nxt.get("l") != line.get("l"):
        return 900
    if t.endswith("?"):
        return 850
    if i == 0:
        return 650
    if re.search(r"(소장되어 있습니다|걸려 있어요|걸려 있습니다)\.?$", t):
        return 800  # 기본 정보 → 이야기로 넘어갈 때
    if len(t) > 70:
        return 600
    return 420


def prosody(line: dict, i: int) -> dict:
    """문장별 말하기 속도·높낮이 (작게만 변화를 줘서 단조로움을 줄인다)."""
    t = line["t"].strip()
    if t.endswith("?"):
        return {"rate": "-2%", "pitch": "+5Hz"}
    if i == 0:
        return {"rate": "-7%", "pitch": "+0Hz"}
    if len(t) > 80:
        return {"rate": "+2%", "pitch": "+0Hz"}  # 긴 문장은 살짝 빠르게
    return {"rate": "-3%", "pitch": "+0Hz"}


# ------------------------------------------------------------------ 구어체 결과 검증
def validate_spoken(original: list[dict], spoken_texts: list[str]) -> str | None:
    """LLM 이 사실을 바꾸지 않았는지 간단히 검사. 문제가 있으면 사유를 돌려준다."""
    src = " ".join(x["t"] for x in original if x.get("l") == "ko")
    out = " ".join(spoken_texts)
    if not spoken_texts:
        return "빈 결과"
    ratio = len(out) / max(1, len(src))
    if ratio < 0.55 or ratio > 1.6:
        return f"길이 비율 이상 ({ratio:.2f})"
    src_nums = set(re.findall(r"\d{2,}", src))
    new_nums = [n for n in re.findall(r"\d{2,}", out) if n not in src_nums]
    if new_nums:
        return f"원문에 없는 숫자 {new_nums[:3]}"
    if re.search(r"[A-Za-z]{4,}", out) and not re.search(r"[A-Za-z]{4,}", src):
        return "원문에 없는 영문"
    if any(len(t) > 160 for t in spoken_texts):
        return "너무 긴 문장"
    return None
