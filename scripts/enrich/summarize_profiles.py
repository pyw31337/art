#!/usr/bin/env python3
"""
작가 프로필 다듬기 — 집 아이맥의 로컬 AI(애플 온디바이스 AI 또는 Ollama)로 짧은 요약·챕터 핵심 문장·연표 제목을 자연스럽게.

원문(위키백과 본문)은 그대로 두고, 다듬은 짧은 글만 따로 저장한다. 빌드는 '원문이 그때와 같을 때만' 다듬은 글을 쓰고,
원문이 바뀌면 프로그램 규칙으로 고른 짧은 글로 돌아간 뒤 다음 실행에서 다시 다듬는다.

  대상: data/v2/artists/<작가ID>.json (빌드 결과)의 summary · chapters[].body · timeline[].desc
  결과: data/enrich/profile_summaries/<노드>.jsonl  {aid, kind: summary|chapter|timeline, key, src, text, model, node, at}
        (노드별 파일 → 두 기기가 동시에 써도 git 충돌 없음, 작가 ID shard 로 나눠 같은 작가를 두 번 다듬지 않음)

  python3 scripts/enrich/summarize_profiles.py --artists 10            # 자동 (애플 → Ollama)
  python3 scripts/enrich/summarize_profiles.py --provider ollama --model gemma3:12b

검증 (하나라도 걸리면 버리고 규칙 요약을 그대로 쓴다)
  - 말줄임표(… ...) 금지 · 길이 제한 · 한글 문장 · 원문에 없는 숫자 금지 · 연표 제목에 다른 연도 금지 · 평서문(…다)으로 끝남
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402
from lib import profiles as prof_lib  # noqa: E402

OUT_DIR = ROOT / "data/enrich/profile_summaries"
HELPER = Path.home() / ".letsart" / "bin" / "docent_rewrite"  # 애플 온디바이스 AI 도우미 (install_launchd.sh 가 빌드)
INSTRUCTIONS = """당신은 미술관 도록의 한국어 편집자입니다. 주어진 원문만 근거로 짧고 자연스러운 한국어 글을 씁니다.
규칙: 원문에 없는 사실·숫자·이름을 만들지 않는다. 말줄임표(… 또는 ...)를 쓰지 않는다. 문장은 '~다.'로 끝맺는다.
설명이나 머리말 없이 결과 문장만 출력한다."""

LIMITS = {"summary": (25, 170), "chapter": (15, 130), "timeline": (6, 40)}


def prompt_for(kind: str, src: str, title: str = "", year: str = "") -> str:
    if kind == "summary":
        return f"다음 작가 소개를 핵심만 담아 두 문장, 120자 안팎으로 요약하세요.\n\n원문:\n{src[:1800]}"
    if kind == "chapter":
        return f"다음은 '{title}' 단락입니다. 이 단락의 핵심을 한두 문장, 90자 이내로 요약하세요.\n\n원문:\n{src[:1800]}"
    return (f"다음 문장에서 {year}년에 일어난 일을 25자 이내의 완결된 한 문장(평서문)으로 쓰세요. "
            f"연도는 쓰지 말고, 주어는 생략해도 됩니다.\n\n원문: {src[:600]}")


def clean(text: str) -> str:
    t = (text or "").strip()
    t = re.sub(r"^\s*(?:요약|결과|답|제목)\s*[:：]\s*", "", t)
    t = re.sub(r"^\s*(?:[-*•·]|\d+[.)])\s*", "", t)
    t = t.strip().strip('"“”\'').strip()
    return re.sub(r"\s+", " ", t)


def validate(kind: str, text: str, src: str, year: str = "") -> str | None:
    lo, hi = LIMITS[kind]
    if not text:
        return "빈 결과"
    if "…" in text or "..." in text:
        return "말줄임표"
    if not (lo <= len(text) <= hi):
        return f"길이 {len(text)}"
    if len(re.findall(r"[가-힣]", text)) < len(text) * 0.4:
        return "한글 비율 낮음"
    nums = set(re.findall(r"\d+", text))
    if nums - set(re.findall(r"\d+", src)):
        return f"원문에 없는 숫자 {sorted(nums - set(re.findall(r'[0-9]+', src)))}"
    if kind == "timeline":
        if re.search(r"\d{4}", text):
            return "연도 포함"  # 연표 제목에는 연도를 쓰지 않는다 (옆에 크게 나온다)
        if re.search(r"일어난 일|원문|문장에서|다음 문장", text):
            return "지시문 반복"
        if re.match(r"^(한|어떤|누군가|그것|이것)\s?(사람|일|것)", text):
            return "모호함"
    if re.search(r"(요약하면|요약:|다음은|아래는)", text):
        return "지시문 반복"
    if not re.search(r"다\.?$", text):
        return "평서문 아님"
    return None


# ------------------------------------------------------------------ 엔진 (naturalize_docent 와 같은 방식)
def apple_available() -> bool:
    return HELPER.exists() and sys.platform == "darwin"


def ollama_url() -> str:
    return os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")


def ollama_available() -> bool:
    try:
        with urllib.request.urlopen(ollama_url() + "/api/tags", timeout=3) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def run_apple(jobs: list[dict]) -> dict[str, str]:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(INSTRUCTIONS)
        inst = f.name
    r = subprocess.run([str(HELPER), inst], input=json.dumps(jobs, ensure_ascii=False), text=True, capture_output=True, timeout=60 * 60)
    os.unlink(inst)
    out = {}
    for line in r.stdout.splitlines():
        try:
            o = json.loads(line)
        except json.JSONDecodeError:
            continue
        if o.get("text"):
            out[o["id"]] = o["text"]
    return out


def run_ollama(jobs: list[dict], model: str) -> dict[str, str]:
    out = {}
    for j in jobs:
        body = json.dumps({"model": model, "stream": False, "options": {"temperature": 0.3},
                           "messages": [{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": j["prompt"]}]}).encode()
        req = urllib.request.Request(ollama_url() + "/api/chat", data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                out[j["id"]] = json.loads(r.read())["message"]["content"]
        except Exception as e:  # noqa: BLE001
            print(f"  ! {j['id']}: {e}", file=sys.stderr)
    return out


# ------------------------------------------------------------------ 대상
def done_keys() -> set:
    keys = set()
    for f in sorted(OUT_DIR.glob("*.jsonl")) if OUT_DIR.exists() else []:
        for r in catalog.read_jsonl(f):
            keys.add((r["aid"], r["kind"], str(r["key"]), r["src"]))
    return keys


def jobs_for(aid: str, page: dict, done: set) -> list[dict]:
    jobs = []
    if page.get("summary") and len(page["summary"]) > 120:
        h = prof_lib.src_hash(page["summary"])
        if (aid, "summary", "", h) not in done:
            jobs.append({"aid": aid, "kind": "summary", "key": "", "src": h, "text_src": page["summary"],
                         "prompt": prompt_for("summary", prof_lib.plain(page["summary"]))})
    for c in page.get("chapters") or []:
        h = prof_lib.src_hash(c.get("body", ""))
        if c.get("body") and (aid, "chapter", c["title"], h) not in done:
            jobs.append({"aid": aid, "kind": "chapter", "key": c["title"], "src": h, "text_src": c["body"],
                         "prompt": prompt_for("chapter", c["body"], title=c["title"])})
    for t in page.get("timeline") or []:
        if not t.get("desc"):
            continue
        h = prof_lib.src_hash(t["desc"])
        if (aid, "timeline", t["year"], h) not in done:
            jobs.append({"aid": aid, "kind": "timeline", "key": t["year"], "src": h, "text_src": t["desc"],
                         "prompt": prompt_for("timeline", t["desc"], year=t["year"])})
    return jobs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node")
    ap.add_argument("--artists", type=int, default=10, help="이번 실행에서 다듬을 작가 수")
    ap.add_argument("--provider", default="auto", choices=["auto", "apple", "ollama"])
    ap.add_argument("--model", default=os.environ.get("LETSART_OLLAMA_MODEL", "gemma3:12b"))
    a = ap.parse_args()
    node = catalog.current_node(a.node)
    provider = a.provider
    if provider == "auto":
        provider = "apple" if apple_available() else "ollama" if ollama_available() else ""
    if not provider:
        print("[profiles-ai] 쓸 수 있는 로컬 AI 가 없어 건너뜁니다 (애플 온디바이스 AI 도우미 또는 Ollama 필요).")
        return
    facets = catalog.load_json(ROOT / "data/v2/facets.json", {"artists": []}) or {"artists": []}
    done = done_keys()
    picked, jobs = 0, []
    for x in sorted(facets["artists"], key=lambda x: -x.get("count", 0)):
        if picked >= a.artists:
            break
        if not catalog.owns(node, x["id"]):
            continue  # 두 기기가 같은 작가를 두 번 다듬지 않게
        page = catalog.load_json(ROOT / "data/v2/artists" / prof_lib.slug_file(x["id"]), {}) or {}
        js = jobs_for(x["id"], page, done)
        if js:
            jobs += js
            picked += 1
    if not jobs:
        print("[profiles-ai] 다듬을 글이 없습니다")
        return
    for i, j in enumerate(jobs):
        j["id"] = f"j{i}"
    print(f"[profiles-ai] {provider} 로 작가 {picked}명 · 글 {len(jobs)}개")
    results = run_apple(jobs) if provider == "apple" else run_ollama(jobs, a.model)
    rows, why = [], {}
    for j in jobs:
        text = clean(results.get(j["id"], ""))
        err = validate(j["kind"], text, j["text_src"], j["key"] if j["kind"] == "timeline" else "")
        if err:
            why[err.split()[0]] = why.get(err.split()[0], 0) + 1
            continue
        if j["kind"] == "timeline":
            text = text.rstrip(".")  # 연표 한 줄 제목은 마침표 없이
        rows.append({"aid": j["aid"], "kind": j["kind"], "key": j["key"], "src": j["src"], "text": text,
                     "model": provider if provider == "apple" else f"ollama:{a.model}", "node": node, "at": catalog.now_iso()})
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    catalog.append_jsonl(OUT_DIR / f"{node}.jsonl", rows)
    print(f"[profiles-ai] 채택 {len(rows)} / {len(jobs)} · 버린 이유 {why}")


if __name__ == "__main__":
    main()
