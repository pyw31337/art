#!/bin/bash
# 자연스러운 로컬 음성(Chatterbox) + 발음 검사(faster-whisper) 설치 — 맥 1회, 약 5GB (패키지 2GB + 모델 3GB)
#   bash scripts/node/install_voice.sh
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
PY="$HOME/.letsart/venv/bin/python"
[ -x "$PY" ] || { echo "먼저 bash scripts/node/install_launchd.sh home-imac 를 실행하세요"; exit 1; }
cd "$REPO"
"$PY" -m pip install -q "numpy<2" cython setuptools wheel
"$PY" -m pip install -q --no-build-isolation pkuseg==0.0.25     # chatterbox 의존성 (빌드에 numpy 필요)
"$PY" -m pip install -q chatterbox-tts==0.1.4 faster-whisper==1.1.1 soundfile
command -v ffmpeg >/dev/null || echo "· ffmpeg 가 없으면 m4a 로 저장합니다 (mp3 로 저장하려면: brew install ffmpeg)"
echo "모델 내려받기 + 속도 측정 (처음 한 번 3GB 다운로드)..."
"$PY" - <<'PY'
import sys, time
sys.path.insert(0, "scripts"); sys.path.insert(0, "scripts/enrich")
import generate_docent_audio as g
eng = g.Chatterbox({})
t = time.time()
w, sc = eng.sentence("지금 보고 계신 그림은 빈센트 반 고흐의 별이 빛나는 밤입니다.", "ko")
dur = len(w) / eng.sr
print(f"✓ 설치 완료 · 음성 {dur:.1f}초 생성에 {time.time()-t:.1f}초 (실시간의 {(time.time()-t)/dur:.1f}배) · 발음 일치율 {sc:.0%}")
PY
