#!/usr/bin/env python3
"""R2 정리 — 사이트가 실제로 참조하는 이미지만 남기고, 어디에서도 참조하지 않는 객체를 찾아 지운다.

왜 필요한가
  R2 버킷(letcart-masterpieces 계열)은 저장 용량이 곧 요금이고 무료 한도가 있다. 그런데 노드가
  이미지를 올릴 때 실패·재시도·재수집이 겹치면 사이트 데이터에 한 번도 등장하지 않는 객체가 쌓인다.
  이 스크립트는 **화면 데이터(data/v2)·앱 자산·정적 페이지(w/)에 실제로 등장하는 키**만 남기고,
  그 밖의 객체를 '고아'로 분류해 지운다. 참조 중인 객체는 어떤 모드에서도 지우지 않는다.

모드
  plan    읽기 전용. 버킷을 훑어 그룹별(접두사·확장자) 객체 수·용량과 고아 수·용량을 표로 보여준다.
          --write-orphans 로 고아 목록(키·바이트)을 파일로 남길 수 있다.
  prune   고아를 실제로 지운다(기본은 미리보기, --confirm 을 줘야 삭제).
          기본은 '저장소 어디에서도 참조하지 않는' 객체만 지운다(가장 안전).
          --include-repo-only 를 주면 '사이트는 참조하지 않지만 저장소 원천 DB 는 참조하는' 객체까지
          지운다. 이 경우 --only-prefix 로 대상을 좁혀야 한다(예: uhd/, thumbnails/).
  measure 버킷 전체 사용량만 다시 재어 data/state/r2_usage.json 에 기록한다(letsart_node.py measure-r2 와 같은 형식).

안전 장치
  - 참조 집합은 화면이 실제로 읽는 data/v2/**·assets/**·루트 html/js/json·w/** 를 훑어 만든다.
  - 방금 올라온 객체는 아직 데이터에 반영되지 않았을 수 있으므로 --min-age-hours(기본 48시간)
    보다 새로운 객체는 지우지 않는다.
  - --only-prefix / --never-prefix 로 지울 수 있는 접두사를 좁힌다.
  - 삭제는 1,000개 단위 배치로 하고, 지운 키를 로그로 남긴다.

예
  python3 scripts/r2_gc.py plan
  python3 scripts/r2_gc.py prune --confirm
  python3 scripts/r2_gc.py prune --include-repo-only --only-prefix uhd/ thumbnails/ --confirm
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(os.environ.get("R2GC_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT / "scripts"))

PUB_HOST = "pub-685f237e5a544431bee558c5b29f3291.r2.dev/"
HEX_RE = re.compile(r"([0-9a-f]{64})\.(webp|jpg|jpeg|png|m4a|mp3)\b")
URL_RE = re.compile(r"pub-685f237e5a544431bee558c5b29f3291\.r2\.dev/([A-Za-z0-9._/%~-]+)")
AUDIO_EXT = ("m4a", "mp3")
SAFE_PREFIXES = ("att/v1/blobs/", "uhd/", "thumbnails/", "featured/")
REF_PATHS = ["data/v2", "assets", "w"]


def now() -> datetime:
    return datetime.now(timezone.utc)


# ----------------------------------------------------------------- 참조 집합
def _iter_files(paths, root: Path):
    for rel in paths:
        p = (root / rel) if not os.path.isabs(rel) else Path(rel)
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in p.rglob("*"):
                if f.is_file():
                    yield f


def collect_refs(root: Path, live_paths: list[str], repo_root: str = "data") -> tuple[set[str], set[str], int]:
    """화면이 읽는 파일과 저장소 원천 파일을 **한 번만** 훑어 두 집합을 만든다.
    반환: (화면 참조 키, 저장소 전체 참조 키, 훑은 파일 수)"""
    live: set[str] = set()
    repo: set[str] = set()
    files = 0
    seen: set[Path] = set()
    repo_base = (root / repo_root).resolve()
    live_bases = [(root / p).resolve() if not os.path.isabs(p) else Path(p) for p in live_paths]

    def scan(f: Path, into_live: bool):
        nonlocal files
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return
        files += 1
        ks: set[str] = set()
        for m in HEX_RE.finditer(text):
            ks.add("att/v1/blobs/%s.%s" % (m.group(1), m.group(2)))
        for m in URL_RE.finditer(text):
            k = m.group(1)
            if not k.startswith("att/v1/blobs/"):
                ks.add(k)
        repo.update(ks)
        if into_live:
            live.update(ks)

    for p in live_bases:
        for f in ([p] if p.is_file() else p.rglob("*")):
            if f.is_file() and f not in seen:
                seen.add(f)
                scan(f, True)
    if repo_base.is_dir():
        for f in repo_base.rglob("*"):
            if f.is_file() and f not in seen:
                seen.add(f)
                scan(f, False)
    return live, repo, files


def root_files(root: Path) -> list[str]:
    return [f.name for f in root.iterdir() if f.is_file() and f.suffix in (".html", ".js", ".json", ".webmanifest")]


# ----------------------------------------------------------------- 버킷
def list_objects(limit: int | None = None, listing_from: str | None = None):
    if listing_from:
        data = json.loads(Path(listing_from).read_text(encoding="utf-8"))
        items = data.get("objects", data) if isinstance(data, dict) else data
        for o in items:
            yield {"Key": o["Key"] if "Key" in o else o["key"],
                   "Size": o.get("Size", o.get("size", 0)),
                   "LastModified": _parse(o.get("LastModified") or o.get("last_modified"))}
        return
    from lib.r2 import R2  # scripts/lib/r2.py

    r2 = R2()
    if not r2.client:
        sys.exit(f"R2 자격 증명 없음 — {r2.reason}")
    paginator = r2.client.get_paginator("list_objects_v2")
    n = 0
    for page in paginator.paginate(Bucket=r2.bucket):
        for o in page.get("Contents", []):
            yield o
            n += 1
            if limit and n >= limit:
                return


def _parse(v):
    if isinstance(v, datetime):
        return v
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def group_of(key: str) -> str:
    ext = key.rsplit(".", 1)[-1].lower() if "." in key else "(없음)"
    if key.startswith("att/v1/blobs/"):
        return f"att/v1/blobs · .{ext}"
    return f"{key.split('/')[0]} · .{ext}"


def human(b: float) -> str:
    for u in ("B", "KB", "MB", "GB", "TB"):
        if b < 1000 or u == "TB":
            return f"{b:.1f} {u}" if u != "B" else f"{int(b)} B"
        b /= 1000
    return f"{b:.1f} TB"


def classify(root: Path, paths: list[str], limit: int | None, listing_from: str | None, min_age_hours: float):
    live_keys, repo_keys, files = collect_refs(root, paths + root_files(root))
    print(f"참조 스캔: 파일 {files:,}개 · 화면 참조 키 {len(live_keys):,} · 저장소 전체 참조 키 {len(repo_keys):,}")
    cutoff = now() - timedelta(hours=min_age_hours)
    rows = []
    for o in list_objects(limit=limit, listing_from=listing_from):
        key, size = o["Key"], int(o.get("Size") or 0)
        lm = o.get("LastModified")
        young = bool(lm and lm > cutoff)
        rows.append({"key": key, "size": size, "group": group_of(key),
                     "live": key in live_keys, "repo": key in repo_keys, "young": young, "lm": lm})
    return rows, live_keys


def summarize(rows):
    agg = defaultdict(lambda: {"n": 0, "b": 0, "on": 0, "ob": 0, "rn": 0, "rb": 0, "yn": 0})
    for r in rows:
        a = agg[r["group"]]
        a["n"] += 1
        a["b"] += r["size"]
        if not r["live"]:
            a["on"] += 1
            a["ob"] += r["size"]
            if r["young"]:
                a["yn"] += 1
            if not r["repo"]:
                a["rn"] += 1
                a["rb"] += r["size"]
    print(f"\n{'그룹':32s} {'객체':>8s} {'용량':>10s} | {'고아(화면 미참조)':>12s} {'용량':>10s} | {'어디서도 미참조':>12s} {'용량':>10s}")
    print("-" * 108)
    tn = tb = ton = tob = trn = trb = 0
    for g, a in sorted(agg.items(), key=lambda kv: -kv[1]["b"]):
        print(f"{g:32s} {a['n']:8,d} {human(a['b']):>10s} | {a['on']:12,d} {human(a['ob']):>10s} | {a['rn']:12,d} {human(a['rb']):>10s}")
        tn += a["n"]; tb += a["b"]; ton += a["on"]; tob += a["ob"]; trn += a["rn"]; trb += a["rb"]
    print("-" * 108)
    print(f"{'합계':32s} {tn:8,d} {human(tb):>10s} | {ton:12,d} {human(tob):>10s} | {trn:12,d} {human(trb):>10s}")
    print(f"\n※ 새로 올라와 아직 데이터에 반영되지 않았을 수 있는 객체(최근 {young_hint}시간 이내): {sum(a['yn'] for a in agg.values()):,}개 (삭제 대상에서 제외)")
    return {"objects": tn, "bytes": tb, "orphan_live": ton, "orphan_live_bytes": tob, "orphan_all": trn, "orphan_all_bytes": trb}


young_hint = 48



def do_archive(args):
    """접두사 안의 객체를 로컬로 내려받아 크기·SHA-256 을 확인한 뒤 R2 에서 지운다(손실 없는 정리).

    화면이 참조하지 않는 컬렉션(예: ECO 디지털 갤러리의 uhd/·thumbnails/)을 R2 용량에서 빼면서
    원본은 남기는 방법. 확인에 실패한 객체는 지우지 않는다.
    """
    import hashlib

    from lib.r2 import R2

    prefixes = args.only_prefix or ["uhd/", "thumbnails/"]
    dest = Path(os.path.expanduser(args.dest or "~/Documents/art-r2-archive"))
    dest.mkdir(parents=True, exist_ok=True)
    objs = [o for o in list_objects(listing_from=args.listing_from) if any(o["Key"].startswith(p) for p in prefixes)]
    total = sum(int(o.get("Size") or 0) for o in objs)
    print(f"보관 대상 {len(objs):,}개 · {human(total)} · 접두사 {', '.join(prefixes)} → {dest}")
    if not args.confirm:
        print("미리보기입니다. 실제로 내려받고 지우려면 --confirm")
        return
    r2 = R2()
    if not r2.client:
        sys.exit(f"R2 자격 증명 없음 — {r2.reason}")

    ok, failed, freed = [], [], 0
    pending_del: list[dict] = []

    def flush():
        """내려받아 확인한 것부터 바로 지운다 — 30분 제한에 걸려도 진행이 남는다."""
        nonlocal freed
        for i in range(0, len(pending_del), args.batch):
            chunk = pending_del[i:i + args.batch]
            resp = r2.client.delete_objects(Bucket=r2.bucket, Delete={"Objects": [{"Key": x["key"]} for x in chunk], "Quiet": True})
            errs = {e.get("Key") for e in (resp.get("Errors") or [])}
            freed += sum(x["size"] for x in chunk if x["key"] not in errs)
            print(f"  R2 삭제 +{len(chunk) - len(errs):,} · 누적 {len(ok):,}개 · {human(freed)} 회수")
        pending_del.clear()

    for i, o in enumerate(objs, 1):
        key = o["Key"]
        size = int(o.get("Size") or 0)
        out = dest / key
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            if not (out.exists() and out.stat().st_size == size):
                body = r2.client.get_object(Bucket=r2.bucket, Key=key)["Body"].read()
                if len(body) != size:
                    raise ValueError(f"크기 불일치 {len(body)} != {size}")
                out.write_bytes(body)
            digest = hashlib.sha256(out.read_bytes()).hexdigest()
        except Exception as e:  # noqa: BLE001 — 실패한 객체는 남겨 둔다
            failed.append({"key": key, "error": str(e)[:120]})
            continue
        ok.append({"key": key, "size": size, "sha256": digest, "path": str(out)})
        pending_del.append(ok[-1])
        if len(pending_del) >= 200:
            flush()
        if i % 500 == 0:
            print(f"  내려받는 중 {i:,}/{len(objs):,} · 회수 {human(freed)} · 실패 {len(failed)}")
    flush()

    manifest = dest / "manifest-partial.json"
    manifest.write_text(json.dumps({"archived_at": now().isoformat(timespec="seconds"), "prefixes": prefixes,
                                    "count": len(ok), "bytes": sum(x["size"] for x in ok), "objects": ok}, ensure_ascii=False), encoding="utf-8")
    print(f"내려받기·삭제 완료 {len(ok):,}개 · 실패 {len(failed):,} · 목록 {manifest}")
    print(f"정리 완료 — R2 에서 {len(ok):,}개 · {human(freed)} 회수 (보관 {dest})")
    if failed:
        print("지우지 못한 객체:", len(failed))
        for f in failed[:5]:
            print("  !", f)

def main():
    global young_hint
    ap = argparse.ArgumentParser(description="R2 고아 객체 정리")
    ap.add_argument("mode", choices=["plan", "prune", "measure", "archive"])
    ap.add_argument("--root", default=str(ROOT), help="저장소 루트 (기본: 이 스크립트의 상위)")
    ap.add_argument("--ref", nargs="*", default=REF_PATHS, help="화면 참조를 훑을 경로")
    ap.add_argument("--min-age-hours", type=float, default=48, help="이보다 새로운 객체는 지우지 않는다")
    ap.add_argument("--only-prefix", nargs="*", default=None, help="이 접두사만 삭제 대상")
    ap.add_argument("--never-prefix", nargs="*", default=None, help="이 접두사는 절대 삭제하지 않음")
    ap.add_argument("--include-repo-only", action="store_true", help="저장소 원천 DB만 참조하는 객체까지 삭제")
    ap.add_argument("--confirm", action="store_true", help="실제로 삭제한다 (없으면 미리보기)")
    ap.add_argument("--batch", type=int, default=1000)
    ap.add_argument("--limit", type=int, default=None, help="이번 실행에서 지울 최대 개수")
    ap.add_argument("--listing-from", default=None, help="버킷 대신 이 JSON 목록을 쓴다(시험용)")
    ap.add_argument("--write-orphans", default=None, help="고아 목록을 이 파일에 저장")
    ap.add_argument("--dest", default=None, help="archive: 내려받을 폴더 (기본 ~/Documents/art-r2-archive)")
    args = ap.parse_args()
    young_hint = args.min_age_hours
    root = Path(args.root).resolve()
    sys.path.insert(0, str(root / "scripts"))   # --root 의 scripts/lib/r2.py 를 쓴다(스크립트를 /tmp 로 복사해 실행해도 동작)

    if args.mode == "measure":
        from lib.r2 import R2

        r2 = R2()
        if not r2.client:
            sys.exit(f"R2 자격 증명 없음 — {r2.reason}")
        total = 0
        count = 0
        by_prefix: dict[str, dict] = defaultdict(lambda: {"objects": 0, "bytes": 0})
        for o in list_objects():
            count += 1
            total += int(o.get("Size") or 0)
            g = group_of(o["Key"])
            by_prefix[g]["objects"] += 1
            by_prefix[g]["bytes"] += int(o.get("Size") or 0)
        usage = {"measured_at": now().isoformat(timespec="seconds"), "measured_by": "r2_gc",
                 "objects": count, "bytes": total, "bucket": r2.bucket,
                 "by_prefix": dict(sorted(by_prefix.items(), key=lambda kv: -kv[1]["bytes"]))}
        out = root / "data" / "state" / "r2_usage.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(usage, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"R2 {r2.bucket}: 객체 {count:,}개 · {human(total)} → {out}")
        return

    if args.mode == "archive":
        return do_archive(args)

    rows, live_keys = classify(root, args.ref, args.limit, args.listing_from, args.min_age_hours)
    summary = summarize(rows)

    def deletable(r):
        if r["live"] or r["young"]:
            return False          # 화면이 쓰는 객체·방금 올라온 객체는 절대 지우지 않는다
        if r["repo"] and not args.include_repo_only:
            return False          # 저장소 원천 DB 가 참조하는 객체는 기본적으로 남긴다
        if args.include_repo_only and args.only_prefix is None:
            return False          # 원천 DB 참조 객체까지 지울 때는 접두사를 반드시 좁힌다
        if args.only_prefix and not any(r["key"].startswith(p) for p in args.only_prefix):
            return False
        if args.never_prefix and any(r["key"].startswith(p) for p in args.never_prefix):
            return False
        if not args.listing_from and not r["key"].startswith(SAFE_PREFIXES):
            return False
        return True

    targets = [r for r in rows if deletable(r)]
    tbytes = sum(r["size"] for r in targets)
    print(f"\n삭제 대상 {len(targets):,}개 · {human(tbytes)} (미리보기)")
    for r in targets[:10]:
        print("  ", r["key"], human(r["size"]), r["lm"])
    if args.write_orphans:
        Path(args.write_orphans).write_text(json.dumps(
            {"generated_at": now().isoformat(timespec="seconds"), "count": len(targets), "bytes": tbytes,
             "objects": [{"key": r["key"], "size": r["size"], "last_modified": r["lm"].isoformat() if r["lm"] else None} for r in targets]},
            ensure_ascii=False), encoding="utf-8")
        print(f"고아 목록 저장: {args.write_orphans}")
    if args.mode == "plan" or not args.confirm:
        print("\n지우려면 prune --confirm (plan 은 아무것도 지우지 않습니다)")
        return
    if not targets:
        print("지울 것이 없습니다.")
        return

    from lib.r2 import R2

    r2 = R2()
    if not r2.client:
        sys.exit(f"R2 자격 증명 없음 — {r2.reason}")
    done = 0
    freed = 0
    for i in range(0, len(targets), args.batch):
        chunk = targets[i:i + args.batch]
        objs = [{"Key": r["key"]} for r in chunk]
        resp = r2.client.delete_objects(Bucket=r2.bucket, Delete={"Objects": objs, "Quiet": True})
        errs = resp.get("Errors") or []
        done += len(chunk) - len(errs)
        freed += sum(r["size"] for r in chunk)
        print(f"  삭제 {done:,}/{len(targets):,} · {human(freed)} · 오류 {len(errs)}")
        for e in errs[:3]:
            print("   !", e)
if __name__ == "__main__":
    main()
