#!/usr/bin/env python3
"""
음성 도슨트 생성 — 자연스러운 낭독 + 문장별 시각표(자막 포커스·재생바 동기화)

  python3 scripts/enrich/generate_docent_audio.py --limit 40
  python3 scripts/enrich/generate_docent_audio.py --provider macos --voice "Yuna (Premium)"   # 맥 내장 음성, 완전 로컬
  python3 scripts/enrich/generate_docent_audio.py --provider azure                            # 공식 API

엔진 (모두 무료로 쓸 수 있는 범위)
  edge   Microsoft 신경망 음성 (ko-KR-SunHiNeural 등). 키 불필요. 비공식 경로라 막히면 azure 로 전환.   [기본]
  azure  Azure AI Speech 공식 API. 같은 음성. 무료(F0) 등급 월 사용량 안에서. AZURE_SPEECH_KEY, AZURE_SPEECH_REGION
  macos  맥 내장 'say' 음성 (시스템 설정 → 손쉬운 사용 → 읽기 및 말하기 에서 Yuna 프리미엄 음성 내려받기). 인터넷 불필요.

자연스럽게 들리게 하는 처리
  1) 구어체 스크립트: scripts/enrich/naturalize_docent.py 가 로컬 LLM 으로 다듬은 문장이 있으면 그것을 읽는다
  2) 문장 사이 쉼: 소개 뒤 0.65초, 질문 뒤 0.85초, 이야기로 넘어갈 때 0.8초, 보통 0.42초 (scripts/lib/docent.py)
  3) 문장별 억양: 첫 문장은 천천히, 질문은 살짝 높게, 아주 긴 문장은 살짝 빠르게
  4) 문장 단위 합성 → 이어 붙이기 → 각 문장 시작 시각(ms)을 기록 → 재생 위치로 자막 포커스·재생바를 맞춘다
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402
from lib import docent as dl  # noqa: E402
from lib.r2 import R2  # noqa: E402
from lib.vault import Vault, find_vault  # noqa: E402

# edge/azure 출력: MPEG-2 Layer III 24kHz 48kbps mono (고정 비트레이트 → 바이트 수로 시간을 정확히 계산)
MP3_FORMAT = "audio-24khz-48kbitrate-mono-mp3"
MP3_BPS = 6000
SILENT_FRAME = bytes([0xFF, 0xF3, 0x64, 0xC4]) + bytes(140)  # 24ms 무음 프레임 (같은 규격)
DEFAULT_VOICES = {"edge": {"ko": "ko-KR-SunHiNeural", "en": "en-US-AvaMultilingualNeural"},
                  "azure": {"ko": "ko-KR-SunHiNeural", "en": "en-US-AvaMultilingualNeural"},
                  "macos": {"ko": "Yuna (Premium)", "en": "Ava (Premium)"}}
VOICE_CFG = ROOT / "config" / "voice.json"


def mp3_silence(ms: int) -> bytes:
    return SILENT_FRAME * max(0, round(ms / 24))


# ------------------------------------------------------------------ 엔진: MP3 를 돌려주는 것 (edge, azure)
async def _edge(text: str, voice: str, rate: str, pitch: str) -> bytes:
    import edge_tts
    buf = bytearray()
    async for ch in edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).stream():
        if ch["type"] == "audio":
            buf += ch["data"]
    return bytes(buf)


def _azure(text: str, voice: str, rate: str, pitch: str) -> bytes:
    from xml.sax.saxutils import escape
    key, region = os.environ["AZURE_SPEECH_KEY"], os.environ["AZURE_SPEECH_REGION"]
    lang = "-".join(voice.split("-")[:2])
    ssml = (f"<speak version='1.0' xml:lang='{lang}'><voice name='{voice}'><prosody rate='{rate}' pitch='{pitch}'>"
            f"{escape(text)}</prosody></voice></speak>").encode()
    req = urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1", data=ssml, headers={
        "Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml", "X-Microsoft-OutputFormat": MP3_FORMAT,
        "User-Agent": "LetsArt-Docent"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def synth_mp3(provider: str, text: str, voice: str, rate: str, pitch: str) -> bytes:
    for attempt in range(3):
        try:
            return _azure(text, voice, rate, pitch) if provider == "azure" else asyncio.run(_edge(text, voice, rate, pitch))
        except Exception as e:  # noqa: BLE001
            if attempt == 2:
                raise
            print(f"    재시도 ({e})", file=sys.stderr)
            time.sleep(3 * (attempt + 1))
    return b""


def build_mp3(lines, provider, voices) -> tuple[bytes, list[int], str]:
    out, marks = bytearray(), []
    for i, ln in enumerate(lines):
        marks.append(round(len(out) / MP3_BPS * 1000))
        pr = dl.prosody(ln, i)
        out += synth_mp3(provider, ln["t"], voices.get(ln.get("l", "ko"), voices["ko"]), pr["rate"], pr["pitch"])
        out += mp3_silence(dl.default_pause(i, ln, lines))
    return bytes(out), marks, "mp3"


# ------------------------------------------------------------------ 엔진: macOS say (PCM → AAC)
def build_macos(lines, voices) -> tuple[bytes, list[int], str]:
    if sys.platform != "darwin" or not shutil.which("say"):
        raise RuntimeError("macos 엔진은 맥에서만 쓸 수 있습니다")
    rate_wpm = {"-7%": 165, "-3%": 172, "-2%": 175, "+2%": 182}
    sr = 24000
    pcm = bytearray()
    marks = []
    with tempfile.TemporaryDirectory() as td:
        for i, ln in enumerate(lines):
            marks.append(round(len(pcm) / 2 / sr * 1000))
            pr = dl.prosody(ln, i)
            f = Path(td) / f"{i}.wav"
            subprocess.run(["say", "-v", voices.get(ln.get("l", "ko"), voices["ko"]), "-r", str(rate_wpm.get(pr["rate"], 175)),
                            "-o", str(f), "--file-format=WAVE", f"--data-format=LEI16@{sr}", ln["t"]], check=True)
            with wave.open(str(f)) as w:
                pcm += w.readframes(w.getnframes())
            pcm += bytes(2 * round(sr * dl.default_pause(i, ln, lines) / 1000))
        wav = Path(td) / "all.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(bytes(pcm))
        m4a = Path(td) / "all.m4a"
        subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", "-b", "64000", str(wav), str(m4a)], check=True)
        return m4a.read_bytes(), marks, "m4a"


# ------------------------------------------------------------------ 대상
def candidates(spoken: dict) -> list[dict]:
    works = []
    for f in sorted((ROOT / "data/v2/works").glob("*.json")):
        for wid, d in (catalog.load_json(f, {}) or {}).items():
            original = d.get("docent") or []
            lines, is_spoken = dl.effective(wid, original, spoken)
            ko_chars = sum(len(x["t"]) for x in lines if x.get("l") == "ko")
            if ko_chars >= 120:  # 기본 정보만 있는 작품은 기기 음성으로 충분 → 해설이 있는 작품부터
                works.append({"id": wid, "lines": lines, "spoken": is_spoken,
                              "score": ko_chars + (2000 if d.get("rich") else 0) + (5000 if is_spoken else 0)})
    works.sort(key=lambda x: -x["score"])
    return works


def main():
    cfg = catalog.load_json(VOICE_CFG, {}) or {}
    ap = argparse.ArgumentParser()
    ap.add_argument("--node")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--provider", default=os.environ.get("LETSART_TTS", cfg.get("provider", "edge")), choices=["edge", "azure", "macos"])
    ap.add_argument("--voice", default=os.environ.get("LETSART_TTS_VOICE"))
    ap.add_argument("--vault")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--only", help="이 작품 ID 만 (쉼표로 여러 개)")
    a = ap.parse_args()
    node = catalog.current_node(a.node)
    voices = {**DEFAULT_VOICES[a.provider], **(cfg.get("voices", {}).get(a.provider) or {})}
    if a.voice:
        voices["ko"] = a.voice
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
    done, used = set(), 0
    for n in catalog.all_nodes_on_disk():
        for rec in catalog.read_jsonl(catalog.node_dir(n) / "audio.jsonl"):
            if rec.get("r2") or not (r2 and r2.available):
                done.add((rec["id"], rec.get("lines_hash"), rec.get("voice")))
            if rec.get("r2"):
                used += int(rec.get("bytes") or 0)

    spoken = dl.load_spoken()
    todo = candidates(spoken)
    if a.only:
        keep = set(a.only.split(","))
        todo = [w for w in todo if w["id"] in keep]
    made = 0
    for w in todo:
        if made >= a.limit:
            break
        lh = dl.lines_hash(w["lines"])
        if (w["id"], lh, voices["ko"]) in done:
            continue
        try:
            if a.provider == "macos":
                data, marks, ext = build_macos(w["lines"], voices)
            else:
                data, marks, ext = build_mp3(w["lines"], a.provider, voices)
        except ModuleNotFoundError:
            sys.exit("edge-tts 가 없습니다: pip3 install edge-tts")
        except Exception as e:  # noqa: BLE001
            print(f"  ✗ {w['id']}: {e}", file=sys.stderr)
            continue
        sha = hashlib.sha256(data).hexdigest()
        if vault:
            vault.write(sha, data, "audio", ext)
        uploaded = False
        if r2 and r2.available and used + len(data) <= audio_limit:
            try:
                r2.put(f"{prefix}{sha}.{ext}", data, "audio/mpeg" if ext == "mp3" else "audio/mp4")
                uploaded, used = True, used + len(data)
            except Exception as e:  # noqa: BLE001
                print(f"  ! R2 업로드 실패 {w['id']}: {e}", file=sys.stderr)
        dur = round(len(data) / MP3_BPS * 1000) if ext == "mp3" else None
        if dur is None:
            dur = marks[-1] + 4000  # m4a: 마지막 문장 시작 + 여유 (브라우저가 실제 길이를 다시 읽음)
        rec = {"id": w["id"], "lines_hash": lh, "spoken": w["spoken"], "sha256": sha, "ext": ext, "bytes": len(data), "dur_ms": dur,
               "marks": marks, "voice": voices["ko"], "provider": a.provider, "r2": uploaded, "uploads": int(uploaded),
               "node": node, "at": catalog.now_iso()}
        catalog.append_jsonl(ledger_path, [rec])
        if vault:
            catalog.append_jsonl(vault.root / "ledger" / node / "audio.jsonl", [rec])
        made += 1
        print(f"  ♪ {w['id']}: {len(w['lines'])}문장{' (구어체)' if w['spoken'] else ''} · {dur/1000:.0f}초 · {len(data)//1024}KB · R2 {'O' if uploaded else 'X'}")
    print(f"[audio] 생성 {made}개 · R2 오디오 사용 {used/1e9:.2f}/{audio_limit/1e9:.1f} GB")


if __name__ == "__main__":
    main()
