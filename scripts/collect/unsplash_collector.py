#!/usr/bin/env python3
"""
Unsplash 사진 수집기 — 풍경(p-*)·오브제·일상·날씨·명절·분위기 테마와 통합 검색(주제 목록)에 쓰는 사진.

키: 환경변수 UNSPLASH_ACCESS_KEY (GitHub Actions 시크릿에만 있다 → CI 에서만 실행)

Unsplash API 가이드라인을 지킨다
  - 이미지는 images.unsplash.com 주소를 그대로 쓴다(핫링크, 저장·재업로드 안 함)
  - 사진마다 사진가 이름·프로필 링크와 Unsplash 링크(utm_source=letsart&utm_medium=referral)를 기록 → 화면에 'Photo by 이름 on Unsplash'
  - 사이트 목록에 올리는(=사용하는) 사진은 download_location 을 한 번 호출해 다운로드 이벤트를 알린다
    (호출 대기열은 data/state/<node>/unsplash_state.json 의 pending, 처리한 날짜는 data/enrich/unsplash_meta.json)
  - 요청 한도: 응답 헤더 X-Ratelimit-Remaining 을 보고 여유분(--reserve)을 남기고 멈춘다
    (데모 50회/시간 → 하루 실행마다 나눠 처리, 운영 승인 후에는 한 번에 더 많이)

  python3 scripts/collect/unsplash_collector.py --max-calls 45
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "collect"))
from lib import catalog  # noqa: E402

API = "https://api.unsplash.com"
UTM = "utm_source=letsart&utm_medium=referral"
UNSPLASH_HOME = f"https://unsplash.com/?{UTM}"
META = ROOT / "data/enrich/unsplash_meta.json"
UA = "LetsArt-Photo/1.0 (+https://github.com/pyw31337/art)"


def utm(url: str) -> str:
    if not url:
        return ""
    return url + ("&" if "?" in url else "?") + UTM


class Client:
    def __init__(self, key: str, max_calls: int, reserve: int):
        self.key, self.max_calls, self.reserve = key, max_calls, reserve
        self.calls, self.remaining, self.limit = 0, None, None

    def ok(self) -> bool:
        if self.calls >= self.max_calls:
            return False
        return self.remaining is None or self.remaining > self.reserve

    def get(self, path_or_url: str, params: dict | None = None):
        url = path_or_url if path_or_url.startswith("http") else API + path_or_url
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"Authorization": f"Client-ID {self.key}", "Accept-Version": "v1", "User-Agent": UA})
        self.calls += 1
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                h = r.headers
                if h.get("X-Ratelimit-Remaining") is not None:
                    self.remaining = int(h["X-Ratelimit-Remaining"])
                    self.limit = int(h.get("X-Ratelimit-Limit") or 0)
                return json.loads(r.read().decode("utf-8") or "null")
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):  # 한도 소진
                self.remaining = 0
            raise
        finally:
            time.sleep(0.4)


def record(p: dict, tid: str, topic: bool, q: str) -> dict:
    u, user = p.get("urls") or {}, p.get("user") or {}
    links = p.get("links") or {}
    title = (p.get("alt_description") or p.get("description") or "Unsplash photo").strip()
    title = title[:1].upper() + title[1:140]
    r = {"id": f"us_{p['id']}", "kind": "photo", "source": "unsplash", "title": title,
         "creator": user.get("name") or "Unsplash", "creator_url": utm((user.get("links") or {}).get("html") or ""),
         "license": "Unsplash License", "license_url": "https://unsplash.com/license",
         "source_url": utm(links.get("html") or ""), "unsplash_url": UNSPLASH_HOME,
         "credit": f"Photo by {user.get('name') or 'Unsplash'} on Unsplash",
         "download_location": links.get("download_location"),
         "img": (u.get("raw") or "") + "&w=2400&q=80&fm=jpg&fit=max", "thumb": u.get("small"),
         "w": 2400, "h": round(2400 * p["height"] / p["width"]), "grade": "pro", "orig_w": p["width"], "orig_h": p["height"],
         "desc_en": (p.get("description") or "")[:400], "harvested_at": catalog.now_iso()}
    if topic:
        r.update(themes=[], topics=[tid], topic_q=q)
    else:
        r["themes"] = [tid]
    return r


def queries() -> list[tuple[str, str, bool]]:
    """(테마 id, 검색어, 주제 테마 여부) — 주제 테마(오브제·일상·날씨·명절·분위기·장르)는 config/themes.json photo_q, 풍경은 사진 테마 검색어."""
    out = []
    try:
        cfg = json.loads((ROOT / "config/themes.json").read_text(encoding="utf-8"))
        for t in cfg.get("themes", []):
            for q in (t.get("photo_q") or [])[:2]:
                out.append((t["id"], q, True))
    except (OSError, ValueError):
        pass
    from photo_collector import PHOTO_THEMES  # noqa: E402
    for row in PHOTO_THEMES:
        if row[5]:
            out.append((row[0], row[5], False))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node")
    ap.add_argument("--max-calls", type=int, default=45, help="이번 실행 최대 API 호출 수 (데모 키는 시간당 50회)")
    ap.add_argument("--reserve", type=int, default=3, help="남겨 둘 요청 수")
    ap.add_argument("--per-query", type=int, default=30)
    ap.add_argument("--pings-only", action="store_true", help="새 검색 없이 다운로드 알림·예전 사진 보강만 (매시간 실행용)")
    ap.add_argument("--max-pending", type=int, default=300, help="알림 대기열이 이보다 많으면 새 검색을 쉬고 알림부터")
    a = ap.parse_args()
    key = os.environ.get("UNSPLASH_ACCESS_KEY", "").strip()
    if not key:
        print("[unsplash] UNSPLASH_ACCESS_KEY 가 없어 건너뜁니다.")
        return
    node = catalog.current_node(a.node)
    state_path = catalog.state_dir(node) / "unsplash_state.json"
    state = catalog.load_json(state_path, {}) or {}
    meta = catalog.load_json(META, {}) or {}
    ledger = catalog.node_dir(node) / "photos.jsonl"
    known, old = set(), []
    for n in catalog.all_nodes_on_disk():
        for r in catalog.read_ledger(catalog.node_dir(n) / "photos.jsonl"):
            if r.get("source") == "unsplash":
                known.add(r["id"])
                if not r.get("download_location") and r["id"] not in meta:
                    old.append(r["id"])
    pending = state.setdefault("pending", {})  # 사진 id → download_location
    c = Client(key, a.max_calls, a.reserve)
    stat = {"search": 0, "new": 0, "ping": 0, "backfill": 0}
    by_theme: dict[str, int] = {}

    def ping_some(share: int):
        for pid in list(pending)[:share]:
            if not c.ok():
                return
            try:
                c.get(pending[pid])
                meta.setdefault(pid, {})["dl"] = catalog.now_iso()[:10]
                stat["ping"] += 1
            except Exception as e:  # noqa: BLE001
                print(f"  ! ping {pid}: {e}", file=sys.stderr)
                if c.remaining == 0:
                    return
            pending.pop(pid, None)

    # 1) 이전에 사용 중인데 알리지 못한 다운로드 이벤트부터 (대기열의 절반까지)
    ping_some(max(1, a.max_calls // 3))
    # 2) 새 검색 — 테마를 돌아가며 (커서: 테마·검색어별 다음 쪽)
    qs = [] if (a.pings_only or len(pending) > a.max_pending) else queries()
    start = int(state.get("rr", 0)) % max(1, len(qs))
    order = qs[start:] + qs[:start]
    used = 0
    for tid, q, topic in order:
        if not c.ok() or c.calls >= a.max_calls * 2 // 3:
            break
        cur = state.setdefault("q", {}).setdefault(f"{tid}|{q}", {"page": 1})
        if cur.get("done"):
            used += 1
            continue
        try:
            d = c.get("/search/photos", {"query": q, "orientation": "landscape", "per_page": 30, "page": cur["page"], "content_filter": "high"})
        except Exception as e:  # noqa: BLE001
            print(f"  ! search {q}: {e}", file=sys.stderr)
            break
        stat["search"] += 1
        used += 1
        rows = []
        for p in d.get("results") or []:
            pid = f"us_{p['id']}"
            if pid in known or not p.get("width") or p["width"] < 1600 or p["width"] / max(1, p["height"]) < 1.25:
                continue
            r = record(p, tid, topic, q)
            rows.append(r)
            known.add(pid)
            if r.get("download_location"):
                pending[pid] = r["download_location"]
            if len(rows) >= a.per_query:
                break
        catalog.append_ledger(ledger, rows)
        stat["new"] += len(rows)
        by_theme[tid] = by_theme.get(tid, 0) + len(rows)
        cur["page"] += 1
        cur["done"] = cur["page"] > min(int(d.get("total_pages") or 1), 10)
    if qs:
        state["rr"] = (start + used) % max(1, len(qs))
    # 3) 예전에 받은 사진: 사진가 프로필 링크·download_location 채우기 → 다운로드 이벤트 대기열
    for pid in old:
        if not c.ok() or c.calls >= a.max_calls - max(3, a.max_calls // 6):
            break
        try:
            p = c.get(f"/photos/{pid[3:]}")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                meta[pid] = {"gone": catalog.now_iso()[:10]}
                continue
            break
        except Exception:  # noqa: BLE001
            break
        user = p.get("user") or {}
        meta[pid] = {"creator": user.get("name"), "creator_url": utm((user.get("links") or {}).get("html") or "")}
        dl = (p.get("links") or {}).get("download_location")
        if dl:
            pending[pid] = dl
        stat["backfill"] += 1
    # 4) 남은 호출로 다운로드 이벤트
    ping_some(len(pending))
    catalog.save_json(state_path, state)
    catalog.save_json(META, dict(sorted(meta.items())))
    print(f"[unsplash] 호출 {c.calls}회 (한도 {c.limit}/시간, 남음 {c.remaining}) · 검색 {stat['search']} · 신규 {stat['new']}장 "
          f"{by_theme} · 예전 사진 보강 {stat['backfill']} · 다운로드 알림 {stat['ping']} · 대기 {len(pending)}")


if __name__ == "__main__":
    main()
