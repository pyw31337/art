"""
렛츠아트 작품 카탈로그 (여러 수집 노드의 기록을 하나로 합치는 공용 모듈)

저장 구조 (git 으로 공유, 노드마다 자기 폴더에만 쓴다 → 동시에 수집해도 충돌 없음)

  data/federated_open_masterpieces.json     v1 시절 누적분 (읽기 전용 시드)
  data/catalog/<node>/works.jsonl           노드가 발견한 작품 메타데이터 (한 줄에 한 작품, 추가 전용)
  data/catalog/<node>/works-0001.jsonl …    한도에 닿아 굳힌 조각 (읽기 순서는 굳힌 조각 → works.jsonl)
  data/catalog/<node>/media.jsonl           노드가 내려받아 외장하드·R2 에 저장한 이미지 기록
  data/state/<node>/collector_state.json    노드별 수집 커서
  data/state/<node>/last_collect_run.json   노드별 마지막 실행 결과

중복 방지
  1) 작품 ID 는 '<소스>_<미술관 객체ID>' (예: met_436535) 로 전 세계 유일. 누가 수집해도 같은 ID.
  2) 이미지는 파일 내용의 SHA-256 으로 이름을 붙인다 (att/v1/blobs/<sha256>.webp). 같은 파일은 한 번만 저장.
  3) 이미지 처리 담당은 crc32(작품 ID) % shards 로 노드에 나눈다. 남는 여력은 다른 노드의 밀린 작업을 돕는다.
"""
from __future__ import annotations

import json
import os
import re
import zlib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
CATALOG = DATA / "catalog"
STATE = DATA / "state"
SEED = DATA / "federated_open_masterpieces.json"
CONFIG = ROOT / "config"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def save_json(path: Path, data, indent=2):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_jsonl(path: Path):
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError:
                        continue  # 쓰다 끊긴 마지막 줄 등은 건너뜀
    except OSError:
        return


def append_jsonl(path: Path, rows):
    rows = list(rows)
    if not rows:
        return
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")


# --------------------------------------------------- 원장 조각 (한 파일 100MB 한도)
# GitHub 은 한 파일이 100MB 를 넘으면 푸시를 거절한다(2026-12-14 Daily Open Access Ingest 가
# works.jsonl 100.09MB 로 막혔다). 하루 1~2MB 씩 자라는 원장은 언젠가 반드시 그 벽에 닿으므로,
# 지금 조각이 한도에 가까워지면 works-0001.jsonl 처럼 굳히고 새 파일에 이어 쓴다.
# 기록은 지우지 않고 이름만 옮기며(내용 동일) git 은 같은 내용의 blob 을 다시 저장하지 않는다.
LEDGER_PART_BYTES = int(os.environ.get("LETSART_LEDGER_PART_BYTES") or 20 * 1024 * 1024)


def ledger_parts(path) -> list[Path]:
    """원장 한 벌의 파일들 — 굳힌 조각(works-0001.jsonl …) → 지금 쓰는 조각(works.jsonl).

    굳힌 조각은 만든 차례(=수집 차례)대로, 지금 조각이 맨 뒤. 읽을 때는 항상 이 함수를 쓴다."""
    path = Path(path)
    pat = re.compile(rf"^{re.escape(path.stem)}-(\d+){re.escape(path.suffix)}$")
    parts = [p for p in path.parent.glob(f"{path.stem}-*{path.suffix}") if pat.match(p.name)]
    parts.sort(key=lambda p: int(pat.match(p.name).group(1)))
    if path.exists():
        parts.append(path)
    return parts


def read_ledger(path):
    """굳힌 조각부터 지금 조각까지 차례로 읽는다 (read_jsonl 과 사용법이 같다)."""
    for p in ledger_parts(path):
        yield from read_jsonl(p)


def rotate_ledger(path, max_bytes: int | None = None) -> Path | None:
    """지금 조각이 한도를 넘었으면 works-000N.jsonl 로 굳힌다. 굳혔으면 그 경로를 돌려준다."""
    path = Path(path)
    limit = int(max_bytes or LEDGER_PART_BYTES)
    try:
        if path.stat().st_size < limit:
            return None
    except OSError:
        return None
    last = 0
    pat = re.compile(rf"^{re.escape(path.stem)}-(\d+){re.escape(path.suffix)}$")
    for p in ledger_parts(path):
        m = pat.match(p.name)
        if m:
            last = max(last, int(m.group(1)))
    dst = path.parent / f"{path.stem}-{last + 1:04d}{path.suffix}"
    path.replace(dst)
    return dst


def append_ledger(path, rows, max_bytes: int | None = None):
    """원장에 이어 쓴다 — 한도에 닿은 조각은 먼저 굳혀서 파일 하나가 100MB 를 넘지 않게 한다."""
    rows = list(rows)
    if not rows:
        return
    rotate_ledger(path, max_bytes)
    append_jsonl(path, rows)


# ------------------------------------------------------------------ 노드
def nodes_config() -> dict:
    return load_json(CONFIG / "nodes.json", {"shards": 1, "nodes": {}}) or {"shards": 1, "nodes": {}}


ALL_ROLES = ("discover", "photos", "materialize", "standardize", "naturalize", "audio")


def node_info(node: str) -> dict:
    return ((nodes_config().get("nodes") or {}).get(node)) or {}


def node_roles(node: str) -> set[str]:
    """이 노드가 맡는 작업. 설정에 roles 가 없으면 전부."""
    r = node_info(node).get("roles")
    return set(ALL_ROLES) if r is None else set(r)


def owns(node: str, work_id: str) -> bool:
    """작품 단위 분담: 활성 노드가 여럿이면 crc32(작품ID) % shards 가 내 shard 인 작품만 (음성·구어체 등 중복 방지).
    shard 가 없는 노드(ci 등)나 노드가 하나뿐이면 전부 내 몫."""
    cfg = nodes_config()
    shards = int(cfg.get("shards", 1))
    me = node_info(node).get("shard")
    if shards <= 1 or me is None:
        return True
    return shard_of(work_id, shards) == me


def current_node(explicit: str | None = None) -> str:
    """노드 이름: 인자 > LETSART_NODE > ~/.letsart_node > (GitHub Actions 면 ci)."""
    if explicit:
        return explicit
    if os.environ.get("LETSART_NODE"):
        return os.environ["LETSART_NODE"].strip()
    p = Path.home() / ".letsart_node"
    if p.exists():
        name = p.read_text(encoding="utf-8").strip()
        if name:
            return name
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return "ci"
    raise SystemExit(
        "노드 이름이 없습니다. 이 기기에서 한 번만 실행하세요:\n"
        "  echo office-macmini > ~/.letsart_node   (회사 맥미니)\n"
        "  echo home-imac > ~/.letsart_node        (집 아이맥)\n"
        "노드 목록은 config/nodes.json 에 있습니다."
    )


def shard_of(work_id: str, shards: int) -> int:
    return zlib.crc32(work_id.encode("utf-8")) % max(1, shards)


def node_dir(node: str) -> Path:
    return CATALOG / node


def state_dir(node: str) -> Path:
    return STATE / node


def all_nodes_on_disk() -> list[str]:
    if not CATALOG.exists():
        return []
    return sorted(p.name for p in CATALOG.iterdir() if p.is_dir())


# ------------------------------------------------------------------ 카탈로그 합치기
def load_catalog() -> dict[str, dict]:
    """시드 + 모든 노드의 works.jsonl 을 작품 ID 기준으로 합친다.
    같은 ID 가 여러 번 나오면 먼저 들어온 값을 유지하고, 비어 있는 필드만 나중 값으로 채운다."""
    out: dict[str, dict] = {}

    def merge(rec: dict):
        wid = rec.get("id")
        if not wid:
            return
        cur = out.get(wid)
        if cur is None:
            out[wid] = dict(rec)
            return
        for k, v in rec.items():
            if v not in (None, "", []) and cur.get(k) in (None, "", []):
                cur[k] = v

    for rec in load_json(SEED, []) or []:
        merge(rec)
    for node in all_nodes_on_disk():
        for rec in read_ledger(node_dir(node) / "works.jsonl"):
            merge(rec)
    return out


def load_media() -> dict[str, dict]:
    """모든 노드의 media.jsonl 을 합친다. 작품당 하나: R2 에 올라간 기록 > 외장하드에만 있는 기록, 같은 조건이면 먼저 기록된 것.
    볼트에서 사라진 원화를 다시 받아 내용이 달라진 줄(replaces)은 그 이전 기록을 대신한다."""
    out: dict[str, dict] = {}
    rows = []
    for node in all_nodes_on_disk():
        for rec in read_jsonl(node_dir(node) / "media.jsonl"):
            rec.setdefault("node", node)
            rows.append(rec)
    rows.sort(key=lambda r: r.get("at") or "")
    for rec in rows:
        wid = rec.get("id")
        if not wid or not rec.get("sha256"):
            continue
        cur = out.get(wid)
        rank = lambda r: 2 if r.get("r2") else 1 if r.get("thumb_r2") else 0  # noqa: E731
        if cur is None or rank(rec) > rank(cur) or (rec.get("replaces") == cur["sha256"] and rank(rec) == rank(cur)):
            out[wid] = rec
    return out


def r2_bytes_by_ledgers() -> tuple[int, int]:
    """원장 기준으로 R2 에 올린 총 바이트와 이번 달 업로드(Class A) 건수. 같은 sha 는 한 번만 센다."""
    seen: set[str] = set()
    total = 0
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    month_ops = 0
    for node in all_nodes_on_disk():
        for rec in read_jsonl(node_dir(node) / "media.jsonl"):
            if rec.get("r2"):
                keys = (("sha256", "bytes"), ("thumb_sha256", "thumb_bytes"))
            elif rec.get("thumb_r2"):
                keys = (("thumb_sha256", "thumb_bytes"),)  # 미술관 CDN 기관: 썸네일만 R2
            else:
                continue
            for sha_key, size_key in keys:
                sha = rec.get(sha_key)
                if sha and sha not in seen:
                    seen.add(sha)
                    total += int(rec.get(size_key) or 0)
            if (rec.get("at") or "").startswith(month):
                month_ops += int(rec.get("uploads") or 0)
    return total, month_ops


def latest_collect_run() -> dict:
    """모든 노드 중 가장 최근 수집 실행 결과."""
    best = {}
    for p in STATE.glob("*/last_collect_run.json"):
        r = load_json(p, {}) or {}
        if (r.get("finished_at") or "") > (best.get("finished_at") or ""):
            best = {**r, "node": p.parent.name}
    return best


def slug(s: str) -> str:
    import re
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:60]
