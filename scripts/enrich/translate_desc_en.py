#!/usr/bin/env python3
"""
미술관 영문 해설(desc_en)을 한국어 해설로 옮긴다 — 로컬 LLM(애플 온디바이스 AI / Ollama), 비용 0원.

  python3 scripts/enrich/translate_desc_en.py --limit 40

원칙
  - '제목'과 달리 해설은 번역으로 쓸 수 있지만, 화면·음성에서 'AI 번역'임을 밝힌다 (빌드가 안내 문장을 붙인다).
  - 원문에 없는 숫자(연도·치수)가 나오거나 길이가 크게 어긋나면 버린다. 한국어 공식 해설·위키백과가 있는 작품은 대상이 아니다.
  - 결과: data/enrich/desc_ko_ai/<node>.jsonl  {id, src_hash(영문 원문 해시), text, model, node, at}
    영문 원문이 바뀌면 해시가 달라져 자동으로 쓰이지 않고, 다시 옮긴다.
  - 실패한 작품은 state/translate_desc_failed.json 에 기록해 같은 실패를 되풀이하지 않는다 (최대 2회).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts/enrich"))
from lib import catalog  # noqa: E402
from lib import docent as dl  # noqa: E402
import naturalize_docent as nd  # noqa: E402

OUT_DIR = ROOT / "data" / "enrich" / "desc_ko_ai"
MAX_TRY = 2
VALIDATOR_VERSION = 2  # 검증 규칙이 바뀌면 올린다 — 이전 검증에서 버려진 작품을 한 번 더 시도한다
MONTH_NUMS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
CODE_TOKEN = re.compile(r"[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*")
CREDIT_RE = re.compile(r"\s*(?:Image\s+Credit|Photo\s+Credit)\s*:.*$", re.I | re.S)

INSTRUCTIONS = """당신은 미술관 해설을 한국어로 옮기는 전문 번역가입니다. 아래 영어 작품 해설을 자연스러운 한국어 존댓말로 번역하세요.

반드시 지킬 것
1. 원문에 없는 사실, 숫자, 연도, 이름을 새로 만들지 마세요. 원문의 내용을 빠뜨리지도 마세요.
2. 인명·지명·작품명은 우리나라에서 통용되는 표기가 확실할 때만 한글로 쓰고, 확실하지 않으면 한글 음역 뒤 괄호 없이 음역만 쓰세요.
3. '~습니다' 체로 쓰고, 한 문장은 짧게(대략 20~60자) 나누세요.
4. 출력은 한 줄에 한 문장만 쓰고, 번호·기호·설명·따옴표는 붙이지 마세요."""


def src_hash(text: str) -> str:
    return dl.en_hash(text)


def clip(text: str) -> str:
    return dl.en_clip(text)


def load_done() -> dict[str, str]:
    done = {}
    if OUT_DIR.exists():
        for f in OUT_DIR.glob("*.jsonl"):
            for line in f.read_text(encoding="utf-8").splitlines():
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                done[r["id"]] = r.get("src_hash", "")
    return done


def without_credit(en: str) -> str:
    """프롬프트에서 맨 끝의 사진 출처(Image Credit: …) 문장을 뺀다 — 회사명 나열이 번역·검증을 망치지 않게."""
    return CREDIT_RE.sub("", en).strip()


def allowed_latin(en: str) -> set[str]:
    """원문에 실제로 있는 약어·시험명·사진 번호 중 대문자 2개 이상 또는 숫자를 포함한 토큰만 허용한다.

    NASA·JAXA·HTV-3·ISS032-E-010758·ExHAM-Antenna·EuTEF 같은 고유 약어·코드는 한국어 해설에서도 남는다.
    일반 영문 단어(소문자 위주, 대문자 1개)는 허용하지 않아 번역 누락은 그대로 잡는다.
    """
    out = set()
    for tok in CODE_TOKEN.findall(en):
        if len(tok) < 3:
            continue
        if sum(1 for ch in tok if ch.isupper()) >= 2 or any(ch.isdigit() for ch in tok):
            out.add(tok)
    return out


def allowed_numbers(en: str) -> set[str]:
    """영문 월 이름을 숫자로 옮긴 것(Oct. 18 → 10월 18일)과 관용 표현(around the clock → 24시간)을 허용한다."""
    out = set()
    for m in re.finditer(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?", en, re.I):
        n = MONTH_NUMS[m.group(1).lower()]
        out.add(str(n))
        out.add(f"{n:02d}")
    if re.search(r"around the clock|day and night|24[- ]hour", en, re.I):
        out.add("24")
    return out


def untranslated_latin(en: str, ko: str) -> str | None:
    """번역되지 않은 영문 단어 찾기 — 원문의 약어·코드는 통과시키고 일반 영문 단어만 잡는다."""
    allowed = allowed_latin(en)
    for m in re.finditer(r"[A-Za-z]{3,}", ko):
        start, end = m.start(), m.end()
        while start > 0 and re.match(r"[A-Za-z0-9.\-]", ko[start - 1]):
            start -= 1
        while end < len(ko) and re.match(r"[A-Za-z0-9.\-]", ko[end]):
            end += 1
        tok = ko[start:end].strip(".-")
        if tok in allowed:
            continue
        if tok and tok in en and (sum(1 for ch in tok if ch.isupper()) >= 2 or any(ch.isdigit() for ch in tok)):
            continue
        return m.group(0)
    return None


def validate(en: str, ko_sents: list[str]) -> str | None:
    ko = " ".join(ko_sents)
    if not ko_sents:
        return "빈 결과"
    ratio = len(ko) / max(1, len(en))
    if ratio < 0.35 or ratio > 1.4:
        return f"길이 비율 이상 ({ratio:.2f})"
    if len(re.findall(r"[가-힣]", ko)) < len(ko) * 0.5:
        return "한글 비율 낮음"
    src_nums = set(re.findall(r"\d{2,}", en)) | allowed_numbers(en)
    bad = [n for n in re.findall(r"\d{2,}", ko) if n not in src_nums]
    if bad:
        return f"원문에 없는 숫자 {bad[:3]}"
    word = untranslated_latin(en, ko)
    if word:
        return f"영어 단어가 번역되지 않고 남음 ({word})"
    if any(len(t) > 180 for t in ko_sents):
        return "너무 긴 문장"
    return None


def candidates(done: dict[str, str]) -> list[tuple[str, str]]:
    items = []
    for f in sorted((ROOT / "data/v2/works").glob("*.json")):
        for wid, d in (catalog.load_json(f, {}) or {}).items():
            en = clip(d.get("desc_en") or "")
            if len(en) < 150:
                continue
            ko_chars = sum(len(x["t"]) for x in d.get("docent") or [] if x.get("l") == "ko" and x.get("g") in ("story", "wiki", "note", "take"))
            if ko_chars >= 120:  # 이미 한국어 해설이 있는 작품은 제외
                continue
            if done.get(wid) == src_hash(en):
                continue
            items.append((0 if d.get("highlight") else 1, -len(en), wid, en))
    items.sort()
    return [(w, e) for _, _, w, e in items]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--provider", choices=["auto", "apple", "ollama"], default="auto")
    ap.add_argument("--model", default=os.environ.get("LETSART_OLLAMA_MODEL", "gemma3:12b"))
    a = ap.parse_args()
    node = catalog.current_node(a.node)
    provider = a.provider
    if provider == "auto":
        provider = "ollama" if nd.ollama_available() else ""  # 애플 온디바이스 AI 는 오역이 잦아 번역에는 쓰지 않는다 (시험 결과)
    if not provider:
        print("[translate_desc] 쓸 수 있는 로컬 LLM 이 없습니다 — 건너뜁니다.")
        return
    nd.INSTRUCTIONS = INSTRUCTIONS  # 같은 엔진 호출부를 번역 지침으로 재사용

    fail_path = catalog.state_dir(node) / "translate_desc_failed.json"
    fails = catalog.load_json(fail_path, {}) or {}
    done = load_done()
    def exhausted(w: str, e: str) -> bool:
        f = fails.get(w) or {}
        return f.get("v") == VALIDATOR_VERSION and f.get("h") == src_hash(e) and f.get("n", 0) >= MAX_TRY

    todo = [(w, e) for w, e in candidates(done) if catalog.owns(node, w) and not exhausted(w, e)][: a.limit]
    if not todo:
        print("[translate_desc] 옮길 작품이 없습니다")
        return
    jobs = [{"id": w, "prompt": "번역할 영어 해설:\n" + without_credit(e)} for w, e in todo]
    print(f"[translate_desc] {provider} 로 {len(jobs)}점 번역")
    results = nd.run_apple(jobs) if provider == "apple" else nd.run_ollama(jobs, a.model)

    rows, ok = [], 0
    for wid, en in todo:
        sents = nd.parse_output(results.get(wid, ""))
        why = validate(en, sents)
        h = src_hash(en)
        if why:
            prev = fails.get(wid) or {}
            f = prev if prev.get("h") == h and prev.get("v") == VALIDATOR_VERSION else {"h": h, "n": 0, "v": VALIDATOR_VERSION}
            f["n"] = f.get("n", 0) + 1
            fails[wid] = f
            print(f"  ✗ {wid}: {why} (실패 {f['n']}/{MAX_TRY})")
            continue
        rows.append({"id": wid, "src_hash": h, "text": " ".join(sents), "model": provider if provider == "apple" else f"ollama:{a.model}",
                     "node": node, "at": catalog.now_iso()})
        ok += 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    catalog.append_jsonl(OUT_DIR / f"{node}.jsonl", rows)
    catalog.save_json(fail_path, fails)
    print(f"[translate_desc] 채택 {ok} · 버림 {len(todo) - ok}")


if __name__ == "__main__":
    main()
