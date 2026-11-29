#!/usr/bin/env python3
"""
명화 해설 영상 수집 (YouTube) — data/media/channels.json 의 채널을 수집한다.

  - API 키 없이: 채널 RSS 로 최근 영상 15개씩 (매일 돌리면 신규 영상이 계속 쌓인다)
  - YOUTUBE_API_KEY 가 있으면: 채널 전체 업로드 목록 (YouTube Data API v3 무료 할당 10,000 유닛/일,
    업로드 목록 50개당 1유닛 → 채널 10개 × 영상 1,000개도 하루 200유닛 수준)

결과: data/media/youtube_videos.json  {video_id: {title, channel, channel_id, published, description}}
작품·작가와의 연결은 빌드(build_site_data.py)에서 제목 매칭으로 만든다.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402

CH = ROOT / "data/media/channels.json"
OUT = ROOT / "data/media/youtube_videos.json"
UA = "Mozilla/5.0 LetsArt-Media/2.0 (+https://github.com/pyw31337/art)"
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "media": "http://search.yahoo.com/mrss/"}


def http(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def resolve_channel_id(handle: str, key: str | None) -> str | None:
    if key:
        r = json.loads(http("https://www.googleapis.com/youtube/v3/channels?" + urllib.parse.urlencode({"part": "id", "forHandle": handle, "key": key})))
        items = r.get("items") or []
        return items[0]["id"] if items else None
    html = http("https://www.youtube.com/" + urllib.parse.quote(handle)).decode("utf-8", "ignore")
    m = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"', html) or re.search(r'"channelId":"(UC[\w-]{22})"', html)
    return m.group(1) if m else None


def via_rss(cid: str) -> list[dict]:
    root = ET.fromstring(http(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"))
    out = []
    for e in root.findall("a:entry", NS):
        g = e.find("media:group", NS)
        out.append({"id": e.findtext("yt:videoId", namespaces=NS), "title": e.findtext("a:title", namespaces=NS),
                    "published": e.findtext("a:published", namespaces=NS),
                    "description": (g.findtext("media:description", namespaces=NS) if g is not None else "") or ""})
    return out


def via_api(cid: str, key: str, max_pages: int) -> list[dict]:
    playlist = "UU" + cid[2:]
    out, token = [], None
    for _ in range(max_pages):
        q = {"part": "snippet", "playlistId": playlist, "maxResults": 50, "key": key}
        if token:
            q["pageToken"] = token
        r = json.loads(http("https://www.googleapis.com/youtube/v3/playlistItems?" + urllib.parse.urlencode(q)))
        for it in r.get("items", []):
            sn = it["snippet"]
            vid = (sn.get("resourceId") or {}).get("videoId")
            if vid:
                out.append({"id": vid, "title": sn.get("title"), "published": sn.get("publishedAt"), "description": sn.get("description") or ""})
        token = r.get("nextPageToken")
        if not token:
            break
        time.sleep(0.2)
    return out


def main():
    key = os.environ.get("YOUTUBE_API_KEY")
    cfg = catalog.load_json(CH, {"channels": []})
    videos = catalog.load_json(OUT, {}) or {}
    changed_cfg = False
    for ch in cfg["channels"]:
        if ch.get("platform") != "youtube":
            continue
        try:
            if not ch.get("channel_id"):
                ch["channel_id"] = resolve_channel_id(ch["handle"], key)
                changed_cfg = True
            if not ch["channel_id"]:
                print(f"  ! {ch['name']} ({ch['handle']}): 채널을 찾지 못함 — handle 을 확인하세요")
                continue
            items = via_api(ch["channel_id"], key, 40) if key else via_rss(ch["channel_id"])
            new = 0
            for v in items:
                if v["id"] and v["id"] not in videos:
                    new += 1
                videos[v["id"]] = {"title": v["title"], "channel": ch["name"], "channel_id": ch["channel_id"],
                                   "published": v["published"], "description": (v["description"] or "")[:600]}
            print(f"  {ch['name']}: {len(items)}개 확인 · 신규 {new}개 ({'API' if key else 'RSS'})")
        except Exception as e:  # noqa: BLE001
            print(f"  ! {ch['name']}: {e}", file=sys.stderr)
        time.sleep(1)
    if changed_cfg:
        catalog.save_json(CH, cfg)
    catalog.save_json(OUT, dict(sorted(videos.items())), indent=None)
    print(f"누적 영상 {len(videos):,}개")


if __name__ == "__main__":
    main()
