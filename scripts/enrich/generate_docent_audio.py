#!/usr/bin/env python3
"""
음성 도슨트 MP3 생성 (신경망 음성) + 문장별 시작 시각 기록 → 자막 포커스 정확히 맞춤

  python3 scripts/enrich/generate_docent_audio.py --limit 40 [--provider edge|azure] [--voice ko-KR-SunHiNeural]

엔진
  edge  (기본) Microsoft Edge '소리 내어 읽기'의 신경망 음성. 키가 필요 없다 (pip3 install edge-tts).
        비공식 경로라 서비스 정책이 바뀌면 막힐 수 있다 → 그때는 azure 로 바꾼다.
  azure Azure AI Speech 공식 API. 같은 음성을 쓴다. 무료(F0) 등급은 매달 신경망 음성 일정량 무료.
        환경변수 AZURE_SPEECH_KEY, AZURE_SPEECH_REGION 필요.

동작
  - 빌드된 작품 상세(data/v2/works/*.json)의 도슨트 문장을 한 문장씩 합성해 이어 붙인다.
    MP3 는 고정 비트레이트(48kbps)라 '바이트 수 ÷ 6000 = 초' 로 각 문장의 시작 시각을 정확히 계산할 수 있다.
    → 재생 위치(currentTime)로 지금 읽는 문장을 찾으므로 음성과 스크립트 포커스가 어긋나지 않는다.
  - 파일 이름은 SHA-256 (att/v1/blobs/<sha>.mp3). 외장하드(audio/)와 R2 에 저장.
  - 원장: data/catalog/<node>/audio.jsonl. 스크립트가 바뀌면(script_hash 불일치) 다시 만든다.
  - 한국어 해설이 풍부한 작품부터 만든다. R2 무료 티어 예산(config/r2_budget.json 의 audio_limit_bytes) 안에서만 올린다.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402
from lib.r2 import R2  # noqa: E402
from lib.vault import Vault, find_vault  # noqa: E402

BYTES_PER_SEC = 6000  # audio-24khz-48kbitrate-mono-mp3
FORMAT = "audio-24khz-48kbitrate-mono-mp3"
DEFAULT_VOICES = {"ko": "ko-KR-SunHiNeural", "en": "en-US-AvaMultilingualNeural"}


def script_hash(lines: list[dict], voices: dict, rate: str) -> str:
    return hashlib.sha256(json.dumps([lines, voices, rate], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def lines_hash(lines: list[dict]) -> str:
    """빌드가 '지금 스크립트와 같은 오디오인지' 확인하는 키 (build_site_data.py 와 같은 계산)."""
    return hashlib.sha256(json.dumps([[x.get("l"), x.get("t")] for x in lines], ensure_ascii=False).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ 엔진
async def edge_tts_one(text: str, voice: str, rate: str) -> bytes:
    import edge_tts
    com = edge_tts.Communicate(text, voice, rate=rate)
    buf = bytearray()
    async for ch in com.stream():
        if ch["type"] == "audio":
            buf += ch["data"]
    return bytes(buf)


def azure_tts_one(text: str, voice: str, rate: str) -> bytes:
    key, region = os.environ["AZURE_SPEECH_KEY"], os.environ["AZURE_SPEECH_REGION"]
    from xml.sax.saxutils import escape
    lang = "-".join(voice.split("-")[:2])
    ssml = (f"<speak version='1.0' xml:lang='{lang}'><voice name='{voice}'><prosody rate='{rate}'>"
            f"{escape(text)}</prosody></voice></speak>").encode("utf-8")
    req = urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1", data=ssml, headers={
        "Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml",
        "X-Microsoft-OutputFormat": FORMAT, "User-Agent": "LetsArt-Docent"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def synth(provider: str, text: str, voice: str, rate: str) -> bytes:
    for attempt in range(3):
        try:
            if provider == "azure":
                return azure_tts_one(text, voice, rate)
            return asyncio.run(edge_tts_one(text, voice, rate))
        except Exception as e:  # noqa: BLE001
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))
            print(f"    재시도 ({e})", file=sys.stderr)
    return b""


def build_audio(lines: list[dict], provider: str, voices: dict, rate: str) -> tuple[bytes, list[int]]:
    out = bytearray()
    marks = []
    for ln in lines:
        marks.append(round(len(out) / BYTES_PER_SEC * 1000))
        voice = voices.get(ln.get("l", "ko"), voices["ko"])
        out += synth(provider, ln["t"], voice, rate)
    return bytes(out), marks


# ------------------------------------------------------------------ 대상 고르기
def candidates() -> list[dict]:
    works = []
    for f in sorted((ROOT / "data/v2/works").glob("*.json")):
        for wid, d in (catalog.load_json(f, {}) or {}).items():
            lines = d.get("docent") or []
            ko_chars = sum(len(x["t"]) for x in lines if x.get("l") == "ko")
            if ko_chars >= 120:  # 기본 정보 3문장만 있는 작품은 브라우저 음성으로 충분 → 해설이 있는 작품부터
                works.append({"id": wid, "lines": lines, "score": ko_chars + (2000 if d.get("rich") else 0)})
    works.sort(key=lambda x: -x["score"])
    return works


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--provider", default=os.environ.get("LETSART_TTS", "edge"), choices=["edge", "azure"])
    ap.add_argument("--voice", default=os.environ.get("LETSART_TTS_VOICE", DEFAULT_VOICES["ko"]))
    ap.add_argument("--rate", default="-4%", help="말하기 속도 (예: -4%%, +0%%)")
    ap.add_argument("--vault")
    ap.add_argument("--no-upload", action="store_true")
    a = ap.parse_args()
    node = catalog.current_node(a.node)
    voices = {**DEFAULT_VOICES, "ko": a.voice}
    budget = catalog.load_json(catalog.CONFIG / "r2_budget.json", {}) or {}
    audio_limit = int(budget.get("audio_limit_bytes", 2_500_000_000))
    prefix = budget.get("key_prefix", "att/v1/blobs/")

    vp = find_vault(a.vault)
    vault = Vault(vp) if vp else None
    r2 = None if a.no_upload else R2()
    if not (r2 and r2.available) and not vault:
        print("[audio] R2 자격 증명도 외장하드도 없어 건너뜁니다.", (r2.reason if r2 else ""))
        return

    ledger_path = catalog.node_dir(node) / "audio.jsonl"
    done = {}
    used = 0
    for n in catalog.all_nodes_on_disk():
        for rec in catalog.read_jsonl(catalog.node_dir(n) / "audio.jsonl"):
            done[(rec["id"], rec["script_hash"])] = rec
            if rec.get("r2"):
                used += int(rec.get("bytes") or 0)

    made = 0
    for w in candidates():
        if made >= a.limit:
            break
        h = script_hash(w["lines"], voices, a.rate)
        if (w["id"], h) in done:
            continue
        try:
            data, marks = build_audio(w["lines"], a.provider, voices, a.rate)
        except ModuleNotFoundError:
            sys.exit("edge-tts 가 없습니다: pip3 install edge-tts")
        except Exception as e:  # noqa: BLE001
            print(f"  ✗ {w['id']}: {e}", file=sys.stderr)
            continue
        sha = hashlib.sha256(data).hexdigest()
        if vault:
            vault.write(sha, data, "audio", "mp3")
        uploaded = False
        if r2 and r2.available and used + len(data) <= audio_limit:
            try:
                r2.put(f"{prefix}{sha}.mp3", data, "audio/mpeg")
                uploaded = True
                used += len(data)
            except Exception as e:  # noqa: BLE001
                print(f"  ! R2 업로드 실패 {w['id']}: {e}", file=sys.stderr)
        rec = {"id": w["id"], "script_hash": h, "lines_hash": lines_hash(w["lines"]), "sha256": sha, "bytes": len(data), "dur_ms": round(len(data) / BYTES_PER_SEC * 1000),
               "marks": marks, "voice": a.voice, "provider": a.provider, "r2": uploaded, "uploads": int(uploaded), "node": node, "at": catalog.now_iso()}
        catalog.append_jsonl(ledger_path, [rec])
        if vault:
            catalog.append_jsonl(vault.root / "ledger" / node / "audio.jsonl", [rec])
        made += 1
        print(f"  ♪ {w['id']}: {len(w['lines'])}문장 · {rec['dur_ms']/1000:.0f}초 · {len(data)//1024}KB · R2 {'O' if uploaded else 'X'}")
    print(f"[audio] 생성 {made}개 · R2 오디오 사용 {used/1e9:.2f}/{audio_limit/1e9:.1f} GB")


if __name__ == "__main__":
    main()
