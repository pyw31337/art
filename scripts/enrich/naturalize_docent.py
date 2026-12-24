#!/usr/bin/env python3
"""
도슨트 스크립트를 '사람 도슨트가 말하듯' 다듬는다 — 로컬 LLM 사용, 비용 0원.

  python3 scripts/enrich/naturalize_docent.py --limit 30                      # 자동 선택 (apple → ollama)
  python3 scripts/enrich/naturalize_docent.py --provider apple --limit 30     # 애플 온디바이스 AI (macOS 26+)
  python3 scripts/enrich/naturalize_docent.py --provider ollama --model gemma3:12b

왜 필요한가
  음성이 기계적으로 들리는 가장 큰 원인은 엔진보다 '글'이다. 백과사전·해설문은 길고 딱딱한 문어체라
  아무리 좋은 음성으로 읽어도 낭독처럼 들린다. 짧은 구어체 문장 + 문장 사이 쉼 + 질문 억양으로 바꾸면
  같은 엔진에서도 훨씬 자연스럽다 (음성 인식 비교: 문어체 88% → 구어체 95% 명료도).

안전장치
  - 원문에 없는 숫자·영문이 나오거나 길이가 크게 달라지면 버리고 원문을 쓴다 (scripts/lib/docent.py → validate_spoken)
  - 원문이 바뀌면(src_hash 불일치) 자동으로 원문으로 돌아가고, 다음 실행에서 다시 다듬는다
  - 결과: data/enrich/spoken/<node>.jsonl (노드별 파일 → git 충돌 없음)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402
from lib import docent as dl  # noqa: E402

INSTRUCTIONS = """당신은 미술관의 노련한 한국어 도슨트입니다. 아래 해설 문장들을 관람객 앞에서 직접 말하듯 자연스러운 구어체로 다시 써 주세요.

반드시 지킬 것
1. 원문에 없는 사실, 숫자, 연도, 이름을 절대 새로 만들지 마세요. 원문의 중요한 내용은 빠뜨리지 마세요. 겹치는 내용은 하나로 합쳐도 됩니다.
2. 한 문장은 짧게(대략 15~45자). 긴 문장은 둘이나 셋으로 나누세요.
3. '~습니다'와 '~요'를 자연스럽게 섞은 존댓말을 쓰세요. 감탄사나 과장은 쓰지 마세요.
4. 관람객이 그림의 한 부분을 보도록 이끄는 짧은 질문은 많아야 한 번만 쓰세요.
5. 괄호 안 원어, 생몰년, 각주 표시는 빼세요. 작품 제목은 〈 〉로 감싸세요.
6. 첫 문장은 작가와 작품을 소개하세요.
7. 출력은 한 줄에 한 문장만 쓰고, 번호·기호·설명은 붙이지 마세요.

예시
원문:
클로드 모네의 〈수련〉입니다.
1906년, 캔버스에 유채로 완성한 작품입니다.
지베르니 자택 정원에 직접 만든 연못을 수십 년간 반복해 그린 연작 가운데 하나로, 수면에 비친 하늘과 빛의 변화를 형태보다 색채로 포착하려 한 말년의 대표작입니다.
다시 쓴 글:
클로드 모네의 〈수련〉입니다.
1906년에 캔버스에 유채로 그린 작품이에요.
모네는 지베르니 집 정원에 연못을 직접 만들었습니다.
그리고 수십 년 동안 그 연못을 그리고 또 그렸죠.
물 위에 비친 하늘, 보이시나요?
모네는 사물의 모양보다 빛과 색이 바뀌는 순간을 붙잡고 싶어 했습니다.
이 그림은 그런 말년의 대표작 가운데 하나예요."""

HELPER = Path.home() / ".letsart" / "bin" / "docent_rewrite"


def build_prompt(lines: list[dict]) -> str:
    ko = [x["t"] for x in lines if x.get("l") == "ko"]
    return "원문 해설:\n" + "\n".join(ko) + "\n\n위 내용을 도슨트 말투로 다시 쓰세요."


def parse_output(text: str) -> list[str]:
    """한 줄 한 문장 형식을 안 지키는 모델도 있어 문장 단위로 다시 나눈다."""
    out = []
    for ln in (text or "").splitlines():
        ln = re.sub(r"^\s*(?:[-*•·]|\d+[.)])\s*", "", ln).strip().strip('"')
        if ln.startswith(("다시 쓴 글", "원문")):
            continue
        for snt in re.split(r"(?<=[.!?])\s+(?=[가-힣〈\"'A-Z0-9])", ln):
            snt = snt.strip()
            if len(snt) > 2:
                out.append(snt)
    return out


# ------------------------------------------------------------------ 엔진
def apple_available() -> bool:
    return HELPER.exists() and sys.platform == "darwin"


def run_apple(jobs: list[dict]) -> dict[str, str]:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(INSTRUCTIONS)
        inst = f.name
    r = subprocess.run([str(HELPER), inst], input=json.dumps(jobs, ensure_ascii=False), text=True, capture_output=True, timeout=60 * 60)
    os.unlink(inst)
    if r.returncode != 0 and not r.stdout:
        raise RuntimeError(r.stderr.strip()[:300])
    out = {}
    for line in r.stdout.splitlines():
        try:
            o = json.loads(line)
        except json.JSONDecodeError:
            continue
        if o.get("text"):
            out[o["id"]] = o["text"]
        elif o.get("error"):
            print(f"  ! {o['id']}: {o['error'][:120]}", file=sys.stderr)
    return out


def ollama_url() -> str:
    return os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")


def ollama_available() -> bool:
    try:
        with urllib.request.urlopen(ollama_url() + "/api/tags", timeout=3) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def run_ollama(jobs: list[dict], model: str) -> dict[str, str]:
    out = {}
    for j in jobs:
        body = json.dumps({"model": model, "stream": False, "options": {"temperature": 0.4},
                           "messages": [{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": j["prompt"]}]}).encode()
        req = urllib.request.Request(ollama_url() + "/api/chat", data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                out[j["id"]] = json.loads(r.read())["message"]["content"]
        except Exception as e:  # noqa: BLE001
            print(f"  ! {j['id']}: {e}", file=sys.stderr)
    return out


# ------------------------------------------------------------------ 대상
def candidates(spoken: dict) -> list[tuple[str, list[dict]]]:
    items = []
    for f in sorted((ROOT / "data/v2/works").glob("*.json")):
        for wid, d in (catalog.load_json(f, {}) or {}).items():
            if d.get("spoken") or d.get("id", wid) != wid:  # id 가 다르면 합쳐진 작품의 옛 주소
                continue  # 사이트 대본은 이미 다듬은 글이다 — 또 다듬으면 뜻이 틀어지고, 원문 해시가 어긋나 녹음까지 버려진다
            lines = d.get("docent") or []
            ko = sum(len(x["t"]) for x in lines if x.get("l") == "ko")
            if ko < 150:
                continue
            h = dl.lines_hash(lines)
            if any(s.get("src_hash") == h for s in spoken.get(wid, [])):
                continue
            items.append((ko + (3000 if d.get("rich") else 0), wid, lines))
    items.sort(key=lambda x: -x[0])
    return [(w, l) for _, w, l in items]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node")
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--provider", choices=["auto", "apple", "ollama"], default="auto")
    ap.add_argument("--model", default=os.environ.get("LETSART_OLLAMA_MODEL", "gemma3:12b"))
    a = ap.parse_args()
    node = catalog.current_node(a.node)

    provider = a.provider
    if provider == "auto":
        provider = "apple" if apple_available() else "ollama" if ollama_available() else ""
    if not provider:
        print("[naturalize] 쓸 수 있는 로컬 LLM 이 없습니다 — 애플 온디바이스 AI 도우미(~/.letsart/bin/docent_rewrite) 또는 Ollama 를 설치하세요. 건너뜁니다.")
        return
    if provider == "apple" and not apple_available():
        sys.exit("애플 도우미가 없습니다: swiftc -O -parse-as-library scripts/apple/docent_rewrite.swift -o ~/.letsart/bin/docent_rewrite")

    spoken = dl.load_spoken()
    fail_path = catalog.state_dir(node) / "naturalize_failed.json"
    fails = catalog.load_json(fail_path, {}) or {}  # {작품: {"h": 원문 해시, "n": 실패 횟수}} — 같은 원문을 계속 되풀이해 시간을 쓰지 않는다
    MAX_TRY = 2
    todo = [c for c in candidates(spoken) if catalog.owns(node, c[0])
            and not (fails.get(c[0], {}).get("h") == dl.lines_hash(c[1]) and fails[c[0]].get("n", 0) >= MAX_TRY)][: a.limit]  # 여러 노드 동시 운영: 내 몫만
    if not todo:
        print("[naturalize] 다듬을 작품이 없습니다")
        return
    jobs = [{"id": w, "prompt": build_prompt(lines)} for w, lines in todo]
    print(f"[naturalize] {provider} 로 {len(jobs)}점 처리")
    results = run_apple(jobs) if provider == "apple" else run_ollama(jobs, a.model)

    rows, ok, rejected = [], 0, 0
    for wid, lines in todo:
        texts = parse_output(results.get(wid, ""))
        why = dl.validate_spoken(lines, texts)
        if why:
            rejected += 1
            h = dl.lines_hash(lines)
            f = fails.get(wid) if fails.get(wid, {}).get("h") == h else {"h": h, "n": 0}
            f["n"] = f.get("n", 0) + 1
            fails[wid] = f
            print(f"  ✗ {wid}: {why} (실패 {f['n']}/{MAX_TRY})")
            continue
        en = [x for x in lines if x.get("l") == "en"]
        new_lines = [{"l": "ko", "t": t} for t in texts]
        if en:
            new_lines.append({"l": "ko", "t": "이어서 미술관의 영문 해설을 원문 그대로 들려드릴게요."})
            new_lines += [x for x in en if not x["t"].startswith("미술관")]
        rows.append({"id": wid, "src_hash": dl.lines_hash(lines), "lines": new_lines,
                     "model": provider if provider == "apple" else f"ollama:{a.model}", "node": node, "at": catalog.now_iso()})
        ok += 1
    dl.SPOKEN_DIR.mkdir(parents=True, exist_ok=True)
    catalog.append_jsonl(dl.SPOKEN_DIR / f"{node}.jsonl", rows)
    catalog.save_json(fail_path, fails)
    print(f"[naturalize] 채택 {ok} · 원문 유지(검증 실패) {rejected}")


if __name__ == "__main__":
    main()
