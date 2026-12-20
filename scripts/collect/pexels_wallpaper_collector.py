#!/usr/bin/env python3
"""
Pexels 배경화면(Wallpaper) 수집기 — API 키 없이 공개 웹에서 고화질 배경화면 DB를 만든다.

Pexels 의 신규 API 키 발급이 중단되어 있어(2026-12), 공개 웹페이지에 서버가 함께 실어 주는
`<script id="__NEXT_DATA__">` JSON(또는 검색 페이지의 Next.js 데이터 JSON = 같은 내용)을 읽는다.
  - 페이지: https://www.pexels.com/ko-kr/discover/wallpapers/ · /ko-kr/search/<검색어>/?page=N
  - JSON:  props.pageProps.initialData.data[] (검색) / props.pageProps.newestPhotos.data[] (discover)
  - 항목: id, title/description/alt, photographer(user.first/last/slug), width/height(원본 해상도),
          colors/main_color, tags[], created_at, image(대표 CDN 주소)
  - 이미지는 Pexels 공개 CDN(images.pexels.com) 주소를 그대로 쓴다(핫링크, 저장 비용 0).
    https://images.pexels.com/photos/{id}/pexels-photo-{id}.jpeg?auto=compress&cs=tinysrgb&w=2400

수집 경로 3가지
  1) --input-dir DIR   이미 받아 둔 JSON 페이지(Next.js 데이터 JSON · __NEXT_DATA__ HTML 스냅샷)를 파싱해 원장에 적재.
                       이번 세션에서는 브라우저가 저장한 페이지를 이 경로로 적재했다.
  2) --web             Playwright(헤드리스 크롬)로 공개 페이지를 열어 __NEXT_DATA__ 를 읽는다(맥 노드·CI 증분용).
                       Playwright 가 없으면 안내와 설치 한 줄만 남기고 조용히 건너뛴다.
  3) --api             (선택·미래용) PEXELS_API_KEY 가 생기면 공식 API(v1/search, per_page=80)로도 적재.

분위기/테마 분류
  config/themes.json 의 group=="wallpaper" 테마(wp-*)의 wp_rx 규칙(제목·설명·태그)과 wp_lum_max(대표색 밝기)로
  분류한다. 테마에 하나도 안 맞는 사진(음식·기기 목업 등)은 배경화면 DB에 넣지 않는다.

원장·상태 (다른 수집기와 같은 규칙)
  data/catalog/<node>/photos.jsonl          행을 이어 쓴다 (catalog.append_ledger — 20MB마다 조각)
  data/state/<node>/pexels_wallpaper_state.json   검색어별 다음 쪽·완료 여부·마지막 실행

  # 저장해 둔 페이지 적재
  python3 scripts/collect/pexels_wallpaper_collector.py --input-dir /path/to/pages --node ci
  # 맥 노드/CI 에서 증분 수집 (Playwright)
  python3 scripts/collect/pexels_wallpaper_collector.py --web --per-query 2
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402

UA = "LetsArt-Wallpaper/1.0 (+https://github.com/pyw31337/art; Pexels public web pages)"
PEXELS = "https://www.pexels.com"
KO = PEXELS + "/ko-kr"
LICENSE_URL = PEXELS + "/license/"

# 증분 수집 검색어 — Pexels 검색은 'wallpaper' 가 배경화면 발견의 중심이고, 나머지는 분위기별 보강.
# (pastel 은 브라질 페이스트리 음식이 대부분이라 제외 — 파스텔은 aesthetic·wallpaper 결과에서 규칙으로 거른다)
WEB_QUERIES = [
    "wallpaper", "wallpaper 4k", "dark wallpaper", "black wallpaper", "space wallpaper",
    "galaxy wallpaper", "moon wallpaper", "night wallpaper", "minimal wallpaper", "abstract wallpaper",
    "nature wallpaper", "forest wallpaper", "mountain wallpaper", "ocean wallpaper", "sea wallpaper",
    "sunset wallpaper", "sky wallpaper", "flowers wallpaper", "city wallpaper", "architecture wallpaper",
    "aesthetic wallpaper", "pastel aesthetic", "winter wallpaper",
]

# 기기·목업 사진 — 배경화면이 아니라 제품 사진이므로 제목·대체텍스트로 제외
DEVICE_RX = re.compile(
    r"스마트폰|아이폰|안드로이드|휴대폰|휴대 전화|노트북|목업|\bsmartphone\b|\biphone\b|\bipad\b|\blaptop\b|\bmockup\b",
    re.I,
)
# 사람이 가득 찬 인물 사진은 기본 액자 배경에서 멀리 (태그로)
PORTRAIT_TAGS = {"인물", "초상화", "남자", "여자", "얼굴", "사람", "portrait", "people"}
# 위키미디어·NASA 사진과 섞일 때 정렬 기준이 될 품질 등급
GRADE = "pro"


# ------------------------------------------------------------------ 테마 설정
def wallpaper_themes() -> list[dict]:
    """config/themes.json 의 배경화면 테마(wp-*)."""
    cfg = catalog.load_json(ROOT / "config" / "themes.json", {}) or {}
    out = []
    for t in cfg.get("themes", []):
        if t.get("group") != "wallpaper" and not t.get("wallpaper"):
            continue
        if t.get("wallpaper_all"):
            continue
        rx = re.compile(t.get("wp_rx") or r"(?!x)x", re.I)
        out.append({"id": t["id"], "name": t.get("name", t["id"]), "rx": rx, "lum_max": t.get("wp_lum_max")})
    return out


def lum(main_color) -> float | None:
    try:
        r, g, b = [float(x) for x in (main_color or [])[:3]]
    except (TypeError, ValueError):
        return None
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def classify(attrs: dict, themes: list[dict], queries: set[str] | None = None) -> list[str]:
    """제목·설명·태그와 대표색 밝기로 배경화면 테마 id 목록을 고른다. 맞는 테마가 없으면 [] (DB에 넣지 않음)."""
    title = attrs.get("title") or ""
    alt = attrs.get("alt") or ""
    desc = attrs.get("description") or ""
    tags = [t.get("name") if isinstance(t, dict) else str(t) for t in (attrs.get("tags") or [])]
    if DEVICE_RX.search(title + " " + alt):
        return []
    if queries and queries <= {"pastel"}:  # 브라질 페이스트리 음식만 나온 검색어
        return []
    text = " ".join([title, alt, desc, " ".join(tags)]).lower()
    hits = [t["id"] for t in themes if t["rx"].search(text)]
    L = lum(attrs.get("main_color"))
    for t in themes:
        if t["id"] == "wp-dark" and t.get("lum_max") is not None and L is not None and L < t["lum_max"] and "wp-dark" not in hits:
            hits.append("wp-dark")
    # 초상화·사람 위주 사진은 배경화면에서 뒤로(제외하진 않고 태그로만)
    low = {x.lower() for x in tags}
    if low & PORTRAIT_TAGS and "wp-city" not in hits and "wp-dark" not in hits:
        return []
    return sorted(set(hits), key=lambda x: ([t["id"] for t in themes].index(x)))


# ------------------------------------------------------------------ 정규화
def clean(s: str | None) -> str:
    s = re.sub(r"\s+", " ", html_unescape(s or "")).strip()
    return s


def html_unescape(s: str) -> str:
    import html
    return html.unescape(s)


def orient_of(w: int, h: int) -> str:
    if w and h:
        if h >= w * 1.05:
            return "portrait"
        if w >= h * 1.05:
            return "landscape"
    return "square"


def good_size(w: int, h: int) -> bool:
    """배경화면용 해상도: 긴 변 1920px+, 짧은 변 900px+ (4K 세로 폰 배경 포함)."""
    try:
        w, h = int(w), int(h)
    except (TypeError, ValueError):
        return False
    return max(w, h) >= 1920 and min(w, h) >= 900


def image_urls(pid: int | str, attrs: dict | None = None) -> tuple[str, str]:
    """Pexels CDN 주소 — 파일 확장자가 사진마다 다르다(.jpeg 대부분, 일부 .png) → 응답의 image.large 기본 주소를 쓰고 폭만 바꾼다."""
    im = (attrs or {}).get("image") or {}
    src = im.get("large") or im.get("medium") or im.get("small") or ""
    base = src.split("?")[0] if src else f"https://images.pexels.com/photos/{pid}/pexels-photo-{pid}.jpeg"
    return (f"{base}?auto=compress&cs=tinysrgb&w=2400", f"{base}?auto=compress&cs=tinysrgb&w=600")


def normalize(attrs: dict, themes: list[dict], queries: set[str] | None = None) -> dict | None:
    """Pexels 웹 사진 attributes → 렛츠아트 사진 원장 행. 배경화면에 맞지 않으면 None."""
    pid = attrs.get("id")
    w, h = attrs.get("width"), attrs.get("height")
    if not pid or not good_size(w, h):
        return None
    hits = classify(attrs, themes, queries)
    if not hits:
        return None
    user = attrs.get("user") or {}
    who = clean(" ".join([user.get("first_name") or "", user.get("last_name") or ""])) or "Pexels"
    slug = user.get("slug") or ""
    img, thumb = image_urls(pid, attrs)
    ww = 2400
    title = clean(attrs.get("title")) or clean(attrs.get("alt")) or clean(attrs.get("description"))[:80] or f"Pexels 배경화면 {pid}"
    tags = [clean(t.get("name") if isinstance(t, dict) else str(t)) for t in (attrs.get("tags") or [])]
    tags = [t for t in dict.fromkeys(tags) if t][:24]
    colors = [c for c in (attrs.get("colors") or []) if isinstance(c, str)][:6]
    return {
        "id": f"px_{pid}", "kind": "photo", "source": "pexels", "title": title[:140], "creator": who[:120],
        "creator_url": f"{KO}/@{slug}/" if slug else "",
        "license": "Pexels License", "license_url": LICENSE_URL,
        "source_url": f"{KO}/photo/{pid}/",
        "img": img, "thumb": thumb, "w": ww, "h": round(ww * int(h) / int(w)),
        "orig_w": int(w), "orig_h": int(h), "grade": GRADE,
        "desc_ko": clean(attrs.get("description") or attrs.get("alt"))[:400],
        "tags": tags, "colors": colors, "main_color": attrs.get("main_color") or [],
        "orient": orient_of(int(w), int(h)), "wallpaper": True,
        "themes": hits, "collection": "pexels-wallpapers",
        "px_created": (attrs.get("created_at") or "")[:10],
        "harvested_at": catalog.now_iso(),
    }


# ------------------------------------------------------------------ 원장 읽기
def load_known(known_themes: list[str]) -> set[str]:
    known = set()
    for node in catalog.all_nodes_on_disk():
        for r in catalog.read_ledger(catalog.node_dir(node) / "photos.jsonl"):
            known.add(r.get("id"))
    return known


# ------------------------------------------------------------------ 입력: 저장된 페이지 파싱
def _page_items(doc) -> list[dict]:
    """Next.js 데이터 JSON / __NEXT_DATA__ / 축약 {items} → Pexels 사진 attributes 목록."""
    if isinstance(doc, dict) and isinstance(doc.get("items"), list) and "pageProps" not in doc:
        return [it.get("attributes") if isinstance(it, dict) and "attributes" in it else it for it in doc["items"]]
    pp = ((doc.get("props") or {}).get("pageProps") or {}) if isinstance(doc, dict) else {}
    if not pp and isinstance(doc, dict) and isinstance(doc.get("pageProps"), dict):
        pp = doc["pageProps"]
    for key in ("initialData", "newestPhotos"):
        d = pp.get(key)
        if isinstance(d, dict) and isinstance(d.get("data"), list):
            return [it.get("attributes") for it in d["data"] if isinstance(it, dict)]
    # 검색 페이지 HTML 안의 __NEXT_DATA__
    return []


def parse_input_file(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    if path.suffix.lower() in (".html", ".htm") or "__NEXT_DATA__" in text:
        m = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', text, re.S)
        if not m:
            return []
        return _page_items(json.loads(m.group(1)))
    doc = json.loads(text)
    return _page_items(doc)


def queries_from_path(path: Path) -> set[str]:
    m = re.match(r"([a-z0-9_-]+)_p(\d+)", path.stem)
    return {m.group(1)} if m else set()


def ingest(items: list[dict], themes: list[dict], known: set[str], queries: set[str] | None = None) -> tuple[list[dict], dict]:
    rows, skip = [], {"size": 0, "theme": 0, "dup": 0}
    for attrs in items:
        if not isinstance(attrs, dict):
            continue
        r = normalize(attrs, themes, queries)
        if r is None:
            # 이유 구분(진단용)
            if not good_size(attrs.get("width") or 0, attrs.get("height") or 0):
                skip["size"] += 1
            else:
                skip["theme"] += 1
            continue
        if r["id"] in known:
            skip["dup"] += 1
            continue
        known.add(r["id"])
        rows.append(r)
    return rows, skip


# ------------------------------------------------------------------ 입력: Playwright (키 없는 증분 수집)
def fetch_web(node: str, state: dict, themes: list[dict], known: set[str], per_query: int, ledger: Path) -> int:
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        print("[pexels-wp] Playwright 가 없어 --web 수집을 건너뜁니다. (설치: python3 -m pip install playwright && python3 -m playwright install chromium)")
        return 0
    qstate = state.setdefault("web", {}).setdefault("queries", {})
    total = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-blink-features=AutomationControlled"])
        ctx = browser.new_context(locale="ko-KR", user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"))
        page = ctx.new_page()
        for q in WEB_QUERIES:
            cur = qstate.setdefault(q, {"page": 1, "done": False, "last": None})
            if cur.get("done"):
                continue
            for _ in range(max(0, per_query)):
                url = f"{KO}/search/{urllib.parse.quote(q)}/?page={cur['page']}"
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=45000)
                    page.wait_for_timeout(1500)
                    raw = page.evaluate("() => { const e = document.getElementById('__NEXT_DATA__'); return e ? e.textContent : ''; }")
                    if not raw:
                        print(f"  ! {q} p{cur['page']}: __NEXT_DATA__ 없음 (차단·변경?)")
                        break
                    doc = json.loads(raw)
                    pp = ((doc.get("props") or {}).get("pageProps") or {})
                    init = pp.get("initialData") or {}
                    items = [it.get("attributes") for it in (init.get("data") or []) if isinstance(it, dict)]
                    if not items:
                        cur["done"] = True
                        break
                    rows, skip = ingest(items, themes, known, {q})
                    catalog.append_ledger(ledger, rows)
                    total += len(rows)
                    pag = init.get("pagination") or {}
                    cur["page"] = int(pag.get("current_page") or cur["page"]) + 1
                    cur["last"] = catalog.now_iso()
                    cur["done"] = cur["page"] > int(pag.get("total_pages") or 1)
                    print(f"  {q} p{cur['page'] - 1}: +{len(rows)} (중복 {skip['dup']} · 크기 {skip['size']} · 테마없음 {skip['theme']})")
                    if cur["done"]:
                        break
                except Exception as e:  # noqa: BLE001
                    print(f"  ! {q}: {type(e).__name__} {str(e)[:100]}")
                    break
        browser.close()
    return total


# ------------------------------------------------------------------ 입력: 공식 API (키가 생기면)
def fetch_api(node: str, state: dict, themes: list[dict], known: set[str], per_query: int, ledger: Path) -> int:
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key:
        print("[pexels-wp] PEXELS_API_KEY 없음 — --api 건너뜀")
        return 0
    import urllib.request
    qstate = state.setdefault("api", {}).setdefault("queries", {})
    total = 0
    for q in WEB_QUERIES:
        cur = qstate.setdefault(q, {"page": 1, "done": False})
        if cur.get("done"):
            continue
        for _ in range(max(0, per_query)):
            url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
                {"query": q, "per_page": 80, "page": cur["page"], "locale": "ko-KR"})
            try:
                req = urllib.request.Request(url, headers={"Authorization": key, "User-Agent": UA})
                with urllib.request.urlopen(req, timeout=40) as r:
                    d = json.loads(r.read().decode("utf-8"))
            except Exception as e:  # noqa: BLE001
                print(f"  ! api {q}: {e}")
                break
            items = []
            for p in d.get("photos") or []:
                src = p.get("src") or {}
                items.append({
                    "id": p.get("id"), "width": p.get("width"), "height": p.get("height"),
                    "title": p.get("alt") or "", "description": p.get("alt") or "", "alt": p.get("alt") or "",
                    "colors": [], "main_color": [],
                    "tags": [{"name": t.get("title")} for t in (p.get("tags") or p.get("tags_list") or []) if isinstance(t, dict)],
                    "user": {"first_name": (p.get("photographer") or "").split(" ")[0], "last_name": " ".join((p.get("photographer") or "").split(" ")[1:]),
                             "slug": ""},
                    "image": {"large": src.get("large"), "medium": src.get("medium")},
                    "created_at": p.get("created_at") or "",
                })
            rows, _ = ingest(items, themes, known, {q})
            catalog.append_ledger(ledger, rows)
            total += len(rows)
            cur["page"] += 1
            cur["done"] = cur["page"] > int(d.get("total_pages") or 1)
            if cur["done"] or not items:
                break
    return total


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description="Pexels 배경화면 수집기 (API 키 없이 공개 웹 JSON 파싱)")
    ap.add_argument("--node", help="노드 이름 (기본: LETSART_NODE · ~/.letsart_node · ci)")
    ap.add_argument("--input-dir", help="저장해 둔 Pexels JSON/HTML 페이지 폴더에서 적재")
    ap.add_argument("--web", action="store_true", help="Playwright 로 공개 페이지를 열어 증분 수집")
    ap.add_argument("--api", action="store_true", help="PEXELS_API_KEY 가 있으면 공식 API 로 증분 수집")
    ap.add_argument("--per-query", type=int, default=2, help="--web/--api 한 검색어당 이번 실행 최대 쪽 수")
    ap.add_argument("--dry-run", action="store_true", help="원장에 쓰지 않고 결과만 요약")
    a = ap.parse_args()
    node = catalog.current_node(a.node)
    themes = wallpaper_themes()
    if not themes:
        print("! config/themes.json 에 배경화면(wallpaper) 테마가 없습니다.")
        return 1
    state_path = catalog.state_dir(node) / "pexels_wallpaper_state.json"
    state = catalog.load_json(state_path, {}) or {}
    known = load_known([t["id"] for t in themes])
    ledger = catalog.node_dir(node) / "photos.jsonl"
    total, summary = 0, []
    if a.input_dir:
        files = sorted(p for p in Path(a.input_dir).glob("*") if p.is_file() and p.suffix.lower() in (".json", ".html", ".htm"))
        for f in files:
            try:
                items = parse_input_file(f)
            except Exception as e:  # noqa: BLE001
                print(f"  ! {f.name}: {e}")
                continue
            rows, skip = ingest(items, themes, known, queries_from_path(f))
            summary.append((f.name, len(items), len(rows), skip))
            if not a.dry_run:
                catalog.append_ledger(ledger, rows)
            total += len(rows)
        for name, n, added, skip in summary:
            if n:
                print(f"  {name}: 항목 {n} → 신규 {added} (중복 {skip['dup']} · 크기미달 {skip['size']} · 테마없음 {skip['theme']})")
        print(f"[pexels-wp] 파일 {len(summary)}개 · 신규 {total}장 · 누적 {len(known):,}장")
        if not a.dry_run:
            state["last_ingest"] = catalog.now_iso()
            state["ingested_total"] = int(state.get("ingested_total") or 0) + total
            catalog.save_json(state_path, state)
        return 0
    if a.web:
        total += fetch_web(node, state, themes, known, a.per_query, ledger)
    if a.api:
        total += fetch_api(node, state, themes, known, a.per_query, ledger)
    if not (a.web or a.api):
        # 인자 없이 돌리면: Playwright 가 있으면 --web, 없으면 조용히 안내만 (노드 2시간 실행에서 부담 없음)
        try:
            import playwright  # noqa: F401
            total += fetch_web(node, state, themes, known, a.per_query, ledger)
        except ImportError:
            print("[pexels-wp] 적재할 입력이 없습니다. --input-dir(저장 페이지) 또는 --web(Playwright) / --api(PEXELS_API_KEY) 중 하나를 주세요.")
            return 0
    if not a.dry_run:
        state["last_run"] = catalog.now_iso()
        catalog.save_json(state_path, state)
    print(f"[pexels-wp] 신규 {total}장 · 누적 {len(known):,}장")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
