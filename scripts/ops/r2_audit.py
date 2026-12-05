#!/usr/bin/env python3
"""
R2 저장소 점검 (읽기 전용 — 아무것도 지우지 않는다).

  python3 scripts/ops/r2_audit.py            # 요약만
  python3 scripts/ops/r2_audit.py --list 50  # 사이트·원장이 가리키지 않는 큰 객체 50개

하는 일
  1) 버킷의 모든 객체(키·크기)를 나열한다.
  2) 저장소의 data/·w/·assets/ 안 텍스트에서 R2 키(att/v1/blobs/<해시>.<확장자>, uhd/…, thumbnails/…)를 모두 찾는다.
  3) 어디에서도 가리키지 않는 '고아' 객체와 형식별 용량, JPG→WebP 로 줄이면 얼마나 줄지(추정)를 보고한다.
결과: data/state/r2_audit.json (요약) — 삭제·재압축은 이 보고를 본 뒤 별도 스크립트로 한다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import r2 as r2lib  # noqa: E402

HEX_RE = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")  # 원장은 키가 아니라 sha256 해시만 적는다 (키 = att/v1/blobs/<해시>.<확장자>)
KEY_RE = re.compile(r"(att/v1/blobs/[0-9a-f]{64}\.[a-z0-9]+|uhd/[A-Za-z0-9_./%-]+\.[a-z0-9]+|thumbnails/[A-Za-z0-9_./%-]+\.[a-z0-9]+|featured/[A-Za-z0-9_./%-]+\.[a-z0-9]+)")


def referenced() -> set[str]:
    refs: set[str] = set()
    for base in ("data", "w", "assets", "sw.js", "index.html"):
        p = ROOT / base
        files = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file() and f.suffix in (".json", ".jsonl", ".html", ".js", ".css")] if p.exists() else []
        for f in files:
            if "r2_audit" in f.name or f.name == "r2_usage.json":
                continue
            try:
                txt = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for m in KEY_RE.findall(txt):
                refs.add(m)
            for m in HEX_RE.findall(txt):
                refs.add("sha:" + m)
    return refs


def is_ref_sha(key: str, refs: set[str]) -> bool:
    return key.startswith("att/v1/blobs/") and "sha:" + key.rsplit("/", 1)[-1].split(".")[0] in refs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", type=int, default=0)
    a = ap.parse_args()
    r = r2lib.R2()
    if not r.available:
        sys.exit("R2 를 쓸 수 없습니다: " + str(r.reason))
    objs = []
    token = None
    while True:
        kw = {"Bucket": r.bucket, "MaxKeys": 1000}
        if token:
            kw["ContinuationToken"] = token
        resp = r.client.list_objects_v2(**kw)
        objs += [(o["Key"], o["Size"]) for o in resp.get("Contents", [])]
        if not resp.get("IsTruncated"):
            break
        token = resp["NextContinuationToken"]
    refs = referenced()
    by_kind = defaultdict(lambda: [0, 0])
    orphan = defaultdict(lambda: [0, 0])
    orphans = []
    for k, sz in objs:
        kind = (k.split("/")[0] if not k.startswith("att/") else "att") + " ." + k.rsplit(".", 1)[-1]
        by_kind[kind][0] += 1
        by_kind[kind][1] += sz
        if k not in refs and not is_ref_sha(k, refs):
            orphan[kind][0] += 1
            orphan[kind][1] += sz
            orphans.append((sz, k))
    tot = sum(s for _, s in objs)
    jpg = sum(s for k, s in objs if k.endswith((".jpg", ".jpeg", ".png")))
    summary = {
        "objects": len(objs), "bytes": tot, "referenced_keys_found": len(refs),
        "by_kind": {k: {"objects": v[0], "bytes": v[1]} for k, v in sorted(by_kind.items(), key=lambda x: -x[1][1])},
        "orphans": {k: {"objects": v[0], "bytes": v[1]} for k, v in sorted(orphan.items(), key=lambda x: -x[1][1])},
        "orphan_bytes": sum(v[1] for v in orphan.values()),
        "jpg_png_referenced_bytes": jpg, "est_saving_if_webp_bytes": int(jpg * 0.35),
    }
    (ROOT / "data/state").mkdir(parents=True, exist_ok=True)
    (ROOT / "data/state/r2_audit.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    gb = lambda b: f"{b / 1e9:.2f}GB"
    print(f"객체 {len(objs):,} · 총 {gb(tot)} · 사이트가 가리키는 키 {len(refs):,}")
    for k, v in summary["by_kind"].items():
        o = summary["orphans"].get(k, {"objects": 0, "bytes": 0})
        print(f"  {k:<18} {v['objects']:>7,}개 {gb(v['bytes']):>8}   (고아 {o['objects']:,}개 {gb(o['bytes'])})")
    print(f"고아 합계 {gb(summary['orphan_bytes'])} · JPG/PNG→WebP 절감 추정 {gb(summary['est_saving_if_webp_bytes'])}")
    for sz, k in sorted(orphans, reverse=True)[: a.list]:
        print(f"  {sz / 1e6:7.2f}MB {k}")


if __name__ == "__main__":
    main()
