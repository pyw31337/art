#!/usr/bin/env python3
"""
렛츠아트 수집 노드 에이전트 — 회사 맥미니 / 집 아이맥에서 실행

  python3 scripts/node/letsart_node.py status          이 기기 설정과 밀린 작업 확인
  python3 scripts/node/letsart_node.py measure-r2      R2 실제 사용량 측정 (최초 1회, 이후 가끔)
  python3 scripts/node/letsart_node.py retry-missing   실패가 쌓여 빠진 작품을 대기열로 되돌린다 (기본 Met, --apply 로 적용)
  python3 scripts/node/letsart_node.py run             git 동기화 → 신규 작품 발견 → 이미지 저장·업로드 → 음성 도슨트 → git 푸시

한 번의 run 이 하는 일
  1) git pull: 다른 노드와 GitHub Actions 가 남긴 원장을 받는다 (누가 무엇을 이미 처리했는지 공유)
  2) discover: 오픈액세스 미술관에서 신규 작품 메타데이터 수집 → data/catalog/<node>/works.jsonl
  3) materialize: 아직 이미지가 없는 작품을 내려받아 RULE #74 WebP 로 변환 → 외장하드 저장 → R2 업로드
       - 담당: crc32(작품ID) % shards == 내 shard 인 작품 먼저, 여력이 남으면 다른 노드 몫 중
         steal_after_days 일 넘게 밀린 작품을 돕는다
       - 이미지 이름은 SHA-256. 같은 이미지는 외장하드·R2 어디에도 두 번 저장되지 않는다
       - 원본 주소가 계속 안 되는 작품(403·404·죽은 호스트)은 '이미지 없음'으로 기록해 대기열에서 뺀다 — 30일 뒤 다시 시도
       - 일시 장애(연결·시간 초과·5xx·429)는 '포기 횟수'를 올리지 않는다 — 기관이 한 시간 죽었다고 그 기관 작품
         수백 점이 30일 대기열로 빠지지 않게(같은 작품은 6시간 뒤 다시 본다)
       - Met 작품의 원본 주소가 404 면 공식 Open Access API 의 primaryImage·primaryImageSmall 로 다시 찾아 받고,
         그 주소를 data/enrich/met_image_urls/<노드>.jsonl 에 남긴다(사이트 빌드가 죽은 주소 대신 이 주소를 쓴다)
       - 유럽아나(eu_) 작품의 원본 기관이 닫혔으면(404·401·403·봇 차단 HTML·기관 폐쇄) 유럽아나가 보관한
         미리보기(api.europeana.eu/thumbnail, 폭 400px)로 살린다. 원장에 lowres·preview 로 남긴다
         — 일시 장애(회선·시간 초과·5xx)는 원본 화질을 포기하지 않도록 세 번째 시도부터만 보관본을 쓴다
       - 이미지 자리에 PDF 를 주는 기관은 첫 페이지만 렌더링해 쓴다(PyMuPDF 가 있을 때)
       - 연결이 안 되는 원본 호스트는 3시간 기억해, 기관 몇 곳의 장애가 한 회차 몫(300점)을 다 잡아먹지 않게 한다
       - R2 무료 티어 상한(config/r2_budget.json)을 넘으면 외장하드에만 저장하고 사이트는 미술관 CDN 이미지를 쓴다
  4) audio: 음성 도슨트 MP3 생성 (scripts/enrich/generate_docent_audio.py)
  5) git push: 이 노드 폴더(data/catalog/<node>, data/state/<node>)만 커밋 → 다른 노드와 충돌하지 않음

두 대 운영·이관 (config/nodes.json)
  - roles: 노드마다 맡는 작업 (발견·사진·R2 정리는 집 아이맥만 → 같은 일을 두 번 하지 않음)
  - ephemeral: 곧 정리할 기기. R2/GitHub 에 올라간 결과만 완료로 기록하고, 외장하드가 없으면 임시 폴더를 쓰고 지운다
  - 비활성(active: false) 노드는 실행해도 git pull 뒤 바로 멈춘다
  - 로컬 AI(애플 온디바이스 AI·Ollama)가 있으면 도슨트 구어체와 작가 프로필 요약을 다듬는다 (작가·작품 shard 로 나눠서)

  python3 scripts/node/letsart_node.py handoff                 회사 맥미니: 남은 기록을 모두 서버로 올리고 볼트 목록을 남긴다
  python3 scripts/node/letsart_node.py retire office-macmini   회사 맥미니 종료 → 집 아이맥이 전부 맡는다 (어느 기기에서든)
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog, media  # noqa: E402
from lib.r2 import R2  # noqa: E402
from lib.vault import PROBLEMS as VAULT_PROBLEMS, Vault, find_vault, room as vault_room  # noqa: E402

UA = "Mozilla/5.0 LetsArt-Node/2.0 (+https://github.com/pyw31337/art)"
USAGE = catalog.STATE / "r2_usage.json"


def budget_cfg() -> dict:
    return catalog.load_json(catalog.CONFIG / "r2_budget.json", {}) or {}


# ------------------------------------------------------------------ git
def vault_level(root: Path) -> tuple[str, float]:
    """볼트 여유 단계: 'ok' | 'no_originals'(다시 받을 수 있는 원본 사본은 그만 쌓음) | 'stop'(새 이미지도 쓰지 않음)"""
    cfg = catalog.load_json(catalog.CONFIG / "vault_budget.json", {}) or {}
    free = vault_room(root)["usable_gb"]
    if free < float(cfg.get("stop_below_gb", 30)):
        return "stop", free
    return ("no_originals" if free < float(cfg.get("keep_originals_above_gb", 80)) else "ok"), free


def git(*args, check=True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], text=True, capture_output=True, check=check)


def git_heal():
    """정전·강제 종료·재부팅으로 git 이 중간 상태에 멈춰 있으면 풀어 준다 (그대로 두면 이후 모든 pull/push 가 실패한다)."""
    for d in ("rebase-merge", "rebase-apply"):
        if (ROOT / ".git" / d).exists():
            git("rebase", "--abort", check=False)
            print(f"[git] 중단된 rebase({d}) 를 되돌렸습니다")
    lock = ROOT / ".git" / "index.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime > 600:  # 10분 넘은 잠금 = 죽은 프로세스의 흔적
        lock.unlink(missing_ok=True)
        print("[git] 오래된 index.lock 을 지웠습니다")


def git_ahead() -> int:
    """원격에 아직 올라가지 않은 로컬 커밋 수 (원장이 서버에 반영되지 않은 정도)."""
    r = git("rev-list", "--count", "@{u}..HEAD", check=False)
    try:
        return int(r.stdout.strip())
    except ValueError:
        return 0


def git_pull():
    git_heal()
    r = git("pull", "--rebase", "--autostash", check=False)
    print("[git] pull:", (r.stdout or r.stderr).strip().splitlines()[-1:] or "ok")
    if r.returncode != 0:
        git_heal()  # 충돌로 멈췄다면 되돌려 다음 실행이 깨끗하게 시작하도록


def git_push(node: str, message: str):
    """같은 저장소를 쓰는 예약 실행(이미지·구어체 / 음성 전용)이 동시에 git 을 만지지 않게 잠금을 잡고 진행한다."""
    import fcntl
    lock = open(Path.home() / ".letsart" / "git.lock", "a")
    fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        _git_push(node, message)
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def _git_push(node: str, message: str):
    paths = [str(catalog.node_dir(node)), str(catalog.state_dir(node)), str(ROOT / "data/enrich/spoken" / f"{node}.jsonl"),
             str(ROOT / "data/enrich/profile_summaries" / f"{node}.jsonl"),
             str(ROOT / "data/enrich/desc_ko_ai" / f"{node}.jsonl"),
             str(MET_OVERRIDES / f"{node}.jsonl")]  # 영문 해설 AI 번역(이 파일이 빠지면 빌드에 반영되지 않는다)  # 노드별 파일만 → 두 기기가 충돌하지 않음
    if USAGE.exists():
        paths.append(str(USAGE))
    git("add", "--", *[p for p in paths if Path(p).exists()], check=False)
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        print("[git] 커밋할 변경 없음")
        return
    git("commit", "-m", message)
    for attempt in range(4):
        r = git("push", check=False)
        if r.returncode == 0:
            print("[git] push 완료")
            return
        # 다른 노드/CI 가 먼저 푸시함 → 받아서 다시 (노드별 폴더가 달라 충돌 없음)
        git("pull", "--rebase", "--autostash", check=False)
        time.sleep(2 ** attempt)
    print("[git] push 실패 — 다음 실행에서 다시 시도합니다:", r.stderr.strip()[:300], file=sys.stderr)


# ------------------------------------------------------------------ R2 예산
def r2_allowance(cfg: dict) -> tuple[int | None, str]:
    """이번에 더 올려도 되는 바이트. None 이면 업로드 금지(사유 포함)."""
    ahead = git_ahead()
    if ahead >= 3:
        # 원장이 서버에 반영되지 않는 기기가 R2 에만 계속 올리면 '주인 없는 파일'이 쌓이고 예산 계산도 어긋난다
        return None, f"푸시되지 않은 커밋 {ahead}개 — git 이 막혀 있어 원장이 서버에 반영되지 않으므로 R2 업로드를 멈춥니다"
    usage = catalog.load_json(USAGE, None)
    if not usage:
        return None, "R2 사용량을 아직 측정하지 않았습니다 → letsart_node.py measure-r2 를 먼저 실행하세요"
    base = int(usage.get("bytes") or 0)
    since = usage.get("measured_at") or ""
    added = 0
    seen = set()
    for node in catalog.all_nodes_on_disk():
        for name in ("media.jsonl", "audio.jsonl"):
            for rec in catalog.read_jsonl(catalog.node_dir(node) / name):
                if (rec.get("at") or "") <= since:
                    continue
                keys = (("sha256", "bytes"), ("thumb_sha256", "thumb_bytes")) if rec.get("r2") else \
                       (("thumb_sha256", "thumb_bytes"),) if rec.get("thumb_r2") else ()
                for sk, bk in keys:
                    if rec.get(sk) and rec[sk] not in seen:
                        seen.add(rec[sk])
                        added += int(rec.get(bk) or 0)
    # 측정 뒤 재압축(standardize)으로 줄어든 용량은 다시 측정하지 않아도 여유로 친다
    saved = 0
    for node in catalog.all_nodes_on_disk():
        for rec in catalog.read_jsonl(catalog.node_dir(node) / "r2_standardize.jsonl"):
            if rec.get("replaced") and (rec.get("at") or "") > since:
                saved += int(rec.get("old_bytes") or 0) - int(rec.get("new_bytes") or 0)
    base -= saved
    _, month_ops = catalog.r2_bytes_by_ledgers()
    if month_ops >= int(cfg.get("class_a_monthly_limit", 800000)):
        return None, f"이번 달 업로드 횟수 상한 도달 ({month_ops})"
    left = int(cfg.get("storage_limit_bytes", 9_000_000_000)) - base - added
    if left <= 0:
        return None, f"R2 저장 상한 도달 (측정 {base/1e9:.2f}GB + 이후 {added/1e9:.2f}GB)"
    return left, f"R2 여유 {left/1e9:.2f}GB"


# ------------------------------------------------------------------ materialize
_HOST_LOCK = __import__("threading").Lock()
_HOST_LAST: dict[str, float] = {}
_HOST_GAP = {"upload.wikimedia.org": 1.2}  # 위키미디어는 봇 요청 한도가 낮다(429) — 한 번에 하나씩, 1.2초 간격
_HOST_FAILS: dict[str, int] = {}   # 이번 실행에서 호스트별 연속 실패 수
_HOST_DOWN: dict[str, str] = {}    # 이번 실행에서 문을 닫은 호스트 → 남은 작품은 기다리지 않고 바로 건너뛴다
_HOST_DOWN_AFTER = 2               # 같은 호스트가 2번 넘게 연결 자체가 안 되면 죽은 호스트로 본다 (한 회차를 다 잡아먹지 않게)


def _throttle(url: str):
    host = urllib.parse.urlparse(url).netloc
    gap = _HOST_GAP.get(host)
    if not gap:
        return
    with _HOST_LOCK:
        wait = _HOST_LAST.get(host, 0) + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        _HOST_LAST[host] = time.time()


def _note_host_down(host: str, err) -> None:
    """연결 자체가 안 되는 호스트를 이번 실행에서 닫는다 (원본이 죽은 유로피아나 기관 몇 곳이 300점을 다 잡아먹는 일 방지)."""
    n = _HOST_FAILS.get(host, 0) + 1
    _HOST_FAILS[host] = n
    if n >= _HOST_DOWN_AFTER and not _HOST_DOWN.get(host):
        _HOST_DOWN[host] = str(err)[:160]
        print(f"[materialize] 원본 호스트 {host} 연결 실패가 {n}번 — 이번 실행에서는 이 호스트의 남은 작품을 기다리지 않고 건너뜁니다",
              file=sys.stderr)


def _wiki_original(url: str) -> str | None:
    """upload.wikimedia.org 썸네일 주소 → 원본 파일 주소.
    …/thumb/3/30/Diana.jpg/1920px-Diana.jpg 는 원본보다 큰 폭을 요청하면 404 다 → 원본으로 받는다."""
    import re as _re
    m = _re.match(r"https://upload\.wikimedia\.org/wikipedia/([^/]+)/thumb/([0-9a-fA-F])/([0-9a-fA-F]{2})/([^/]+)/", url)
    if not m:
        return None
    return f"https://upload.wikimedia.org/wikipedia/{m.group(1)}/{m.group(2)}/{m.group(3)}/{m.group(4)}"


_AIC_INFO: dict[str, tuple[int, int]] = {}


def _aic_fit(url: str) -> str:
    """AIC IIIF 는 원본 폭보다 큰 크기를 요청하면 403('scales in excess of 100%')이다.
    info.json 의 실제 폭·높이를 읽어 요청 폭을 원본 이하로 줄인다 (809px 그림에 843px 을 요청해 403)."""
    import re as _re
    m = _re.search(r"(https?://[^/]*artic[.]edu/iiif/2/[^/]+)/full/([0-9]+),", url)
    if not m:
        return url
    base, want = m.group(1), int(m.group(2))
    size = _AIC_INFO.get(base)
    if size is None:
        try:
            req = urllib.request.Request(base + "/info.json", headers={
                "User-Agent": "LetsArt-Node/2.0",
                "AIC-User-Agent": "LetsArt-Node (+https://github.com/pyw31337/art)"})
            with urllib.request.urlopen(req, timeout=20) as r:
                info = json.loads(r.read(20000).decode("utf-8", "replace"))
            size = (int(info.get("width") or 0), int(info.get("height") or 0))
        except Exception:  # noqa: BLE001
            size = (0, 0)
        _AIC_INFO[base] = size
    w, _h = size
    if not w:
        return url
    return url.replace(f"/full/{want},", f"/full/{min(want, w)},")


class DownloadError(RuntimeError):
    """이미지 한 장을 받지 못했다. '주소가 확실히 없다(영구)'와 '지금 안 된다(일시)'를 나눈다."""
    permanent = False


class PermanentDownload(DownloadError):
    """주소·기관이 확실히 닫혔다 (404·410·401·403·400, 봇 차단 HTML) — 다시 시도해도 같다.

    이런 실패만 '포기 횟수'로 세어 3회 뒤 대기열에서 뺀다. 영구 실패는 세 번 기다릴 이유가 없다.
    """
    permanent = True


class TransientDownload(DownloadError):
    """연결 실패·시간 초과·5xx·429 — 회선·기관 쪽 장애다. 작품 주소의 문제가 아니므로
    포기 횟수를 올리지 않는다(기관이 한 시간 죽었다고 그 기관 작품 수백 점이 30일 대기열로 빠지면 안 된다).
    """
    permanent = False


def looks_like_image(data: bytes) -> bool:
    """받은 바이트가 실제 이미지 파일인지 — 봇 차단 HTML(200)을 이미지로 착각해 저장하지 않게."""
    if not data:
        return False
    return (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"
            or data[:6] in (b"GIF87a", b"GIF89a") or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
            or data[:4] in (b"II*\x00", b"MM\x00*", b"\x00\x00\x01\x00")  # TIFF · ICO(아들립 'icoon.ico' 는 실제 이미지)
            or data[:12] == b"\x00\x00\x00\x0cjP  \r\n\x87\n" or data[:2] == b"BM")


def pdf_first_page_png(data: bytes, max_edge: int = 1920) -> bytes | None:
    """이미지 자리에 PDF 를 주는 기관이 있다(핀란드 yksa — 책·문서를 PDF 로 내려 준다).
    첫 페이지만 그림으로 그려 쓴다. 렌더러(PyMuPDF)가 없는 기기에서는 None — 부르는 쪽이 원래대로 실패 처리한다."""
    if data[:5] != b"%PDF-":
        return None
    try:
        try:
            import pymupdf as _fitz  # 최신 이름
        except ImportError:
            import fitz as _fitz      # 예전 이름
        import io
        with _fitz.open(stream=data, filetype="pdf") as doc:
            if doc.page_count < 1:
                return None
            page = doc.load_page(0)
            rect = page.rect
            scale = min(3.0, max(1.0, max_edge / max(rect.width, rect.height, 1)))
            pix = page.get_pixmap(matrix=_fitz.Matrix(scale, scale), alpha=False)
            return pix.tobytes("png")
    except Exception:  # noqa: BLE001  (렌더러 없음·PDF 손상 — 이미지가 아닌 응답으로 처리)
        return None


def fetch(url: str) -> bytes:
    import re as _re
    import socket
    # 원본 주소에 공백이 그대로 들어 있는 경우가 있다(메트로폴리탄 'SF 11.126.2.jpg') → urllib 은 InvalidURL 로 거부한다
    url = urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%~")
    # 시카고 미술관(AIC) IIIF 는 원본보다 큰 폭을 요청하면 403 — 원본 폭을 읽어 그 이하로 요청한다
    url = _aic_fit(url)
    host = urllib.parse.urlparse(url).netloc
    if _HOST_DOWN.get(host):
        err = TransientDownload(f"다운로드 건너뜀 {url}: 원본 호스트 {host} 가 이번 실행에서 응답하지 않아 더 기다리지 않습니다")
        err.host_down = True  # 이번·지난 회차에 이미 닫힌 호스트 — 부르는 쪽이 보관본으로 갈지 정한다
        raise err
    headers = {"User-Agent": UA}
    if "artic.edu" in url:
        # AIC 는 User-Agent 에 주소(+https://…)가 든 요청을 403 으로 막는다 → 권장 헤더 AIC-User-Agent 로 출처를 밝힌다
        headers = {"User-Agent": "LetsArt-Node/2.0", "AIC-User-Agent": "LetsArt-Node (+https://github.com/pyw31337/art)"}
    req = urllib.request.Request(url, headers=headers)
    alt = _wiki_original(url)   # 썸네일 주소가 404 면 원본 파일 주소로 한 번 더 시도
    tried_alt = False
    last = None
    permanent = False  # 이 주소 자체가 없다고 확인됐는가 (401·403·404·410·400·이미지 아닌 응답)
    for i in range(3):
        try:
            _throttle(url)
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
                ctype = (r.headers.get("Content-Type") or "").split(";")[0]
            if not looks_like_image(data):
                png = pdf_first_page_png(data)   # 이미지 자리에 PDF 를 주는 기관(첫 페이지만 그림으로)
                if png:
                    return png
                # 200 이어도 HTML(봇 차단·오류·로그인 안내)이면 이미지가 아니다 → 주소가 쓸 수 없다
                raise PermanentDownload(f"이미지가 아닌 응답 {url}: {ctype or 'Content-Type 없음'} {len(data)}B")
            _HOST_FAILS[host] = 0
            return data
        except PermanentDownload:
            raise
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429:  # 요청이 너무 많다 — 서버가 알려 준 시간(없으면 30초×횟수)만큼 쉰다
                try:
                    wait = min(120, int(e.headers.get("Retry-After") or 30 * (i + 1)))
                except ValueError:
                    wait = 30 * (i + 1)
                time.sleep(wait)
            elif e.code >= 500:  # 서버 쪽 일시 장애 — 한 번 더
                time.sleep(2 * (i + 1))
            elif alt and not tried_alt:
                tried_alt = True
                url, alt = alt, None
                host = urllib.parse.urlparse(url).netloc
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                continue
            else:
                permanent = True
                break  # 400·401·403·404·410: 이 주소는 없다. 다시 시도해도 같다 (주소 하나하나의 문제는 '이미지 없음' 기록으로 정리)
        except (TimeoutError, socket.timeout) as e:
            last = e
            _note_host_down(host, e)  # 연결이 안 되면 재시도해도 같다 — 호스트 상태만 기록하고 바로 포기
            break
        except urllib.error.URLError as e:
            last = e
            _note_host_down(host, e)
            reason = getattr(e, "reason", None)
            if isinstance(reason, (TimeoutError, ConnectionError, socket.gaierror)):
                break  # 연결 자체가 안 된다(응답 없음·DNS·연결 거부) — 재시도해도 같다
            time.sleep(2 * (i + 1))
        except Exception as e:  # noqa: BLE001
            last = e
            _note_host_down(host, e)
            time.sleep(2 * (i + 1))
    cls = PermanentDownload if permanent else TransientDownload
    raise cls(f"다운로드 실패 {url}: {last}")


# ------------------------------------------------------------------ Met 원본 주소 재해석
# 메트로폴리탄은 같은 작품의 이미지 파일 이름을 바꿔 두는 일이 있다
# (예: 예전 기록 DP-46661-001.jpg → 지금 API DT536.jpg, 예전 파일은 CDN 에서 404).
# 그래서 met_ 작품의 내려받기가 실패하면 공식 Open Access API 로 원본 주소를 다시 찾아 한 번 더 받는다.
# 재해석한 주소는 data/enrich/met_image_urls/<노드>.jsonl 에 남겨 (① 다음 회차가 404 를 다시 밟지 않고
# ② 사이트가 미술관 CDN 주소로 원화를 보여 줄 때 죽은 주소를 쓰지 않도록) 빌드가 함께 읽는다.
MET_API = "https://collectionapi.metmuseum.org/public/collection/v1/objects"
MET_OVERRIDES = ROOT / "data/enrich/met_image_urls"
_MET_LOCK = __import__("threading").Lock()
_MET_GAP = 0.25            # API 요청 사이 간격(초) — Met 권장 80 req/s 보다 훨씬 낮게
_MET_LAST = [0.0]
_MET_CACHE: dict = {}      # 이번 실행에서 조회한 작품 정보 (objectID → dict|None)
_MET_BLOCKS = [0]          # 이번 실행의 403·429 횟수
_MET_BLOCKED = [False]     # 한 번 막히면 이번 실행에서는 더 두드리지 않는다
_MET_FIXED: list = []      # 재해석에 성공한 작품 (materialize 가 원장에 남긴다)


class MetApiBlocked(RuntimeError):
    """이번 실행에서 Met API 가 요청을 막고 있다(403·429) — 다음 회차에 다시 본다."""


class MetNoImage(RuntimeError):
    """Met API 가 공개 이미지가 없다고 답했다 — 세 번 기다리지 않고 바로 대기열에서 뺀다."""


def _met_object_id(work_id: str) -> int | None:
    import re as _re
    m = _re.fullmatch(r"met_(\d+)", work_id or "")
    return int(m.group(1)) if m else None


def met_api_object(oid: int, timeout: int = 20):
    """Met Open Access API /objects/<id> — 이번 실행 안에서는 한 번만 부르고, 요청 사이에 간격을 둔다.
    404 면 None(그런 작품이 없음), 403·429 가 잇따르면 MetApiBlocked."""
    if oid in _MET_CACHE:
        return _MET_CACHE[oid]
    if _MET_BLOCKED[0]:
        raise MetApiBlocked("이번 실행에서 Met API 가 요청을 막아 더 조회하지 않습니다")
    url = f"{MET_API}/{oid}"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    last = None
    for i in range(3):
        with _MET_LOCK:  # 워커 스레드 4개가 동시에 두드리지 않게 (Met 은 짧은 폭주에 403 을 준다)
            wait = _MET_LAST[0] + _MET_GAP - time.time()
            if wait > 0:
                time.sleep(wait)
            _MET_LAST[0] = time.time()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read(4_000_000).decode("utf-8", "replace"))
            _MET_CACHE[oid] = data
            return data
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 404:  # 작품 자체가 없다(삭제·비공개)
                _MET_CACHE[oid] = None
                return None
            if e.code in (403, 429):  # 차단·요청 과다 — 크게 쉬고, 두 번이면 이번 실행은 접는다
                _MET_BLOCKS[0] += 1
                time.sleep(min(60, 10 * (i + 1)))
                if _MET_BLOCKS[0] >= 2:
                    _MET_BLOCKED[0] = True
                    raise MetApiBlocked(f"Met API 차단({e.code}) — 이번 실행에서는 조회를 멈춥니다") from e
            elif e.code >= 500:
                time.sleep(2 * (i + 1))
            else:
                break
        except Exception as e:  # noqa: BLE001  (타임아웃·연결 실패)
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"Met API 조회 실패 {url}: {last}")


def met_image_candidates(work_id: str, tried: str) -> tuple[list[str], str, dict]:
    """실패한 Met 이미지 주소를 공식 API 의 primaryImage · primaryImageSmall 로 다시 찾는다.
    돌려주는 값: (시도할 주소들, 포기 사유, API 작품 정보) — 사유가 'no_image' 로 시작하면 다시 시도해도 같다."""
    oid = _met_object_id(work_id)
    if oid is None:
        return [], "", {}
    try:
        o = met_api_object(oid)
    except MetApiBlocked:
        return [], "blocked", {}  # API 가 막혀 판단하지 못함 → 보통 실패로 기록하고 다음 회차에 다시
    if not o:
        return [], "no_image: Met API 에 없는 작품", {}
    if not o.get("isPublicDomain"):
        return [], "no_image: 퍼블릭 도메인 아님", {}
    tried = (tried or "").strip()
    out: list[str] = []
    for u in (o.get("primaryImage"), o.get("primaryImageSmall")):
        if u and u.strip() != tried and u not in out:
            out.append(u.strip())
    if not out:
        return [], "no_image: API 도 같은 주소만 안내(CDN 에서 파일이 사라짐)", o
    return out, "", o


def met_url_overrides() -> dict[str, dict]:
    """노드들이 남긴 재해석 주소 — 같은 작품은 마지막 줄이 이긴다."""
    out: dict[str, dict] = {}
    try:
        files = sorted(MET_OVERRIDES.glob("*.jsonl"))
    except OSError:
        return out
    for f in files:
        for rec in catalog.read_jsonl(f):
            if rec.get("id") and rec.get("url"):
                out[rec["id"]] = rec
    return out


def download_with_met_fallback(work_id: str, url: str) -> tuple[bytes, str]:
    """① 기록된 주소로 받고, ② met_ 작품이면 API 로 원본 주소를 다시 찾아 한 번 더 받는다.
    돌려주는 값: (이미지 바이트, 실제로 받아 온 주소). 둘 다 안 되면 첫 실패를 그대로 올린다.
    """
    try:
        return fetch(url), url
    except MetNoImage:
        raise
    except RuntimeError as first:
        if _met_object_id(work_id) is None:
            # Met 이 아닌 기관 — 여기서 판단하지 않는다(404 를 'Met API 후보까지 404'로 오해해
            # 다른 미술관 작품을 곧바로 30일 대기열로 빼는 일이 있었다). 부르는 쪽(download_for_work)이 처리한다.
            raise
        # 주소 자체가 없다는 답(404·410)일 때만 '이미지 없음'으로 단정한다 — 연결 실패는 일시 장애일 수 있다
        gone = "HTTP Error 404" in str(first) or "HTTP Error 410" in str(first)
        cands, why, obj = met_image_candidates(work_id, url)
        if why == "blocked":
            raise first
        if why.startswith("no_image"):
            if gone:
                raise MetNoImage(f"{first} · {why}") from first
            raise first
        for cand in cands:
            try:
                data = fetch(cand)
            except MetNoImage:
                raise
            except RuntimeError as ce:
                if not ("HTTP Error 404" in str(ce) or "HTTP Error 410" in str(ce)):
                    gone = False  # 후보 주소가 일시 장애로 실패했다 — '이미지 없음'으로 단정하지 않는다
                continue
            with _MET_LOCK:
                _MET_FIXED.append({"id": work_id, "url": cand, "thumb": obj.get("primaryImageSmall") or "",
                                   "prev": url, "api_at": catalog.now_iso()})
            return data, cand
        if gone:
            # Met API 가 안내한 주소(primaryImage·primaryImageSmall)까지 모두 404 — 파일이 정말 없다
            raise MetNoImage(f"{first} · Met API 후보 주소 {len(cands)}개도 404(CDN 에서 사라짐)") from first
        raise first


def _url_host(url: str) -> str:
    return urllib.parse.urlparse(urllib.parse.quote(url or "", safe=":/?#[]@!$&'()*+,;=%~")).netloc


# ------------------------------------------------------------------ 유럽아나 보관 미리보기
# 유럽아나는 작품마다 '기관의 원본 주소'를 알려 주지만, 그 기관 사이트가 개편·폐쇄되거나
# 해외 IP·봇 차단(Anubis·Cloudflare)·토큰 요구로 문을 닫으면 원본을 받을 수 없다.
# 유럽아나는 수집 당시의 미리보기를 자기 썸네일 서버에 보관하므로(폭 400px), 원본이 닫힌 작품도
# 이 보관본으로 살릴 수 있다. 해상도가 낮으므로 원장에 lowres 로 남겨 화면이 원본처럼 크게 쓰지 않게 한다.
EU_PREVIEW_API = "https://api.europeana.eu/thumbnail/v2/url.json"
EU_PREVIEW_EDGE = 400          # 보관본의 긴 변(px) — 디스플레이용이 아니라 '볼 수 있게' 하는 값
_EU_LOCK = __import__("threading").Lock()
_EU_LAST = [0.0]
_EU_GAP = 0.4                  # 유럽아나 썸네일 서버 요청 사이 간격(초)


def eu_preview_url(url: str, thumb_url: str | None) -> str:
    """유럽아나가 보관한 미리보기 주소. 카탈로그에 저장된 썸네일 주소를 그대로 쓰고,
    없으면 원본 주소를 두 번 인코딩해 만든다(유럽아나 썸네일 API 규칙: uri 값이 한 번 더 인코딩된 형태)."""
    if thumb_url and thumb_url.startswith(EU_PREVIEW_API):
        return thumb_url
    inner = urllib.parse.quote(urllib.parse.quote(url or "", safe=""), safe="")
    return f"{EU_PREVIEW_API}?uri={inner}&type=IMAGE"


def fetch_eu_preview(preview_url: str) -> bytes:
    """유럽아나 보관 미리보기를 받는다 (원본 기관이 닫혀도 유럽아나 서버가 들고 있다).
    여러 스레드가 동시에 두드리면 429 가 오므로 서버가 알려 준 만큼 쉬고 세 번까지 시도한다(429 는 일시 장애로 남긴다)."""
    if not preview_url:
        raise PermanentDownload("유럽아나 보관 미리보기 주소가 없습니다")
    last = None
    for i in range(3):
        with _EU_LOCK:
            wait = _EU_LAST[0] + _EU_GAP - time.time()
            if wait > 0:
                time.sleep(wait)
            _EU_LAST[0] = time.time()
        try:
            req = urllib.request.Request(preview_url, headers={"User-Agent": UA, "Accept": "image/*"})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
                ctype = (r.headers.get("Content-Type") or "").split(";")[0]
            if not looks_like_image(data):
                raise PermanentDownload(f"유럽아나 보관 미리보기가 이미지가 아님({ctype or '형식 없음'})")
            return data
        except PermanentDownload:
            raise
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (404, 410):
                break  # 유럽아나도 이 주소의 보관본이 없다
            if e.code == 429:
                try:
                    wait = min(60, int(e.headers.get("Retry-After") or 5 * (i + 1)))
                except ValueError:
                    wait = 5 * (i + 1)
                time.sleep(wait)
            else:
                time.sleep(3 * (i + 1))
        except Exception as e:  # noqa: BLE001  (연결·시간 초과)
            last = e
            time.sleep(2 * (i + 1))
    raise TransientDownload(f"유럽아나 보관 미리보기도 받지 못했습니다 {preview_url[:120]}: {last}")


def download_for_work(work_id: str, url: str, rec: dict, tries: int = 0, host_dead: bool = False) -> tuple[bytes, str, dict]:
    """이 작품의 이미지를 받는다: ① 기록된 주소 ② 기관별 대체 경로(Met API 재해석)
    ③ 유럽아나(eu_)이면 보관 미리보기. 돌려주는 값: (이미지 바이트, 실제로 받은 주소, 원장에 남길 표시).

    보관 미리보기는 '원본이 영구히 불가'일 때만 쓴다 — 일시 장애(회선·기관 다운)이면 다음 회차에
    고화질 원본을 다시 시도할 수 있게 그대로 실패로 남긴다. 단 ①세 번째 시도이거나 ②지난 회차에도
    같은 호스트가 응답하지 않았으면(host_dead) 호스트가 닫힌 것으로 보고 보관본으로 살린다.
    """
    try:
        data, used = download_with_met_fallback(work_id, url)
        return data, used, {}
    except MetNoImage:
        raise
    except Exception as first:  # noqa: BLE001
        if not work_id.startswith("eu_"):
            raise
        permanent = getattr(first, "permanent", False) or isinstance(first, MetNoImage)
        host_closed = host_dead or getattr(first, "host_down", False)
        if not (permanent or (host_closed and tries >= 1) or host_dead or tries >= 2):
            raise  # 일시 장애 — 원본이 돌아올 수 있으니 보관본으로 대신하지 않는다
        preview = eu_preview_url(rec.get("remote_image_url") or url, rec.get("remote_thumb_url"))
        try:
            data = fetch_eu_preview(preview)
        except Exception as e:  # noqa: BLE001
            if isinstance(first, TransientDownload) and not permanent:
                raise first from e
            raise PermanentDownload(f"{first} · 유럽아나 보관 미리보기도 실패: {e}") from first
        return data, preview, {"lowres": True, "preview": True, "preview_edge": EU_PREVIEW_EDGE,
                                "preview_url": preview[:300], "origin_url": (rec.get("remote_image_url") or "")[:300]}


def _down_hosts(node: str) -> dict:
    """3시간 안에 응답이 없던 원본 호스트 → 남은 작품은 이번·다음 회차에서 건너뛰고 다른 작품을 처리한다."""
    raw = catalog.load_json(catalog.state_dir(node) / "host_down.json", {}) or {}
    now = datetime.now(timezone.utc).isoformat()
    return {h: v for h, v in raw.items() if (v.get("until") or "") > now}


def plan_queue(node: str, cat: dict, done: dict, missing: dict | None = None) -> tuple[list[str], int, int]:
    cfg = catalog.nodes_config()
    shards = int(cfg.get("shards", 1))
    me = (cfg.get("nodes") or {}).get(node, {})
    if me and me.get("active") is False:
        print(f"[materialize] {node} 는 config/nodes.json 에서 일시 중지(active: false) 상태라 이미지 처리를 하지 않습니다.")
        return [], 0, 0
    # 원본 주소가 죽어 여러 번 실패한 작품은 대기열에서 뺀다 (30일 지난 기록은 아래 materialize 가 풀어 다시 시도)
    if missing is None:
        missing = catalog.load_json(catalog.state_dir(node) / "image_missing.json", {}) or {}
    if missing:
        print(f"[materialize] 원본 이미지가 없어진 {len(missing):,}점은 대기열에서 빼고 남은 작품을 처리합니다")
    down = _down_hosts(node)
    if down:
        print(f"[materialize] 최근 3시간 안에 응답이 없던 원본 호스트 {len(down)}곳({', '.join(sorted(down)[:4])}…)의 작품은 이번에 건너뜁니다")
    my_shard = me.get("shard")
    steal_cut = (datetime.now(timezone.utc) - timedelta(days=int(cfg.get("steal_after_days", 2)))).isoformat()
    own, steal = [], []
    for wid, rec in cat.items():
        if wid in done or wid in missing or not rec.get("remote_image_url"):
            continue
        if down and _url_host(rec["remote_image_url"]) in down:
            continue
        if my_shard is None or catalog.shard_of(wid, shards) == my_shard:
            own.append(wid)
        elif (rec.get("harvested_at") or "") < steal_cut:
            steal.append(wid)
    # 도와주는 작업은 상대 노드 대기열의 끝에서부터 → 상대 노드(앞에서부터 처리)와 같은 작품을 동시에 잡을 확률을 줄인다
    steal.reverse()
    return own + steal, len(own), len(steal)


def keep_original(vault: Vault, wid: str, raw: bytes, lowres: bool = False):
    """미술관에서 받은 원본을 볼트 originals/sources 에 그대로 보관한다 (편의 기능 — 실패해도 작품 처리는 계속)."""
    ext = "webp" if media.is_webp(raw) else ("png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "jpg")
    # 보관 미리보기는 원화 자리에 두지 않는다
    dst = vault.root / "originals" / "sources" / (f"{wid}.preview.{ext}" if lowres else f"{wid}.{ext}")
    if dst.exists():
        return
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(f".{wid}.{ext}.part")
        tmp.write_bytes(raw)
        tmp.replace(dst)
    except OSError as e:
        print(f"  ! 원화 보관 실패 {wid} ({type(e).__name__}: {e}) — 표시용 이미지는 그대로 저장", file=sys.stderr)


def encode_display(raw: bytes, cfg: dict) -> tuple[bytes, bytes, int, int]:
    """원본 바이트 → (표시용 WebP, 썸네일 WebP, 폭, 높이)"""
    import io

    from PIL import Image
    edge = int(cfg.get("display_max_edge", 1920))
    disp, w, h = media.to_webp(raw, edge, int(cfg.get("display_quality", 70)))
    if media.is_webp(raw):
        ow, oh = Image.open(io.BytesIO(raw)).size
        if max(ow, oh) <= edge and len(raw) <= len(disp):
            disp, w, h = raw, ow, oh
    thumb, _, _ = media.to_webp(disp, int(cfg.get("thumb_max_edge", 480)), int(cfg.get("thumb_quality", 70)))
    return disp, thumb, w, h


def materialize(node: str, vault: Vault | None, limit: int, upload: bool, ephemeral: bool = False,
                only: list[str] | None = None, source: str | None = None) -> dict:
    cfg = budget_cfg()
    cat = catalog.load_catalog()
    done = catalog.load_media()
    fail_path = catalog.state_dir(node) / "materialize_failed.json"
    miss_path = catalog.state_dir(node) / "image_missing.json"
    cnt_path = catalog.state_dir(node) / "materialize_fail_count.json"
    down_before = _down_hosts(node)  # 지난 회차(3시간 기억)에도 응답이 없던 호스트 → 이번에도 막하면 닫힌 것으로 본다
    missing = catalog.load_json(miss_path, {}) or {}
    counts = catalog.load_json(cnt_path, {}) or {}
    cut30 = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    released = {k: v for k, v in missing.items() if (v.get("at") or "") >= cut30}
    if len(released) != len(missing):  # 오래 포기한 작품은 미술관이 고쳤을 수 있으니 다시 시도한다
        print(f"[materialize] 30일 지난 '원본 없음' 기록 {len(missing) - len(released):,}점을 풀어 다시 시도합니다")
        missing = released
    queue, n_own, n_steal = plan_queue(node, cat, done, missing)
    if source:  # 한 수집처만 집중해서 처리(예: 유럽아나 eu_ 복구 회차)
        before = len(queue)
        queue = [w for w in queue if w.startswith(f"{source}_")]
        print(f"[materialize] {source}_ 작품만 처리합니다 — 대기 {before}점 중 {len(queue)}점")
    failed = catalog.load_json(fail_path, {}) or {}
    cut = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat()
    failed = {k: v for k, v in failed.items() if v > cut}  # 6시간 지난 실패 기록은 지운다
    if failed:
        before = len(queue)
        queue = [w for w in queue if w not in failed]
        print(f"[materialize] 최근 6시간 안에 실패한 {before - len(queue)}점은 이번에 건너뜁니다(같은 실패를 반복하지 않게)")
    if down_before:
        # 닫힌 호스트라 대기열·쿨다운에서 빠진 작품 중 이미 한 번 실패한 것 — 다시 20초씩 기다리지 않고
        # 보관 미리보기로 살린다(지난·이번 회차에 호스트가 응답 없음 = 일시 장애가 아니라 기관이 닫힌 것으로 본다)
        dead = [wid for wid, rec in cat.items()
                if wid not in done and wid not in missing and rec.get("remote_image_url")
                and _url_host(rec["remote_image_url"]) in down_before
                and int((counts.get(wid) or {}).get("tries") or 0) >= 1
                and (not source or wid.startswith(f"{source}_"))]
        if dead:
            dead_set = set(dead)
            queue = dead + [w for w in queue if w not in dead_set]
            print(f"[materialize] 닫힌 원본 호스트의 작품 {len(dead)}점은 보관 미리보기로 먼저 처리합니다")
    print(f"[materialize] 대기 {len(queue)}점 (내 담당 {n_own}, 다른 노드 밀린 작업 {n_steal}) → 이번 실행 최대 {limit}점")
    if not vault:
        print("[materialize] 외장하드 볼트를 찾지 못해 건너뜁니다 (LETSART_VAULT_ROOT 또는 ~/.letsart_vault_path 확인)")
        return {"processed": 0}
    level, free = ("ok", 0) if ephemeral else vault_level(vault.root)
    if level == "stop":
        print(f"[materialize] 저장 공간이 {free}GB 뿐이라 새 이미지를 받지 않습니다 (config/vault_budget.json) — 공간이 생기면 이어서 합니다")
        return {"processed": 0, "vault_level": level}
    if level == "no_originals":
        print(f"[materialize] 저장 공간 {free}GB — 미술관에서 다시 받을 수 있는 원본 사본은 쌓지 않고 표시용 이미지만 저장합니다")
    swept = vault.sweep_tmp()  # 중단된 회차가 남긴 .part — 남은 이름이 다음 rename 을 막기도 한다
    if swept:
        print(f"[materialize] 이전 실행이 남긴 임시 파일 {swept}개를 정리했습니다")

    r2 = R2() if upload else None
    allowance, why = r2_allowance(cfg) if (r2 and r2.available) else (None, r2.reason if r2 else "업로드 끔 (--no-upload)")
    print(f"[materialize] R2: {why}")
    max_up = int(cfg.get("max_uploads_per_run", 400))
    prefix = cfg.get("key_prefix", "att/v1/blobs/")
    cdn_sources = set(cfg.get("cdn_sources") or [])  # 원화는 미술관 CDN 으로 보여주는 기관 (R2 에는 썸네일만)

    def on_cdn(wid):
        return (cat[wid].get("museum_id") or wid.split("_")[0]) in cdn_sources

    ledger = catalog.node_dir(node) / "media.jsonl"
    vault_ledger = vault.root / "ledger" / node / "media.jsonl"
    stats = {"processed": 0, "uploaded": 0, "vault_only": 0, "failed": 0, "vault_level": level}
    rows = []
    met_over = met_url_overrides()
    if met_over:
        print(f"[materialize] Met 재해석 주소 {len(met_over):,}점을 먼저 씁니다 (죽은 주소 회피)")

    # 같은 볼트에 이미 있는 원화(예전 v1 수집기·코덱스 하베스터가 받아 둔 RULE #74 WebP)는 다시 내려받지 않는다
    reuse = {}
    for lf in (vault.root / "ledger").glob("*/media.jsonl"):
        for r in catalog.read_jsonl(lf):
            k = r.get("id") or r.get("work_id")
            if k and r.get("sha256"):
                reuse.setdefault(k, r["sha256"])
    if reuse:
        print(f"[materialize] 볼트에 이미 있는 원화 {len(reuse):,}점은 내려받지 않고 재사용")

    def prepare(wid):
        rec = cat[wid]
        raw = None
        marks: dict = {}
        legacy = rec.get("vault_blob_sha256") or reuse.get(wid)
        if legacy and vault.has(legacy):
            raw = vault.blob(legacy).read_bytes()  # 이미 볼트에 있는 원화 재사용 (다운로드 0)
        else:
            legacy = None
        if raw is None:
            # 예전에 다시 찾아 둔 주소가 있으면 그것부터 (죽은 주소를 다시 밟지 않는다)
            src_url = (met_over.get(wid) or {}).get("url") or rec["remote_image_url"]
            # Met API 재해석 → (유럽아나) 보관 미리보기. tries 는 지금까지 실패한 횟수
            raw, src_url, marks = download_for_work(wid, src_url, rec,
                                                    tries=int((counts.get(wid) or {}).get("tries") or 0),
                                                    host_dead=_url_host(rec["remote_image_url"]) in down_before)
            if level == "ok":
                keep_original(vault, wid, raw, bool(marks.get("lowres")))
        disp, thumb, w, h = encode_display(raw, cfg)
        return wid, disp, thumb, w, h, marks

    if ephemeral and not (allowance and allowance > 0):
        # 곧 지울 기기: R2 에 못 올리면 이 기기 외장하드에만 남게 되므로 처리하지 않는다 (집 아이맥이 맡는다)
        print("[materialize] 임시 노드인데 R2 에 올릴 여유가 없어 건너뜁니다 → 이 몫은 집 아이맥이 나중에 처리")
        return stats
    if ephemeral and cdn_sources:
        queue = [wid for wid in queue if not on_cdn(wid)]  # CDN 기관 작품은 원화 보관을 위해 집 아이맥이 맡는다
    if cdn_sources:
        n_cdn = sum(1 for wid in queue[:limit] if on_cdn(wid))
        print(f"[materialize] 미술관 CDN 기관({', '.join(sorted(cdn_sources))}) {n_cdn}점은 원화를 R2 에 올리지 않고 썸네일만 (원화는 외장하드)")
    batch = [w for w in (only or []) if w in cat and w not in done] if only else queue[:limit]
    if only:
        skipped = [w for w in only if w not in batch]
        print(f"[materialize] 지정한 작품만 처리: {', '.join(batch) or '없음'} (대기열 건너뜀)"
              + (f" · 이미 처리됨/없음: {', '.join(skipped)}" if skipped else ""))
    _MET_FIXED.clear()
    with ThreadPoolExecutor(4) as ex:
        futures = {wid: ex.submit(prepare, wid) for wid in batch}
        for wid in batch:
            try:
                _, disp, thumb, w, h, marks = futures[wid].result()
            except Exception as e:  # noqa: BLE001
                stats["failed"] += 1
                failed[wid] = catalog.now_iso()
                why = str(e)[:200]
                hard = isinstance(e, MetNoImage)  # Met 이 공개 이미지가 없다고 답함 → 세 번 기다리지 않는다
                # 일시 장애(연결·시간 초과·5xx·호스트 다운)는 주소의 문제가 아니다 → 포기 횟수를 올리지 않고 6시간 뒤 다시
                transient = isinstance(e, TransientDownload) and not hard
                cur = counts.get(wid) or {}
                old_n = int(cur.get("n") or 0)
                tries = int(cur.get("tries") or 0) + 1
                if transient:
                    stats["deferred"] = stats.get("deferred", 0) + 1
                    counts[wid] = {"n": old_n, "tries": tries, "at": catalog.now_iso(), "why": why}
                    print(f"  · {wid}: 일시 장애로 보류(포기 횟수 그대로 {old_n}): {why[:120]}", file=sys.stderr)
                    continue
                n = 3 if hard else old_n + 1
                counts[wid] = {"n": n, "tries": tries, "at": catalog.now_iso(), "why": why}
                if n >= 3:  # 서로 다른 회차에서 세 번 다 영구 실패면 원본이 없어진 것으로 보고 대기열에서 뺀다
                    missing[wid] = {"url": (cat[wid].get("remote_image_url") or "")[:300], "why": why,
                                    "at": catalog.now_iso(), "n": n}
                    counts.pop(wid, None)
                    failed.pop(wid, None)
                    stats["gave_up"] = stats.get("gave_up", 0) + 1
                print(f"  ✗ {wid}: {e}", file=sys.stderr)
                continue
            sha, tsha = media.sha256(disp), media.sha256(thumb)
            try:
                vault.write(sha, disp)
                vault.write(tsha, thumb, "thumbs")
            except OSError as e:
                # 외장하드가 이름을 거부하는 점(EILSEQ 92 등) 하나가 회차 전체를 멈추지 않게 — 실패로 기록하고 계속한다
                stats["failed"] += 1
                why = f"볼트 저장 실패: {e}"[:200]
                failed[wid] = catalog.now_iso()
                n = int((counts.get(wid) or {}).get("n") or 0) + 1
                counts[wid] = {"n": n, "tries": int((counts.get(wid) or {}).get("tries") or 0) + 1,
                               "at": catalog.now_iso(), "why": why}
                if n >= 3:
                    missing[wid] = {"url": (cat[wid].get("remote_image_url") or "")[:300], "why": why,
                                    "at": catalog.now_iso(), "n": n}
                    counts.pop(wid, None)
                    failed.pop(wid, None)
                    stats["gave_up"] = stats.get("gave_up", 0) + 1
                print(f"  ✗ {wid}: {why}", file=sys.stderr)
                continue
            uploaded, thumb_up, ops = False, False, 0
            cdn = on_cdn(wid)
            need = len(thumb) if cdn else len(disp) + len(thumb)
            if cdn and allowance is not None and allowance > need and stats["uploaded"] < max_up:
                try:
                    ops += int(r2.put(f"{prefix}{tsha}.webp", thumb, "image/webp"))
                    thumb_up = True
                    allowance -= need
                    stats["uploaded"] += 1
                    stats["thumb_only"] = stats.get("thumb_only", 0) + 1
                except Exception as e:  # noqa: BLE001
                    print(f"  ! R2 썸네일 업로드 실패 {wid}: {e}", file=sys.stderr)
            elif not cdn and allowance is not None and allowance > need and stats["uploaded"] < max_up:
                try:
                    ops += int(r2.put(f"{prefix}{sha}.webp", disp, "image/webp"))
                    ops += int(r2.put(f"{prefix}{tsha}.webp", thumb, "image/webp"))
                    uploaded = True
                    allowance -= need
                    stats["uploaded"] += 1
                except Exception as e:  # noqa: BLE001
                    print(f"  ! R2 업로드 실패 {wid}: {e}", file=sys.stderr)
            if not uploaded:
                if not thumb_up:
                    stats["vault_only"] += 1
                if ephemeral:
                    # 기록하지 않음 → 집 아이맥이 다시 처리 (서버에 없는 원화를 완료로 남기지 않는다.
                    # CDN 기관 작품도 원화를 개인 외장하드 볼트에 남기도록 집 아이맥에 맡긴다)
                    continue
            row = {"id": wid, "sha256": sha, "bytes": len(disp), "w": w, "h": h,
                   "thumb_sha256": tsha, "thumb_bytes": len(thumb), "r2": uploaded, "thumb_r2": thumb_up,
                   "cdn": cdn, "uploads": ops, "node": node, "at": catalog.now_iso()}
            row.update(marks)   # 유럽아나 보관 미리보기처럼 원본이 아닌 경우 그 사실을 원장에 남긴다(lowres·preview)
            rows.append(row)
            stats["processed"] += 1
            if marks.get("lowres"):
                stats["lowres"] = stats.get("lowres", 0) + 1
            if len(rows) >= 20:
                catalog.append_jsonl(ledger, rows)
                catalog.append_jsonl(vault_ledger, rows)
                rows = []
                print(f"  … {stats['processed']}/{len(batch)} (R2 {stats['uploaded']})")
    catalog.append_jsonl(ledger, rows)
    catalog.append_jsonl(vault_ledger, rows)
    catalog.save_json(fail_path, failed)
    catalog.save_json(miss_path, missing)
    catalog.save_json(cnt_path, counts)
    if _MET_FIXED:  # 재해석한 Met 주소를 남긴다 → 다음 회차·사이트 빌드가 같은 죽은 주소를 쓰지 않는다
        MET_OVERRIDES.mkdir(parents=True, exist_ok=True)
        catalog.append_jsonl(MET_OVERRIDES / f"{node}.jsonl",
                             [{**r, "node": node, "at": catalog.now_iso()} for r in _MET_FIXED])
        print(f"[materialize] Met 원본 주소를 다시 찾아 받은 작품 {len(_MET_FIXED)}점 → data/enrich/met_image_urls/{node}.jsonl")
    if _HOST_DOWN:  # 다음 회차에서도 같은 호스트를 다시 기다리지 않게 3시간 기억한다
        down_path = catalog.state_dir(node) / "host_down.json"
        until = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
        kept = {h: v for h, v in _down_hosts(node).items()}
        for h, why in _HOST_DOWN.items():
            kept[h] = {"why": why, "at": catalog.now_iso(), "until": until}
        catalog.save_json(down_path, kept)
        stats["hosts_down"] = len(_HOST_DOWN)
    if stats.get("gave_up"):
        print(f"[materialize] 원본 주소가 계속 안 되는 {stats['gave_up']}점을 대기열에서 뺐습니다 (누적 {len(missing):,}점)")
    stats["missing_total"] = len(missing)

    # R2 여유가 없을 때 '외장하드에만' 기록된 미술관 CDN 기관 작품: 여유가 생기면 썸네일만 채워 올린다 (원화는 미술관 주소)
    if cdn_sources and not ephemeral and allowance is not None and allowance > 0:
        fill, done_now = [], catalog.load_media()
        for wid, rec in done_now.items():
            if rec.get("r2") or rec.get("thumb_r2") or wid not in cat or not on_cdn(wid):
                continue
            tsha = rec.get("thumb_sha256")
            if not tsha or not vault.has(tsha, "thumbs"):
                continue
            if stats["uploaded"] >= max_up or allowance <= int(rec.get("thumb_bytes") or 0):
                break
            try:
                ops = int(r2.put(f"{prefix}{tsha}.webp", vault.blob(tsha, "thumbs").read_bytes(), "image/webp"))
            except Exception as e:  # noqa: BLE001
                print(f"  ! R2 썸네일 채우기 실패 {wid}: {e}", file=sys.stderr)
                continue
            allowance -= int(rec.get("thumb_bytes") or 0)
            stats["uploaded"] += 1
            fill.append({**{k: rec.get(k) for k in ("id", "sha256", "bytes", "w", "h", "thumb_sha256", "thumb_bytes")},
                         "r2": False, "thumb_r2": True, "cdn": True, "uploads": ops, "backfill": True,
                         "node": node, "at": catalog.now_iso()})
        if fill:
            catalog.append_jsonl(ledger, fill)
            catalog.append_jsonl(vault_ledger, fill)
            stats["thumb_backfill"] = len(fill)
            print(f"[materialize] 예전에 외장하드에만 둔 미술관 작품 썸네일 {len(fill)}점을 R2 에 채웠습니다")
    print(f"[materialize] 완료 {stats}")
    return stats


# ------------------------------------------------------------------ commands
def refetch_lost(node: str, vault: Vault, minutes: float, upload: bool = True) -> dict:
    """원장에는 있는데 볼트에서 사라진 원화를 다시 채운다 (2026-12-22 볼트 손상 뒤 13,818점).

    R2 에 있는 작품은 R2 에서(내용 해시 확인), 없으면 미술관에서 materialize 와 같은 방법으로 받는다.
    같은 파일이 만들어지면 원장은 그대로다. 미술관이 이미지를 바꿔 해시가 달라졌으면 replaces 를 단 줄을 덧붙인다
    (이전 줄은 지우지 않는다). 원장이 'R2 에 있다'고 말하는데 없던 파일은 R2 에도 다시 올린다."""
    if "STAGING" in str(vault.root).upper():
        return {}  # 외장하드가 빠진 동안에는 전부 '사라진 것'으로 보인다
    path = catalog.state_dir(node) / "refetch_failed.json"
    failed = catalog.load_json(path, {}) or {}
    ago = lambda **k: (datetime.now(timezone.utc) - timedelta(**k)).isoformat()  # noqa: E731
    day, month = ago(hours=20), ago(days=30)
    have = {p.name for p in (vault.root / "blobs").iterdir()}
    lost = {i: r for i, r in catalog.load_media().items() if f"{r['sha256']}.webp" not in have}
    if not lost:
        return {}
    # 기관 서버가 닫혀 시도조차 못 한 작품은 실패가 아니다 (예전 기록에 섞여 있던 것도 다시 시도한다)
    failed = {i: v for i, v in failed.items() if i in lost and "더 기다리지 않습니다" not in v.get("why", "")}
    # 하루 안에 실패한 작품과, 주소가 없다고 세 번 확인된 작품(30일)은 건너뛴다
    todo = sorted((i for i in lost if not (f := failed.get(i))
                   or f["at"] < (month if f["n"] >= 3 else day)), key=lambda i: lost[i]["sha256"])  # 해시 순 = 미술관이 골고루 섞인다
    st = {"lost": len(lost), "restored": 0, "changed": 0, "failed": 0}
    print(f"[refetch] 볼트에서 사라진 원화 {len(lost):,}점 → 이번에 {len(todo):,}점 시도 (최대 {minutes:g}분)")
    cfg, cat, over = budget_cfg(), catalog.load_catalog(), met_url_overrides()
    prefix = cfg.get("key_prefix", "att/v1/blobs/")
    r2 = R2() if upload else None
    r2_ok = bool(r2 and r2.available and r2_allowance(cfg)[0] is not None)
    rows, end = [], time.time() + minutes * 60

    def one(wid):
        """돌려주는 값: 덧붙일 원장 줄(내용이 같으면 None)"""
        old, rec = lost[wid], cat.get(wid) or {}
        if old.get("r2"):
            if not r2_ok:
                raise TransientDownload("R2 를 쓸 수 없어 다음에 처리")
            key = f"{prefix}{old['sha256']}.webp"
            if r2.exists(key):
                data = r2.get(key)
                if media.sha256(data) == old["sha256"]:
                    vault.write(old["sha256"], data)
                    return None
        if not rec.get("remote_image_url"):
            raise PermanentDownload("미술관 이미지 주소가 없음")
        raw, _, marks = download_for_work(wid, (over.get(wid) or {}).get("url") or rec["remote_image_url"], rec)
        if marks.get("lowres") and not old.get("lowres"):
            raise PermanentDownload("원본은 없고 작은 미리보기만 남음")  # 원화 자리를 미리보기로 바꾸지 않는다
        disp, thumb, w, h = encode_display(raw, cfg)
        sha, tsha = media.sha256(disp), media.sha256(thumb)
        ops = 0
        if old.get("r2"):  # R2 먼저 — 여기서 실패하면 볼트에도 쓰지 않아 다음에 다시 시도한다
            ops = int(r2.put(f"{prefix}{sha}.webp", disp, "image/webp")) + int(r2.put(f"{prefix}{tsha}.webp", thumb, "image/webp"))
        if level == "ok":
            keep_original(vault, wid, raw, bool(marks.get("lowres")))
        new_thumb = bool(old.get("r2")) or not old.get("thumb_r2")  # R2 에 올라가 있는 썸네일은 그대로 쓴다
        if new_thumb or tsha == old.get("thumb_sha256"):
            vault.write(tsha, thumb, "thumbs")
        vault.write(sha, disp)
        if sha == old["sha256"]:
            return None
        row = {**old, "sha256": sha, "bytes": len(disp), "w": w, "h": h, "uploads": ops,
               "replaces": old["sha256"], "node": node, "at": catalog.now_iso()}
        if new_thumb:
            row.update(thumb_sha256=tsha, thumb_bytes=len(thumb))
        return row

    def save():
        for f in (catalog.node_dir(node) / "media.jsonl", vault.root / "ledger" / node / "media.jsonl"):
            catalog.append_jsonl(f, rows)
        rows.clear()
        catalog.save_json(path, failed)

    with ThreadPoolExecutor(4) as ex:
        for k in range(0, len(todo), 80):
            level, free = vault_level(vault.root)
            if time.time() > end or level == "stop":
                st["stopped"] = "시간 상한" if level != "stop" else f"저장 공간 {free}GB"
                break
            jobs = {wid: ex.submit(one, wid) for wid in todo[k:k + 80]}
            for wid, job in jobs.items():
                try:
                    row = job.result()
                except Exception as e:  # noqa: BLE001  (한 점의 실패가 전체를 멈추지 않게)
                    if getattr(e, "host_down", False):
                        st["postponed"] = st.get("postponed", 0) + 1  # 시도하지 않은 작품이다 → 실패로 적지 않고 다음 회차에 바로
                        continue
                    st["failed"] += 1
                    n = int((failed.get(wid) or {}).get("n") or 0)
                    # 회선·기관 장애와 볼트 쓰기 오류는 작품 주소의 문제가 아니므로 횟수를 올리지 않는다
                    n = 3 if isinstance(e, MetNoImage) else n if isinstance(e, (TransientDownload, OSError)) else n + 1
                    failed[wid] = {"n": n, "at": catalog.now_iso(), "why": str(e)[:200]}
                    continue
                failed.pop(wid, None)
                st["restored"] += 1
                if row:
                    st["changed"] += 1
                    rows.append(row)
            save()
            if (k // 80) % 10 == 9:
                print(f"  … {st['restored']:,}/{len(todo):,} · 실패 {st['failed']}", flush=True)
    save()
    st["left"] = len(lost) - st["restored"]
    print(f"[refetch] 끝 {st}")
    return st


def cmd_status(node: str, vault_arg: str | None):
    cfg = catalog.nodes_config()
    me = (cfg.get("nodes") or {}).get(node)
    try:
        vault = find_vault(vault_arg)
    except Exception as e:  # noqa: BLE001
        vault = f"없음 ({str(e)[:80]})"
    cat = catalog.load_catalog()
    done = catalog.load_media()
    queue, n_own, n_steal = plan_queue(node, cat, done)
    r2 = R2()
    print(f"노드        : {node} ({(me or {}).get('label', '미등록 — config/nodes.json 에 추가하세요')})")
    print(f"담당 shard  : {(me or {}).get('shard')} / {cfg.get('shards')} · 활성 {(me or {}).get('active')} · 임시 노드 {bool((me or {}).get('ephemeral'))}")
    print(f"맡는 작업   : {', '.join(sorted(catalog.node_roles(node)))}")
    print(f"외장하드    : {vault or '찾지 못함'}")
    print(f"R2          : {'사용 가능' if r2.available else r2.reason}")
    if r2.available:
        print(f"R2 예산     : {r2_allowance(budget_cfg())[1]}")
    print(f"카탈로그    : {len(cat):,}점 · 이미지 저장 완료 {len(done):,}점 (R2 {sum(1 for d in done.values() if d.get('r2')):,})")
    print(f"밀린 작업   : 내 담당 {n_own:,} · 도울 수 있는 작업 {n_steal:,}")
    miss = catalog.load_json(catalog.state_dir(node) / "image_missing.json", {}) or {}
    print(f"이미지 없음 : {len(miss):,}점(30일 뒤 다시 시도) · 응답 없는 원본 호스트 {len(_down_hosts(node))}곳")
    print(f"노드 원장   : {', '.join(catalog.all_nodes_on_disk()) or '-'}")


def cmd_retry_missing(node: str, source: str = "met", limit: int | None = None, apply: bool = True) -> dict:
    """실패가 쌓여 대기열에서 빠진 작품을 다시 대기열로 돌린다 (기본: Met).

    '이미지 없음'(image_missing.json)은 30일 동안 재시도하지 않고, 실패 횟수 3회면 그 기록이 남아 있다.
    Met 주소를 다시 찾는 기능이 생겼으니 이미 빠진 Met 작품은 그 혜택을 받지 못한다 → 이 명령으로 풀어 준다.
    되돌리기 쉬운 변경이다(지우는 것은 대기 기록뿐이고, 원본 원장·이미지는 그대로).
    """
    prefix = f"{source.strip()}_"
    miss_path = catalog.state_dir(node) / "image_missing.json"
    cnt_path = catalog.state_dir(node) / "materialize_fail_count.json"
    fail_path = catalog.state_dir(node) / "materialize_failed.json"
    missing = catalog.load_json(miss_path, {}) or {}
    counts = catalog.load_json(cnt_path, {}) or {}
    failed = catalog.load_json(fail_path, {}) or {}
    ids = [k for k in missing if k.startswith(prefix)] + [k for k in counts if k.startswith(prefix)] + \
          [k for k in failed if k.startswith(prefix)]
    ids = list(dict.fromkeys(ids))
    if limit:
        ids = ids[:limit]
    rep = {"node": node, "source": source, "released": len(ids), "missing_before": len(missing),
           "fail_count_before": len(counts), "applied": False, "sample": ids[:8], "at": catalog.now_iso()}
    print(f"[retry-missing] {source} 작품 {len(ids):,}점을 대기열로 되돌립니다 "
          f"(이미지 없음 기록 {len(missing):,} 중 {sum(1 for k in missing if k.startswith(prefix)):,}, "
          f"실패 횟수 기록 {len(counts):,} 중 {sum(1 for k in counts if k.startswith(prefix)):,})")
    if not apply:
        print("[retry-missing] 미리보기만 했습니다 (실제로 풀려면 --apply)")
        return rep
    for wid in ids:
        missing.pop(wid, None)
        counts.pop(wid, None)
        failed.pop(wid, None)
    catalog.save_json(miss_path, missing)
    catalog.save_json(cnt_path, counts)
    catalog.save_json(fail_path, failed)
    catalog.append_jsonl(catalog.state_dir(node) / "retry_missing.jsonl", [rep])
    rep["applied"] = True
    print(f"[retry-missing] 완료 — 다음 materialize 회차가 이 {len(ids):,}점을 다시 시도합니다")
    return rep


def cmd_measure(node: str):
    r2 = R2()
    if not r2.available:
        raise SystemExit(r2.reason)
    bd: dict = {}
    count, total = r2.measure(breakdown=bd)
    by = dict(sorted(bd.items(), key=lambda kv: -kv[1]["bytes"]))
    catalog.save_json(USAGE, {"measured_at": catalog.now_iso(), "measured_by": node, "objects": count, "bytes": total,
                              "bucket": r2.bucket, "by_prefix": by})
    for k, v in list(by.items())[:12]:
        print(f"  {k:40s} {v['objects']:>7,}개 {v['bytes']/1e9:7.2f} GB")
    print(f"R2 {r2.bucket}: 객체 {count:,}개 · {total/1e9:.2f} GB → {USAGE.relative_to(ROOT)}")


# ------------------------------------------------------------------ 상태 보고 (두 기기 원격 점검)
def local_ai() -> str | None:
    """도슨트 구어체·프로필 요약에 쓸 로컬 AI: 애플 온디바이스 AI 도우미 → Ollama."""
    if (Path.home() / ".letsart" / "bin" / "docent_rewrite").exists() and sys.platform == "darwin":
        return "apple"
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=2):
            return "ollama"
    except Exception:  # noqa: BLE001
        return None


def write_heartbeat(node: str, roles: set, ephemeral: bool, vault_path, st: dict, started: str, only: str | None = None):
    """실행마다 이 기기 상태를 data/state/<node>/heartbeat.json 에 남긴다 → git push 로 서버에 올라가
    어느 기기에서든 'letsart_node.py fleet' 로 두 대를 함께 점검할 수 있다. 비밀값은 넣지 않는다.
    --only audio(음성 전용) 회차는 heartbeat_voice.json 에 따로 남긴다 — 본 실행의 진행·오류 기록을
    30초 뒤에 덮어써 멈춤을 숨기지 않게(2026-12 집 아이맥)."""
    import platform
    import shutil as _sh
    r2 = R2()
    try:
        import chatterbox  # noqa: F401
        voice = "chatterbox"
    except ImportError:
        voice = None
    disk = None
    try:
        if vault_path:
            disk = vault_room(Path(vault_path))
    except Exception:  # noqa: BLE001
        pass
    local = _sh.disk_usage(str(Path.home()))
    head = git("rev-parse", "--short", "HEAD", check=False).stdout.strip()
    rec = {"node": node, "host": platform.node(), "macos": platform.mac_ver()[0] or platform.platform(),
           "python": platform.python_version(), "code": head, "started": started, "finished": catalog.now_iso(),
           "roles": sorted(roles), "ephemeral": ephemeral,
           "vault": str(vault_path) if vault_path else None, "vault_disk": disk,
           "local_free_gb": round(local.free / 1e9, 1), "r2": bool(r2.available), "voice_engine": voice, "local_ai": local_ai(),
           "materialize": st}
    if VAULT_PROBLEMS:  # 외장하드가 고장 나 로컬에 모으는 중 — 관리 화면이 경고로 띄운다
        rec["vault_error"] = " · ".join(VAULT_PROBLEMS)[:300]
    try:  # 허브(렛츠허브) 관제용: R2 여유·푸시 지연·누적 건수 (비밀값 없음)
        cfg = budget_cfg()
        room, why = r2_allowance(cfg)
        usage = catalog.load_json(USAGE, {}) or {}
        ledger_n = lambda name: sum(1 for _ in catalog.read_jsonl(catalog.node_dir(node) / name))  # noqa: E731
        desc_n = sum(1 for _ in catalog.read_jsonl(ROOT / "data/enrich/desc_ko_ai" / f"{node}.jsonl"))
        rec["ops"] = {"r2_limit_bytes": int(cfg.get("storage_limit_bytes") or 0),
                      "r2_measured_bytes": int(usage.get("bytes") or 0), "r2_measured_at": usage.get("measured_at"),
                      "r2_room_bytes": room, "r2_note": why[:160], "git_ahead": git_ahead(),
                      "ledger": {"media": ledger_n("media.jsonl"), "audio": ledger_n("audio.jsonl"), "desc_ko_ai": desc_n}}
    except Exception as e:  # noqa: BLE001  (관제 정보 때문에 실행이 실패하면 안 된다)
        rec["ops"] = {"error": str(e)[:120]}
    name = "heartbeat_voice.json" if only == "audio" else "heartbeat.json"
    catalog.save_json(catalog.state_dir(node) / name, rec); catalog.append_jsonl(catalog.state_dir(node) / "runs.jsonl", [{"node": node, "started": started, "finished": rec["finished"], "only": only, "error": st.get("error"), "processed": st.get("processed")}])  # 기기 작업 원장: launchd 자동 실행은 공용 mac-worker 원장에 없어 여기서 회차마다 남긴다(비밀값 없음)


def cmd_fleet():
    """두 기기(및 서버) 상태를 한눈에: 마지막 실행 시각·역할·외장하드·R2·음성 엔진·이번 실행 처리량."""
    git_pull()
    cfg = catalog.nodes_config()
    now = datetime.now(timezone.utc)
    for n, info in (cfg.get("nodes") or {}).items():
        hb = catalog.load_json(catalog.state_dir(n) / "heartbeat.json", {}) or {}
        age = ""
        if hb.get("finished"):
            h = (now - datetime.fromisoformat(hb["finished"].replace("Z", "+00:00"))).total_seconds() / 3600
            age = f"{h:.1f}시간 전" + (" ⚠ 6시간 넘게 보고 없음" if h > 6 and info.get("active") else "")
        print(f"■ {n} — {info.get('label', '')} · {'활성' if info.get('active') else '종료'} · shard {info.get('shard')}/{cfg.get('shards')}")
        if not hb:
            print("   보고 없음 (이 기기에 새 수집기가 아직 설치·실행되지 않음)")
            continue
        m = hb.get("materialize") or {}
        print(f"   마지막 실행 {hb.get('finished', '')[:16]} ({age}) · 코드 {hb.get('code')} · {hb.get('host')} macOS {hb.get('macos')}")
        print(f"   외장하드 {hb.get('vault') or '없음'} {hb.get('vault_disk') or ''} · 내장 여유 {hb.get('local_free_gb')}GB · R2 {'O' if hb.get('r2') else 'X'} · 음성 {hb.get('voice_engine') or '없음'} · 로컬 AI {hb.get('local_ai') or '없음'}")
        print(f"   이번 실행: 이미지 {m.get('processed', 0)} (R2 {m.get('uploaded', 0)}, 실패 {m.get('failed', 0)}) · 역할 {', '.join(hb.get('roles', []))}")


# ------------------------------------------------------------------ 이관
def vault_summary(root: Path) -> dict:
    out = {}
    for kind in ("blobs", "thumbs", "audio", "originals", "metadata", "ledger", "checkpoints", "logs"):
        d = root / kind
        if d.exists():
            n = b = 0
            for f in d.rglob("*"):
                if f.is_file():
                    n += 1
                    b += f.stat().st_size
            out[kind] = {"files": n, "bytes": b}
    return out


def cmd_handoff(node: str, vault_arg: str | None):
    """회사 맥미니에서 이관 전에: 원장을 모두 서버(GitHub)로 올리고, 외장하드 볼트 목록을 기록한다."""
    git_pull()
    st = git("status", "--porcelain", check=False).stdout.splitlines()
    others = [l for l in st if f"/{node}/" not in l and f"{node}.jsonl" not in l]
    try:
        vp = find_vault(vault_arg)
    except Exception as e:  # noqa: BLE001
        vp = None
        print("[handoff] 외장하드:", e)
    summary = vault_summary(vp) if vp else {}
    rec = {"node": node, "at": catalog.now_iso(), "vault": str(vp) if vp else None, "vault_summary": summary,
           "uncommitted_outside_node": others[:50]}
    catalog.save_json(catalog.state_dir(node) / "handoff.json", rec)
    if vp:
        (vp / "manifests").mkdir(parents=True, exist_ok=True)
        (vp / "manifests" / f"handoff-{node}-{datetime.now().strftime('%Y%m%d-%H%M')}.json").write_text(
            json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    git_push(node, f"chore(node:{node}): 이관 전 인계 기록")
    unpushed = git("log", "--oneline", "@{u}..HEAD", check=False).stdout.strip()
    print("\n[handoff] 외장하드 볼트:", vp or "없음")
    for k, v in summary.items():
        print(f"  {k:12s} {v['files']:>8,}개 {v['bytes']/1e9:8.2f} GB")
    print("[handoff] GitHub 에 아직 안 올라간 커밋:", unpushed or "없음 ✓")
    if others:
        print("[handoff] ⚠ 노드 폴더 밖에서 바뀐 파일 (직접 확인 필요):")
        for l in others[:30]:
            print("   ", l)
    print("[handoff] 다음: 외장하드 전체를 개인 외장하드로 복사한 뒤 verify_copy.py 로 확인하세요 (docs/MIGRATION_2026-11-30.md)")


def cmd_retire(target: str):
    """target 노드를 끈다: active=false, 남은 활성 노드끼리 shard 를 다시 나눈다. 커밋·푸시까지."""
    git_pull()
    path = catalog.CONFIG / "nodes.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    nodes = cfg.get("nodes") or {}
    if target not in nodes:
        raise SystemExit(f"{target} 노드가 config/nodes.json 에 없습니다")
    nodes[target]["active"] = False
    nodes[target]["shard"] = None
    nodes[target]["label"] = nodes[target].get("label", target).split(" — ")[0] + f" — 종료 ({datetime.now().strftime('%Y-%m-%d')})"
    keep = [n for n, v in nodes.items() if v.get("active") and v.get("shard") is not None]
    for i, n in enumerate(sorted(keep, key=lambda n: nodes[n]["shard"])):
        nodes[n]["shard"] = i
    cfg["shards"] = max(1, len(keep))
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    git("add", "--", str(path))
    git("commit", "-m", f"chore(nodes): {target} 종료 — {', '.join(keep)} 가 전부 맡음")
    for attempt in range(4):
        if git("push", check=False).returncode == 0:
            print(f"✓ {target} 종료. 이제 {', '.join(keep)} 가 전부 맡습니다. {target} 은 다음 실행에서 스스로 멈춥니다.")
            print("  그 기기에서 예약 실행까지 지우려면: bash scripts/node/uninstall_launchd.sh")
            return
        git("pull", "--rebase", "--autostash", check=False)
        time.sleep(2 ** attempt)
    raise SystemExit("push 실패 — 네트워크를 확인하고 다시 실행하세요")


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(line_buffering=True)  # launchd 로그에 진행 상황이 바로 보이게
        except Exception:  # noqa: BLE001
            pass
    os.environ.setdefault("PYTHONUNBUFFERED", "1")  # 하위 단계(음성·요약)도 로그에 바로 찍히게
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["status", "run", "materialize", "measure-r2", "handoff", "retire", "fleet", "retry-missing"])
    ap.add_argument("target", nargs="?", help="retire 할 노드 이름")
    ap.add_argument("--node")
    ap.add_argument("--vault", help="외장하드 볼트 경로 (기본: 자동 탐색)")
    ap.add_argument("--discover", type=int, default=100, help="소스별 신규 발견 상한 (0 이면 건너뜀)")
    ap.add_argument("--limit", type=int, default=300, help="이번 실행에서 이미지 처리할 최대 작품 수")
    ap.add_argument("--refetch-minutes", type=float, default=40, help="볼트에서 사라진 원화를 다시 받는 데 쓰는 최대 시간(분, 0 이면 건너뜀)")
    ap.add_argument("--audio", type=int, default=40, help="이번 실행에서 음성 도슨트를 만들 최대 작품 수 (0 이면 건너뜀)")
    ap.add_argument("--summarize", type=int, default=8, help="로컬 AI 로 프로필을 다듬을 작가 수 (0 이면 건너뜀)")
    ap.add_argument("--translate-desc", type=int, default=40, help="[gemma3:12b(Ollama) 번역, 도슨트에 'AI 번역' 안내가 붙음] 미술관 영문 해설을 로컬 LLM 으로 한국어로 옮길 작품 수 (0 이면 건너뜀)")
    ap.add_argument("--naturalize", type=int, default=30, help="로컬 LLM 으로 구어체로 다듬을 작품 수 (0 이면 건너뜀)")
    ap.add_argument("--audio-minutes", type=float, default=60, help="음성 생성에 쓰는 최대 시간(분)")
    ap.add_argument("--standardize", type=int, default=1500, help="R2 원화를 외장하드에 백업 후 저용량 WebP(1920px/q70)로 재압축할 수 (0 이면 건너뜀)")
    ap.add_argument("--photos", type=int, default=30, help="풍경 사진 테마·소스별 신규 수집 상한 (0 이면 건너뜀)")
    ap.add_argument("--no-upload", action="store_true", help="R2 업로드 없이 외장하드에만 저장")
    ap.add_argument("--no-git", action="store_true", help="git pull/push 생략")
    ap.add_argument("--only", choices=["audio"], help="이 단계만 실행 (audio: 음성 도슨트만 — 이미지·구어체 단계에 시간을 빼앗기지 않고 따로 계속 돌린다)")
    ap.add_argument("--source", default="met", help="retry-missing 대상 미술관 접두어 (기본 met)")
    ap.add_argument("--apply", action="store_true", help="retry-missing 을 실제로 적용 (없으면 미리보기)")
    ap.add_argument("--max", dest="retry_max", type=int, default=0, help="retry-missing 에서 한 번에 풀 최대 건수 (0 = 전부)")
    ap.add_argument("--work", action="append", default=None, help="materialize 에서 대기열 대신 이 작품 ID 만 처리 (여러 번 쓸 수 있음 — 주소 재해석·복구 확인용)")
    ap.add_argument("--queue-source", default=None, help="materialize 에서 이 수집처(met·eu·emu·aic …) 작품만 대기열에서 골라 처리")
    a = ap.parse_args()
    node = catalog.current_node(a.node)

    if a.command == "fleet":
        return cmd_fleet()
    if a.command == "retry-missing":
        return cmd_retry_missing(node, a.source, a.retry_max or None, a.apply)
    if a.command == "retire":
        return cmd_retire(a.target or node)
    if a.command == "handoff":
        return cmd_handoff(node, a.vault)
    if a.command == "status":
        return cmd_status(node, a.vault)
    if a.command == "measure-r2":
        cmd_measure(node)
        if not a.no_git:
            git_push(node, f"chore(node:{node}): R2 사용량 측정")
        return
    # run / materialize
    if a.command == "run" and not a.no_git:
        before = git("rev-parse", "HEAD", check=False).stdout.strip()
        git_pull()  # 설정(nodes.json)도 최신으로 — 종료된 노드는 여기서 멈춘다
        after = git("rev-parse", "HEAD", check=False).stdout.strip()
        if before and after and before != after and not os.environ.get("LETSART_REEXEC"):
            # 방금 받은 새 코드로 이번 실행을 다시 시작한다 (예전 코드로 한 번 더 도는 일 없게)
            print("[node] 새 코드를 받았습니다 → 새 코드로 다시 시작")
            os.environ["LETSART_REEXEC"] = "1"
            sys.stdout.flush(); sys.stderr.flush()
            os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]])
    me = catalog.node_info(node)
    if me and not me.get("active", True):
        print(f"[node] {node} 는 종료된 노드입니다 (config/nodes.json). 아무 작업도 하지 않습니다. 예약 실행 해제: bash scripts/node/uninstall_launchd.sh")
        return
    roles = catalog.node_roles(node)
    ephemeral = bool(me.get("ephemeral"))
    scratch = None
    try:
        vault_path = find_vault(a.vault)
    except Exception as e:  # noqa: BLE001  (회사 맥미니: 외장하드가 없으면 vault.py 가 막는다)
        vault_path = None
        print("[node] 외장하드:", e)
    if vault_path and a.command == "run":
        drain_staging(Path(vault_path))
    if not vault_path and ephemeral:
        # 외장하드를 비운 뒤에도 R2 업로드용 작업 공간만 잠깐 쓰고 지운다 (서버에 올라간 것만 기록)
        scratch = Path.home() / ".letsart" / "scratch_vault"
        scratch.mkdir(parents=True, exist_ok=True)
        vault_path = scratch
        print(f"[node] 임시 작업 폴더 사용: {scratch} (실행이 끝나면 지움)")
    vault = Vault(vault_path) if vault_path else None
    try:
        if a.command == "materialize":
            materialize(node, vault, a.limit, not a.no_upload, ephemeral, a.work, a.queue_source)
            return
        run_steps(a, node, roles, ephemeral, vault, vault_path)
    finally:
        if scratch:
            shutil.rmtree(scratch, ignore_errors=True)


def drain_staging(vault_root: Path):
    """외장하드 볼트가 연결돼 있는데 아이맥 로컬 스테이징(~/LETS_DATA_STAGING)에 남은 자료가 있으면
    볼트로 합치고(해시 확인), 다시 미리보기로 '더 옮길 것 없음'이 확인될 때만 로컬 스테이징을 지운다."""
    staging = Path.home() / "LETS_DATA_STAGING" / "services" / "art"
    if not staging.exists() or staging.resolve() == vault_root.resolve():
        return
    if not any(f.is_file() for f in staging.rglob("*")):
        shutil.rmtree(staging, ignore_errors=True)
        return
    import importlib.util
    spec = importlib.util.spec_from_file_location("merge_vault", ROOT / "scripts/vault/merge_vault.py")
    mv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mv)

    def once(dry: bool) -> dict:
        rep = {"copied": 0, "skipped": 0, "bytes": 0, "metadata": 0, "ledger_lines": 0, "errors": []}
        mv.merge_hashed(staging, vault_root, dry, rep)
        mv.merge_metadata(staging, vault_root, dry, rep)
        mv.merge_ledgers(staging, vault_root, dry, rep)
        mv.merge_plain(staging, vault_root, dry, rep)
        return rep

    print(f"[staging] 로컬 스테이징 → 외장하드 볼트로 합칩니다: {staging}")
    rep = once(False)
    print(f"[staging] 복사 {rep['copied']:,}개 ({rep['bytes']/1e9:.2f} GB) · 이미 있음 {rep['skipped']:,} · "
          f"원장 {rep['ledger_lines']:,}줄 · 오류 {len(rep['errors'])}")
    if rep["errors"]:
        print("[staging] 오류가 있어 로컬 스테이징을 지우지 않습니다:", rep["errors"][:5])
        return
    chk = once(True)
    if chk["copied"] or chk["ledger_lines"] or chk["errors"]:
        print(f"[staging] 다시 확인했더니 옮길 것이 남아 있어 지우지 않습니다: {chk['copied']}개 · 원장 {chk['ledger_lines']}줄")
        return
    shutil.rmtree(staging)
    for parent in (staging.parent, staging.parent.parent):
        try:
            parent.rmdir()  # 비어 있을 때만
        except OSError:
            break
    print("[staging] ✓ 모두 외장하드에 있음 확인 — 아이맥 로컬 스테이징을 지웠습니다")


SITE_DATA_MAX_AGE_H = 20


def ensure_site_data() -> str:
    """보강 단계(요약·번역·구어체·음성)가 읽는 data/v2 를 이 기기에서 만든다.

    2026-12-15 에 data/v2 를 git 에서 뺀 뒤로 pull 해도 이 폴더가 오지 않아, 보강 단계들이 대상 0건으로
    조용히 끝나고 있었다. 20시간 안에 만든 것이 있으면 그대로 쓴다. 결과 문구는 하트비트에 남긴다."""
    import fcntl
    v2 = ROOT / "data" / "v2"
    stamp = v2 / ".node_build"   # data/v2 가 지워지면 함께 사라진다 → 다시 만든다
    (Path.home() / ".letsart").mkdir(parents=True, exist_ok=True)
    with open(Path.home() / ".letsart" / "site_build.lock", "a") as lock:  # 음성 전용 예약 실행과 겹치지 않게
        fcntl.flock(lock, fcntl.LOCK_EX)
        if stamp.exists() and time.time() - stamp.stat().st_mtime < SITE_DATA_MAX_AGE_H * 3600:
            return "재사용"
        # hanja 가 없으면 도슨트 문장이 서버 빌드와 달라져 원문 해시가 어긋난다 → 없이는 만들지 않는다
        probe = [sys.executable, "-c", "import hanja"]
        if subprocess.run(probe, capture_output=True).returncode != 0:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "hanja==0.15.1"], check=False)
            if subprocess.run(probe, capture_output=True).returncode != 0:
                return "실패: hanja 미설치"
        print("[site-data] 보강 단계가 읽을 data/v2 를 만듭니다 (하루 1회, 몇 분 걸림)")
        stamp.unlink(missing_ok=True)
        try:
            r = subprocess.run([sys.executable, str(ROOT / "scripts/build_site_data.py")], check=False, timeout=1800,
                               env={**os.environ, "LETSART_PAGES": "none"})
        except subprocess.TimeoutExpired:
            return "실패: 빌드 30분 초과"
        if r.returncode != 0 or not any((v2 / "works").glob("*.json")):
            return f"실패: 빌드 종료 코드 {r.returncode}"
        stamp.write_text(catalog.now_iso() + "\n", encoding="utf-8")
        return "새로 만듦"


def vault_health_daily(node: str, root: Path):
    """하루 한 번 볼트를 정밀 검사해 vault_health.json 에 남긴다 (알림은 vault_watch.yml)."""
    if VAULT_PROBLEMS or "STAGING" in str(root).upper():
        return  # 고장 난 볼트는 하트비트의 vault_error 로 이미 알린다
    from lib import vault_health
    path = catalog.state_dir(node) / "vault_health.json"
    prev = catalog.load_json(path, {}) or {}
    if not vault_health.due(prev):
        return
    rec = vault_health.check(root, prev)
    catalog.save_json(path, rec)
    print(f"[vault] 정밀 검사: {'이상 없음' if rec['ok'] else '✗ ' + ' · '.join(rec['problems'])} (디스크 검사: {rec['fsck']})")


def run_steps(a, node, roles, ephemeral, vault, vault_path):
    """한 회차 실행. 어느 단계에서 예외가 나도 하트비트·원장 푸시까지 남긴다 —
    materialize 크래시 하나로 조용히 멈춰 '이미지 0점'만 찍히던 일(2026-12-14 집 아이맥)이 없게."""
    st = {}
    started = catalog.now_iso()
    err = None
    try:
        _run_steps(a, node, roles, ephemeral, vault, vault_path, st, started)
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"
        st["error"] = err[:300]
        print(f"[node] ✗ 이번 회차가 중단되었습니다 — {err}", file=sys.stderr)
        import traceback
        traceback.print_exc()
    if vault and not a.only:
        try:
            vault_health_daily(node, vault.root)
        except Exception as e:  # noqa: BLE001  (검사 때문에 기록·푸시가 막히면 안 된다)
            print(f"[vault] 정밀 검사를 마치지 못했습니다: {e}", file=sys.stderr)
    write_heartbeat(node, roles, ephemeral, vault_path, st, started, only=a.only)
    if not a.no_git:
        when = datetime.now().strftime("%Y-%m-%d %H:%M")
        if a.only == "audio":
            msg = f"chore(node:{node}): 음성 전용 {when}"  # 이미지 단계를 건너뛴 회차 — '이미지 0점'으로 적지 않는다
        else:
            msg = f"chore(node:{node}): 수집 {when} · 이미지 {st.get('processed', 0)}점"
        if err:
            msg += " · 오류"
        git_push(node, msg)


def _run_steps(a, node, roles, ephemeral, vault, vault_path, st, started):
    if a.only == "audio":
        a.discover = a.photos = a.standardize = a.summarize = a.naturalize = a.translate_desc = 0
        a.limit = 0
    if a.discover > 0 and "discover" in roles:
        subprocess.run([sys.executable, str(ROOT / "scripts/collect/open_access_collector.py"),
                        "--node", node, "--per-source", str(a.discover)], check=False)
    if a.photos > 0 and "photos" in roles:
        subprocess.run([sys.executable, str(ROOT / "scripts/collect/photo_collector.py"), "--node", node, "--per-theme", str(a.photos)], check=False)
        # Pexels 배경화면 — API 키 없이 공개 웹에서 증분 수집 (Playwright 가 없는 기기에서는 스크립트가 스스로 건너뜀)
        # 2026-12-20 확대: 검색어 6개 × 검색어당 2쪽(회차당 최대 12요청, 요청마다 새 컨텍스트·4~8초 간격) → 하루 12회면 최대 144쪽
        # 넘기기까지 10분 상한 — 사이트가 느려져도 수집 단계가 노드 회차 전체를 잡아먹지 않게
        try:
            subprocess.run([sys.executable, str(ROOT / "scripts/collect/pexels_wallpaper_collector.py"), "--node", node,
                            "--web", "--max-queries", "6", "--per-query", "2"], check=False, timeout=600)
        except subprocess.TimeoutExpired:
            print("[photos] Pexels 배경화면 수집이 10분 상한을 넘어 이번 회차에는 건너뜁니다", file=sys.stderr)
    if a.standardize > 0 and not a.no_upload and "standardize" in roles and not ephemeral:
        # R2 원본 백업은 계속 남을 외장하드(집)에만 — 곧 지울 기기에서는 하지 않는다
        # 업로드 전에 먼저 줄여 두면 이번 실행에서 바로 새 작품을 올릴 여유가 생긴다
        from standardize_r2 import standardize  # scripts/node/standardize_r2.py
        if vault and vault_level(vault.root)[0] != "ok":
            print("[표준화] 저장 공간이 부족해 원본을 백업할 수 없으므로 이번에는 건너뜁니다")
        else:
            standardize(node, vault, R2(), a.standardize)
    if "materialize" in roles and not a.only:
        st.update(materialize(node, vault, a.limit, not a.no_upload, ephemeral))  # st 는 호출자(run_steps)와 같은 dict 유지
        if vault and not ephemeral and a.refetch_minutes > 0 and (got := refetch_lost(node, vault, a.refetch_minutes, not a.no_upload)):
            st["refetch"] = got
    voice_job = (Path.home() / "Library/LaunchAgents/com.letsart.voice.plist").exists()
    wants_text = "naturalize" in roles and (a.summarize > 0 or a.translate_desc > 0 or a.naturalize > 0)
    wants_audio = a.audio > 0 and "audio" in roles and (a.only == "audio" or not voice_job)
    if wants_text or wants_audio:
        st["site_data"] = ensure_site_data()
        print(f"[site-data] {st['site_data']}")
        if st["site_data"].startswith("실패"):
            print("[site-data] ✗ 입력 데이터가 없어 해설·음성 단계를 건너뜁니다", file=sys.stderr)
            st["error"] = f"site_data {st['site_data']}"
            return
    if a.summarize > 0 and "naturalize" in roles:
        # 작가 프로필의 짧은 요약·챕터 핵심·연표 제목을 로컬 AI 로 다듬는다 (원문은 그대로, 작가 shard 로 두 기기가 나눠서)
        subprocess.run([sys.executable, str(ROOT / "scripts/enrich/summarize_profiles.py"), "--node", node, "--artists", str(a.summarize)], check=False)
    if a.translate_desc > 0 and "naturalize" in roles:  # 한국어 해설이 없는 작품의 영문 해설을 한국어로 (원문 해시로 검증·AI 번역 표기)
        subprocess.run([sys.executable, str(ROOT / "scripts/enrich/translate_desc_en.py"), "--node", node, "--limit", str(a.translate_desc)], check=False)
    if a.naturalize > 0 and "naturalize" in roles:  # 음성 합성 전에 구어체로 다듬어 두면 이번 실행에서 바로 자연스러운 음성이 만들어진다
        subprocess.run([sys.executable, str(ROOT / "scripts/enrich/naturalize_docent.py"), "--node", node, "--limit", str(a.naturalize)], check=False)
    if voice_job and not a.only and a.audio > 0 and "audio" in roles:
        print("[audio] 음성 전용 예약 작업(com.letsart.voice)이 따로 돌고 있어 이 실행에서는 건너뜁니다")
    if a.audio > 0 and "audio" in roles and (a.only == "audio" or not voice_job):
        vcfg = catalog.load_json(catalog.CONFIG / "voice.json", {}) or {}
        provider = vcfg.get("node_provider") or vcfg.get("provider") or "edge"
        if provider == "chatterbox":
            try:
                import chatterbox  # noqa: F401  (설치돼 있을 때만)
            except ImportError:
                # 목소리가 섞이지 않게: Chatterbox 가 없는 기기는 음성을 만들지 않는다 (설치: bash scripts/node/install_voice.sh)
                print("[audio] Chatterbox 미설치 → 이 기기에서는 음성 생성을 건너뜁니다 (목소리 통일)")
                provider = None
        if provider:
            cmd = [sys.executable, str(ROOT / "scripts/enrich/generate_docent_audio.py"), "--node", node, "--limit", str(a.audio), "--provider", provider,
                   "--max-minutes", str(a.audio_minutes)]  # 음성이 몇 시간씩 붙잡아 다음 예약 실행이 밀리지 않게
            if a.no_upload:
                cmd.append("--no-upload")
            if ephemeral:
                cmd.append("--require-upload")
            if vault_path:
                cmd += ["--vault", str(vault_path)]
            subprocess.run(cmd, check=False)


if __name__ == "__main__":
    main()
