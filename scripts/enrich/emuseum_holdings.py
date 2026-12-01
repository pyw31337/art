#!/usr/bin/env python3
"""
e뮤지엄(국립중앙박물관 운영, 전국 박물관 소장품 통합) OPEN API 로 한국 작품의 소장처를 찾는다.

  키: 환경변수 DATA_GO_KR_SERVICE_KEY (공공데이터포털 'e뮤지엄 박물관 소장품 정보' 활용 신청)
  API: https://apis.data.go.kr/1371027/openapi/list?serviceKey=…&author=김홍도&numOfRows=100&pageNo=1
       응답의 소장품마다 nameKr(한글 명칭)·nameCn(한자 명칭)·museumName2(소장 기관)·id(소장품 고유 키)

  1) 우리 카탈로그의 한국 작가(한글 이름, 최근 활동 작가 제외)마다 e뮤지엄 소장품 목록을 받는다 (작가별 60일마다 갱신)
  2) 우리 작품 제목(한글·한자 원제)과 e뮤지엄 명칭이 같거나, 한쪽이 다른 쪽을 포함(3자 이상)할 때만 연결
     - 후보가 여러 개면 모두 같은 소장 기관일 때만 기관을 붙이고, 아니면 연결하지 않는다 (틀린 소장처보다 '확인 중'이 낫다)
  결과: data/enrich/emuseum.json  {"authors": {이름: {fetched, items: [...]}}, "matches": {작품ID: {...}}}
  python3 scripts/enrich/emuseum_holdings.py --max-calls 600
"""
from __future__ import annotations

import argparse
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

OUT = ROOT / "data/enrich/emuseum.json"
API = "https://apis.data.go.kr/1371027/openapi/list"
UA = "LetsArt-Enrich/2.0 (+https://github.com/pyw31337/art)"
KEEP = ("id", "name", "nameKr", "nameCn", "author", "museumName1", "museumName2", "museumName3")


def key_param(key: str) -> str:
    # 공공데이터포털 키는 '인코딩 키'(%2B 등 포함)와 '디코딩 키' 두 가지 — 이미 인코딩된 키를 두 번 인코딩하지 않는다
    return key if "%" in key else urllib.parse.quote(key, safe="")


def call(key: str, **params) -> dict:
    q = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in params.items())
    url = f"{API}?serviceKey={key_param(key)}&{q}"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, application/xml"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read().decode("utf-8", "replace")
    raw = raw.strip()
    if raw.startswith("{"):
        d = json.loads(raw)
        return {"total": int(d.get("totalCount") or 0), "code": str(d.get("resultCode", "")), "msg": d.get("resultMsg", ""),
                "items": [{k: it.get(k) for k in KEEP if it.get(k)} for it in (d.get("list") or [])]}
    root = ET.fromstring(raw)
    err = root.findtext(".//returnAuthMsg") or root.findtext(".//errMsg")
    if err:
        raise RuntimeError(f"인증/요청 오류: {err} (코드 {root.findtext('.//returnReasonCode')})")
    # 항목 요소 이름이 문서와 다를 수 있어(item/list/data/relic…) '자식으로 id 와 이름을 가진 요소'를 항목으로 본다.
    # 값이 자식 요소가 아니라 속성(attribute)으로 오는 경우도 받는다. 대소문자도 무시.
    items = []
    for el in root.iter():
        fields = {c.tag.split("}")[-1].lower(): (c.text or "").strip() for c in el}
        fields.update({k.lower(): v for k, v in el.attrib.items()})
        # 실제 응답 형식: <list><data><item key="museumName2" value="국립중앙박물관"/>…</data>…</list>
        for c in el:
            if c.get("key") is not None:
                fields[c.get("key").lower()] = (c.get("value") or "").strip()
        if fields.get("id") and (fields.get("name") or fields.get("namekr")):
            items.append({k: fields[k.lower()] for k in KEEP if fields.get(k.lower())})
    total = 0
    for el in root.iter():
        if el.tag.split("}")[-1].lower() == "totalcount" and (el.text or "").strip().isdigit():
            total = int(el.text.strip())
    out = {"total": total, "code": root.findtext(".//resultCode") or "", "msg": root.findtext(".//resultMsg") or "", "items": items}
    if total and not items:
        out["sample"] = raw[:1500]  # 진단용 (키는 응답 본문에 없음)
    return out


def norm(s: str, artist: str = "") -> str:
    s = s or ""
    if artist:
        s = s.replace(artist, "")
    s = re.sub(r"\(.*?\)|\[.*?\]", "", s)
    s = re.sub(r"^\s*(필|筆|傳|전)\s+", "", s.strip())
    s = re.sub(r"\s(필|筆)\s", " ", s)
    return re.sub(r"[^0-9A-Za-z가-힣㐀-鿿]+", "", s)


def match(work: dict, artist: str, items: list[dict]) -> dict | None:
    keys = {k for k in (norm(work.get("t", ""), artist), norm(work.get("h", ""), artist)) if len(k) >= 2}
    if not keys:
        return None
    exact, part = [], []
    for it in items:
        names = {norm(it.get(f, ""), artist) for f in ("nameKr", "name", "nameCn")} - {""}
        if keys & names:
            exact.append(it)
        elif any(len(k) >= 3 and any(k in n or (len(n) >= 3 and n in k) for n in names) for k in keys):
            part.append(it)
    cands = exact or part
    if not cands:
        return None
    museums = {c.get("museumName2") for c in cands if c.get("museumName2")}
    if len(museums) != 1:
        return None
    best = cands[0]
    m = {"museum": museums.pop(), "group": best.get("museumName1", ""), "how": "exact" if exact else "partial", "n": len(cands)}
    if len(cands) == 1:
        m.update({"id": best["id"], "name": best.get("nameKr") or best.get("name", ""),
                  "url": f"https://www.emuseum.go.kr/detail?relicId={best['id']}"})
    return m


def korean_artists() -> list[tuple[str, str, list[dict]]]:
    """(작가ID, 한글 이름, [작품 {i, t, h}]) — 한글 이름이고 '활동기 …'(최근 작가)가 아닌 작가."""
    facets = catalog.load_json(ROOT / "data/v2/facets.json", {"artists": []}) or {"artists": []}
    out = []
    for a in facets["artists"]:
        name = a.get("name", "")
        # 영어 원명이 따로 있는 작가(반 고흐 등 서양 작가)는 e뮤지엄에 거의 없어 호출을 아낀다
        if (not re.fullmatch(r"[가-힣 ]{2,8}", name) or str(a.get("life", "")).startswith("활동기")
                or re.search(r"[A-Za-z]", a.get("name_en") or "")):
            continue
        lst = catalog.load_json(ROOT / "data/v2/lists/artist" / f"{a['id']}.json", {}) or {}
        works = [{"i": x["i"], "t": x.get("t", ""), "h": x.get("h", "")} for x in lst.get("items", [])]
        if works:
            out.append((a["id"], name, works))
    return sorted(out, key=lambda x: -len(x[2]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-calls", type=int, default=600, help="이번 실행 API 호출 상한 (개발 계정 하루 1,000회)")
    ap.add_argument("--refresh-days", type=int, default=60)
    a = ap.parse_args()
    key = os.environ.get("DATA_GO_KR_SERVICE_KEY", "").strip()
    if not key:
        print("[emuseum] DATA_GO_KR_SERVICE_KEY 가 없어 건너뜁니다.")
        return
    data = catalog.load_json(OUT, {}) or {}
    data.setdefault("authors", {})
    data.setdefault("matches", {})
    cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() - a.refresh_days * 86400))
    calls = 0
    artists = korean_artists()
    for aid, name, works in artists:
        rec = data["authors"].get(name) or {}
        if rec.get("fetched", "") >= cutoff and rec.get("items"):
            continue  # 항목을 제대로 받은 작가만 건너뛴다 (예전에 0건으로 기록된 작가는 다시)
        if calls >= a.max_calls:
            break
        items, page = [], 1
        try:
            while calls < a.max_calls:
                r = call(key, author=name, numOfRows=100, pageNo=page)
                calls += 1
                if page == 1:
                    print(f"  {name}: e뮤지엄 {r['total']}건 · 이번 쪽 {len(r['items'])}건 (응답 {r['code']} {r['msg']})")
                    if r.get("sample"):
                        print("  ! 항목을 읽지 못함 — 응답 앞부분:\n" + re.sub(r"serviceKey=[^&\"<\s]+", "serviceKey=***", r["sample"]))
                items += r["items"]
                if not r["items"] or len(items) >= r["total"] or page >= 20:
                    break
                page += 1
                time.sleep(0.2)
        except RuntimeError as e:
            print(f"[emuseum] 중단: {e}", file=sys.stderr)
            break
        except Exception as e:  # noqa: BLE001
            print(f"  ! {name}: {e}", file=sys.stderr)
            continue
        if not items:
            continue  # 못 읽었으면 '받음'으로 기록하지 않는다 (다음 실행에서 다시)
        data["authors"][name] = {"fetched": time.strftime("%Y-%m-%d"), "items": items}
        time.sleep(0.3)
    # 매칭은 매번 전부 다시 (받아 둔 목록으로)
    matches, by_how = {}, {"exact": 0, "partial": 0}
    for aid, name, works in artists:
        items = (data["authors"].get(name) or {}).get("items") or []
        if not items:
            continue
        for w in works:
            m = match(w, name, items)
            if m:
                matches[w["i"]] = m
                by_how[m["how"]] += 1
    data["matches"] = matches
    catalog.save_json(OUT, data)
    print(f"[emuseum] 호출 {calls}회 · 작가 {sum(1 for v in data['authors'].values() if v.get('items'))}명 소장품 목록 · 작품 소장처 연결 {len(matches)}점 {by_how}")


if __name__ == "__main__":
    main()
