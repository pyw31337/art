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
import urllib.error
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


REASONS = {
    "accessNotConfigured": "Google Cloud 프로젝트에서 'YouTube Data API v3' 가 사용 설정되지 않았습니다 (API 및 서비스 → 라이브러리 → YouTube Data API v3 → 사용)",
    "SERVICE_DISABLED": "Google Cloud 프로젝트에서 'YouTube Data API v3' 가 사용 설정되지 않았습니다 (API 및 서비스 → 라이브러리 → YouTube Data API v3 → 사용)",
    "API_KEY_HTTP_REFERRER_BLOCKED": "키에 '웹사이트(HTTP 리퍼러) 제한'이 걸려 있어 서버에서 쓸 수 없습니다 → 애플리케이션 제한을 '없음'으로",
    "API_KEY_IP_ADDRESS_BLOCKED": "키에 'IP 주소 제한'이 걸려 있습니다 → 애플리케이션 제한을 '없음'으로",
    "API_KEY_SERVICE_BLOCKED": "키의 'API 제한' 목록에 YouTube Data API v3 가 없습니다 → 목록에 추가",
    "API_KEY_INVALID": "키 값이 잘못되었습니다 (복사할 때 공백·줄바꿈이 섞였는지 확인)",
    "keyInvalid": "키 값이 잘못되었습니다 (복사할 때 공백·줄바꿈이 섞였는지 확인)",
    "ACCESS_DENIED": "이 키는 YouTube Data API 를 쓸 권한이 없습니다 → ① 키를 만든 프로젝트에서 'YouTube Data API v3' 사용 설정 ② 키의 'API 제한'에 YouTube Data API v3 포함 ③ 그래도 안 되면 새 프로젝트에서 키를 새로 만들기",
    "forbidden": "이 키는 YouTube Data API 를 쓸 권한이 없습니다 → ① 키를 만든 프로젝트에서 'YouTube Data API v3' 사용 설정 ② 키의 'API 제한'에 YouTube Data API v3 포함 ③ 그래도 안 되면 새 프로젝트에서 키를 새로 만들기",
    "quotaExceeded": "오늘 무료 할당량(10,000 유닛)을 다 썼습니다 → 내일 자동 재개",
}


def api_error(e: urllib.error.HTTPError) -> str:
    """구글 API 오류 본문에서 원인을 뽑아 한국어로 설명한다 (키 값은 출력하지 않음)."""
    try:
        err = json.loads(e.read().decode("utf-8", "ignore")).get("error", {})
    except Exception:  # noqa: BLE001
        return f"HTTP {e.code}"
    codes = [x.get("reason") for x in err.get("errors", [])]
    codes += [d.get("reason") for d in err.get("details", []) if isinstance(d, dict)]
    for c in codes:
        if c in REASONS:
            return f"{REASONS[c]} [{c}]"
    return f"HTTP {e.code} {(err.get('message') or '')[:160]} {codes}"


def via_rss(cid: str) -> list[dict]:
    root = ET.fromstring(http(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"))
    out = []
    for e in root.findall("a:entry", NS):
        g = e.find("media:group", NS)
        out.append({"id": e.findtext("yt:videoId", namespaces=NS), "title": e.findtext("a:title", namespaces=NS),
                    "published": e.findtext("a:published", namespaces=NS),
                    "description": (g.findtext("media:description", namespaces=NS) if g is not None else "") or ""})
    return out


def via_api(cid: str, key: str, max_pages: int, known: set | None = None) -> list[dict]:
    """채널 전체 업로드 목록 (최신순). 이미 받은 영상만 나오는 쪽이 나오면 거기서 멈춘다 (할당량 절약)."""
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
        page_ids = [((it.get("snippet") or {}).get("resourceId") or {}).get("videoId") for it in r.get("items", [])]
        if known and page_ids and all(v in known for v in page_ids):
            break  # 여기부터는 이미 받은 영상
        if not token:
            break
        time.sleep(0.2)
    return out


def main():
    key = os.environ.get("YOUTUBE_API_KEY")
    cfg = catalog.load_json(CH, {"channels": []})
    videos = catalog.load_json(OUT, {}) or {}
    changed_cfg = False
    api_broken = ""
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
            mode = "RSS"
            if key and not api_broken:
                try:
                    items, mode = via_api(ch["channel_id"], key, 60, {k for k, v in videos.items() if v.get("channel_id") == ch["channel_id"]}), "API"
                except urllib.error.HTTPError as e:
                    why = api_error(e)
                    if e.code == 404 or "playlistNotFound" in why:
                        # 채널 하나의 문제(공개 업로드 목록이 없음 등) → 이 채널만 RSS 로, 다른 채널은 계속 API
                        print(f"  ! {ch['name']}: 업로드 목록을 찾지 못함 → 이 채널만 RSS 로 받습니다", file=sys.stderr)
                    else:
                        api_broken = why
                        print(f"  ! YouTube API 키 사용 불가: {api_broken} → 이번 실행은 RSS(채널별 최근 15개)로 대신합니다", file=sys.stderr)
            if mode == "RSS":
                items = via_rss(ch["channel_id"])
            new = 0
            for v in items:
                if v["id"] and v["id"] not in videos:
                    new += 1
                videos[v["id"]] = {"title": v["title"], "channel": ch["name"], "channel_id": ch["channel_id"],
                                   "published": v["published"], "description": (v["description"] or "")[:600]}
            print(f"  {ch['name']}: {len(items)}개 확인 · 신규 {new}개 ({mode})")
        except Exception as e:  # noqa: BLE001
            print(f"  ! {ch['name']}: {e}", file=sys.stderr)
        time.sleep(1)
    if changed_cfg:
        catalog.save_json(CH, cfg)
    catalog.save_json(OUT, dict(sorted(videos.items())), indent=None)
    print(f"누적 영상 {len(videos):,}개")


if __name__ == "__main__":
    main()
