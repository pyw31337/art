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
  chatterbox  로컬 오픈소스 신경망(Resemble AI, MIT). 가장 사람 같은 말투. 맥 GPU(MPS)에서 실행, 비용 0원.
              발음 실수가 있어 문장마다 음성 인식으로 다시 들어 보고(faster-whisper) 틀리면 다른 시드로 다시 만든다.
              끝내 정확도가 낮은 작품은 Microsoft 음성으로 대신 만든다. 참고 목소리(10초 녹음)를 주면 그 목소리로 말한다.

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
from lib import pronounce  # noqa: E402

# edge/azure 출력: MPEG-2 Layer III 24kHz 48kbps mono (고정 비트레이트 → 바이트 수로 시간을 정확히 계산)
MP3_FORMAT = "audio-24khz-48kbitrate-mono-mp3"
MP3_BPS = 6000
SILENT_FRAME = bytes([0xFF, 0xF3, 0x64, 0xC4]) + bytes(140)  # 24ms 무음 프레임 (같은 규격)
DEFAULT_VOICES = {"edge": {"ko": "ko-KR-SunHiNeural", "en": "en-US-AvaMultilingualNeural"},
                  "azure": {"ko": "ko-KR-SunHiNeural", "en": "en-US-AvaMultilingualNeural"},
                  "macos": {"ko": "Yuna (Premium)", "en": "Ava (Premium)"},
                  "chatterbox": {"ko": "chatterbox-default", "en": "chatterbox-default"}}
VOICE_CFG = ROOT / "config" / "voice.json"


def audio_duration_ms(data: bytes, ext: str) -> int | None:
    if not shutil.which("ffprobe"):
        return None
    with tempfile.NamedTemporaryFile(suffix="." + ext) as f:
        f.write(data); f.flush()
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f.name], capture_output=True, text=True)
    try:
        return round(float(r.stdout.strip()) * 1000)
    except ValueError:
        return None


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
        text = pronounce.normalize(ln["t"]) if ln.get("l", "ko") == "ko" else ln["t"]  # 숫자·외래어를 한글 읽기로
        out += synth_mp3(provider, text, voices.get(ln.get("l", "ko"), voices["ko"]), pr["rate"], pr["pitch"])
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
            text = pronounce.normalize(ln["t"]) if ln.get("l", "ko") == "ko" else ln["t"]
            subprocess.run(["say", "-v", voices.get(ln.get("l", "ko"), voices["ko"]), "-r", str(rate_wpm.get(pr["rate"], 175)),
                            "-o", str(f), "--file-format=WAVE", f"--data-format=LEI16@{sr}", text], check=True)
            with wave.open(str(f)) as w:
                pcm += w.readframes(w.getnframes())
            pcm += bytes(2 * round(sr * dl.default_pause(i, ln, lines) / 1000))
        wav = Path(td) / "all.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(bytes(pcm))
        m4a = Path(td) / "all.m4a"
        subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", "-b", "64000", str(wav), str(m4a)], check=True)
        return m4a.read_bytes(), marks, "m4a"


# ------------------------------------------------------------------ 엔진: Chatterbox (로컬 신경망) + 발음 검사
class LowAccuracy(Exception):
    pass


class Chatterbox:
    def __init__(self, cfg: dict):
        import torch
        if not torch.cuda.is_available():  # CUDA 로 저장된 가중치를 CPU/MPS 에서 읽을 수 있게
            _load = torch.load
            torch.load = lambda *a, **k: _load(*a, **{**k, "map_location": "cpu"})
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        dev = "mps" if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available() else "cpu"
        self.torch = torch
        self.m = ChatterboxMultilingualTTS.from_pretrained(device=dev)
        self.sr = self.m.sr
        ref = cfg.get("ref")
        self.ref = str(Path(ref).expanduser()) if ref else None
        self.ex = float(cfg.get("exaggeration", 0.45))
        self.cfgw = float(cfg.get("cfg_weight", 0.4))
        self.min_ok = float(cfg.get("min_score", 0.88))     # 이 이상이면 바로 채택
        self.floor = float(cfg.get("floor_score", 0.70))    # 최선이 이보다 낮으면 작품 전체를 Microsoft 음성으로
        self.tries = int(cfg.get("tries", 3))
        self.checker = pronounce.Checker(cfg.get("asr_model", "small"))
        print(f"[chatterbox] 장치 {dev} · 참고 목소리 {self.ref or '기본'}")

    def free(self):
        """문장마다 맥 GPU(MPS) 캐시를 비워 메모리 부족(16GB 아이맥)으로 연속 실패하지 않게"""
        import gc
        gc.collect()
        mps = getattr(self.torch, "mps", None)
        if mps is not None and hasattr(mps, "empty_cache"):
            try:
                mps.empty_cache()
            except Exception:  # noqa: BLE001
                pass

    def sentence(self, text: str, lang: str) -> tuple:
        import numpy as np
        import soundfile as sf
        best = (None, -1.0)
        for seed in range(1, self.tries + 1):
            self.torch.manual_seed(seed)
            kw = {"language_id": lang, "exaggeration": self.ex, "cfg_weight": self.cfgw}
            if self.ref:
                kw["audio_prompt_path"] = self.ref
            try:
                w = self.m.generate(text, **kw).squeeze(0).cpu().numpy().astype(np.float32)
            except RuntimeError as e:
                if "out of memory" not in str(e):
                    raise
                self.free()  # 맥 GPU 메모리 부족: 비우고 한 번 더
                w = self.m.generate(text, **kw).squeeze(0).cpu().numpy().astype(np.float32)
            self.free()
            if lang != "ko":
                return w, 1.0
            with tempfile.NamedTemporaryFile(suffix=".wav") as tf:
                sf.write(tf.name, w, self.sr)
                sc = pronounce.score(text, self.checker.heard(tf.name))
            if sc > best[1]:
                best = (w, sc)
            if sc >= self.min_ok:
                break
        return best


def encode_pcm(pcm_float, sr: int) -> tuple[bytes, str]:
    """float PCM → mp3(ffmpeg 가 있으면) 또는 m4a(맥 afconvert)."""
    import numpy as np
    import soundfile as sf
    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "a.wav"
        sf.write(str(wav), np.clip(pcm_float, -1, 1), sr, subtype="PCM_16")
        if shutil.which("ffmpeg"):
            out = Path(td) / "a.mp3"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-ac", "1", "-ar", "24000", "-b:a", "48k", str(out)], check=True)
            return out.read_bytes(), "mp3"
        out = Path(td) / "a.m4a"
        subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", "-b", "64000", str(wav), str(out)], check=True)
        return out.read_bytes(), "m4a"


def build_chatterbox(eng: Chatterbox, lines) -> tuple[bytes, list[int], str, list[float]]:
    import numpy as np
    parts, marks, scores, n = [], [], [], 0
    for i, ln in enumerate(lines):
        marks.append(round(n / eng.sr * 1000))
        lang = "en" if ln.get("l") == "en" else "ko"
        text = pronounce.normalize(ln["t"]) if lang == "ko" else ln["t"]
        w, sc = eng.sentence(text, lang)
        scores.append(round(sc, 3))
        pause = np.zeros(int(eng.sr * dl.default_pause(i, ln, lines) / 1000), dtype=np.float32)
        parts += [w, pause]
        n += len(w) + len(pause)
    ko_scores = [s for s, ln in zip(scores, lines) if ln.get("l") != "en"]
    if ko_scores and (min(ko_scores) < eng.floor or sum(ko_scores) / len(ko_scores) < eng.min_ok - 0.05):
        raise LowAccuracy(f"발음 정확도 낮음 (최저 {min(ko_scores):.2f}, 평균 {sum(ko_scores)/len(ko_scores):.2f})")
    data, ext = encode_pcm(np.concatenate(parts), eng.sr)
    return data, marks, ext, scores


# ------------------------------------------------------------------ 대상
def candidates(spoken: dict, voiced: dict | None = None) -> list[dict]:
    """voiced: {작품ID: 이미 녹음한 대본 해시들}"""
    works = []
    for f in sorted((ROOT / "data/v2/works").glob("*.json")):
        for wid, d in (catalog.load_json(f, {}) or {}).items():
            if d.get("id", wid) != wid:
                continue  # 합쳐진 작품의 옛 주소 — 남은 작품으로 이미 다룬다
            original = d.get("docent") or []
            # 사이트 대본이 이미 구어체면 그대로, 아니면 원문이므로 다듬은 결과를 찾는다
            lines, is_spoken = (original, True) if d.get("spoken") else dl.effective(wid, original, spoken, (voiced or {}).get(wid, ()))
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
    ap.add_argument("--provider", default=os.environ.get("LETSART_TTS", cfg.get("provider", "edge")), choices=["edge", "azure", "macos", "chatterbox"])
    ap.add_argument("--voice", default=os.environ.get("LETSART_TTS_VOICE"))
    ap.add_argument("--vault")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--only", help="이 작품 ID 만 (쉼표로 여러 개)")
    ap.add_argument("--require-upload", action="store_true", help="R2 에 올라간 음성만 기록 (곧 정리할 기기용)")
    ap.add_argument("--max-minutes", type=float, default=0, help="이 시간이 지나면 다음 작품부터는 다음 실행으로 넘김 (0 이면 제한 없음)")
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
    if r2 and not r2.available:
        print("[audio] R2 를 쓸 수 없습니다:", r2.reason)
    if not (r2 and r2.available) and not vault:
        print("[audio] R2 도 외장하드도 없어 건너뜁니다.")
        return
    if a.require_upload and not (r2 and r2.available):
        print("[audio] 이 기기는 서버(R2)에 올라간 결과만 남겨야 하는데 R2 를 쓸 수 없어 건너뜁니다.")
        return

    ledger_path = catalog.node_dir(node) / "audio.jsonl"
    done, used, voiced = set(), 0, {}
    for n in catalog.all_nodes_on_disk():
        for rec in catalog.read_jsonl(catalog.node_dir(n) / "audio.jsonl"):
            if rec.get("r2") or not (r2 and r2.available):
                done.add((rec["id"], rec.get("lines_hash"), rec.get("voice")))
            voiced.setdefault(rec["id"], set()).add(rec.get("lines_hash"))
            if rec.get("r2"):
                used += int(rec.get("bytes") or 0)

    spoken = dl.load_spoken()
    # 여러 노드가 동시에 돌 때 같은 작품을 두 번 만들지 않도록 내 몫(shard)만
    todo = [w for w in candidates(spoken, voiced) if catalog.owns(node, w["id"])]
    if a.only:
        keep = set(a.only.split(","))
        todo = [w for w in todo if w["id"] in keep]
    eng = None
    if a.provider == "chatterbox":
        try:
            eng = Chatterbox(cfg.get("chatterbox") or {})
        except ImportError as e:
            sys.exit(f"Chatterbox 가 설치되어 있지 않습니다 ({e}). bash scripts/node/install_voice.sh 를 실행하세요.")
    made = fails = 0
    import time as _time
    t0 = _time.time()
    for w in todo:
        if made >= a.limit:
            break
        if a.max_minutes and (_time.time() - t0) / 60 > a.max_minutes:
            print(f"[audio] 시간 제한 {a.max_minutes:.0f}분 도달 → 나머지는 다음 실행에서")
            break
        if fails >= 5:
            # 같은 오류가 계속되면(예: 음성 서버가 이 네트워크를 차단) 수천 작품을 헛돌지 않고 멈춘다
            print("[audio] 연속 5번 실패해 이번 실행은 중단합니다 (음성 서버 접속이 막혔을 수 있음).")
            break
        lh = dl.lines_hash(w["lines"])
        # 발음이 불안해 Microsoft 음성으로 대신 만든 작품도 끝난 것이다 (안 그러면 매 회차 같은 작품을 다시 녹음한다)
        ok_voices = {voices["ko"]} | ({DEFAULT_VOICES["edge"]["ko"]} if a.provider == "chatterbox" else set())
        if any((w["id"], lh, v) in done for v in ok_voices):
            continue
        scores, provider_used, voice_used = None, a.provider, voices["ko"]
        try:
            if a.provider == "macos":
                data, marks, ext = build_macos(w["lines"], voices)
            elif a.provider == "chatterbox":
                try:
                    data, marks, ext, scores = build_chatterbox(eng, w["lines"])
                except LowAccuracy as e:
                    # 발음이 끝내 불안하면 이 작품은 Microsoft 음성으로 (정확도 95% 수준)
                    print(f"  ↺ {w['id']}: {e} → Microsoft 음성으로 대신 생성")
                    provider_used, voice_used = "edge", DEFAULT_VOICES["edge"]["ko"]
                    data, marks, ext = build_mp3(w["lines"], "edge", DEFAULT_VOICES["edge"])
            else:
                data, marks, ext = build_mp3(w["lines"], a.provider, voices)
        except ModuleNotFoundError:
            sys.exit("edge-tts 가 없습니다: pip3 install edge-tts")
        except Exception as e:  # noqa: BLE001
            fails += 1
            print(f"  ✗ {w['id']}: {str(e)[:160]}", file=sys.stderr)
            continue
        fails = 0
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
        dur = round(len(data) / MP3_BPS * 1000) if (ext == "mp3" and provider_used in ("edge", "azure")) else None
        if dur is None:
            dur = audio_duration_ms(data, ext) or marks[-1] + 4000
        rec = {"id": w["id"], "lines_hash": lh, "spoken": w["spoken"], "sha256": sha, "ext": ext, "bytes": len(data), "dur_ms": dur,
               "marks": marks, "voice": voice_used, "provider": provider_used, "r2": uploaded, "uploads": int(uploaded),
               "node": node, "at": catalog.now_iso()}
        if scores:
            rec["asr_scores"] = scores  # 문장별 발음 일치율 (음성 인식 기준)
        if a.require_upload and not uploaded:
            print(f"  · {w['id']}: R2 에 올리지 못해 기록하지 않음 (다른 노드가 다시 만든다)")
            continue
        catalog.append_jsonl(ledger_path, [rec])
        if vault:
            catalog.append_jsonl(vault.root / "ledger" / node / "audio.jsonl", [rec])
        made += 1
        print(f"  ♪ {w['id']}: {len(w['lines'])}문장{' (구어체)' if w['spoken'] else ''} · {dur/1000:.0f}초 · {len(data)//1024}KB · R2 {'O' if uploaded else 'X'}")
    print(f"[audio] 생성 {made}개 · R2 오디오 사용 {used/1e9:.2f}/{audio_limit/1e9:.1f} GB")


if __name__ == "__main__":
    main()
