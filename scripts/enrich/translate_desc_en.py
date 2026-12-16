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


def validate(en: str, ko_sents: list[str]) -> str | None:
    ko = " ".join(ko_sents)
    if not ko_sents:
        return "빈 결과"
    ratio = len(ko) / max(1, len(en))
    if ratio < 0.35 or ratio > 1.4:
        return f"길이 비율 이상 ({ratio:.2f})"
    if len(re.findall(r"[가-힣]", ko)) < len(ko) * 0.5:
        return "한글 비율 낮음"
    src_nums = set(re.findall(r"\d{2,}", en))
    bad = [n for n in re.findall(r"\d{2,}", ko) if n not in src_nums]
    if bad:
        return f"원문에 없는 숫자 {bad[:3]}"
    if re.search(r"[A-Za-z]{3,}", ko):
        return "영어 단어가 번역되지 않고 남음"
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
    todo = [(w, e) for w, e in candidates(done) if catalog.owns(node, w)
            and not (fails.get(w, {}).get("h") == src_hash(e) and fails[w].get("n", 0) >= MAX_TRY)][: a.limit]
    if not todo:
        print("[translate_desc] 옮길 작품이 없습니다")
        return
    jobs = [{"id": w, "prompt": "번역할 영어 해설:\n" + e} for w, e in todo]
    print(f"[translate_desc] {provider} 로 {len(jobs)}점 번역")
    results = nd.run_apple(jobs) if provider == "apple" else nd.run_ollama(jobs, a.model)

    rows, ok = [], 0
    for wid, en in todo:
        sents = nd.parse_output(results.get(wid, ""))
        why = validate(en, sents)
        h = src_hash(en)
        if why:
            f = fails.get(wid) if fails.get(wid, {}).get("h") == h else {"h": h, "n": 0}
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
