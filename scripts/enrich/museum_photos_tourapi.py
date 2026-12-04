#!/usr/bin/env python3
"""
건물 사진이 없는 박물관의 건물 사진 — 한국관광공사 TourAPI (대한민국 구석구석과 같은 자료, 공공데이터포털)

  DATA_GO_KR_SERVICE_KEY=... python3 scripts/enrich/museum_photos_tourapi.py

키: 공공데이터포털에서 '한국관광공사_국문 관광정보 서비스'(KorService) 활용신청이 승인된 키 (없으면 401/403 → 안내만 남기고 끝)
찾는 법: 박물관 이름으로 searchKeyword → 문화시설(contentTypeId 14) 중 이름이 같거나 한쪽이 한쪽을 포함하는 항목 → 이미지 목록(detailImage)에서
         이용 조건이 공공누리 제1유형(출처표시)인 사진만 (자르기·축소가 허용되는 유형. 제3유형 변경금지는 쓰지 않는다)
결과: data/enrich/museum_photos_tour.json  {이름: {"url", "title", "contentid", "license", "credit"}}
빌드가 건물 사진이 아직 없는 곳에만 쓴다 (위키미디어 사진이 있으면 그쪽 우선). 노드가 R2 WebP 로 옮긴다.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "enrich" / "museum_photos_tour.json"
UA = {"User-Agent": "LetsArt/1.0 (https://pyw31337.github.io/art/; public data collector)"}
KEY = os.environ.get("DATA_GO_KR_SERVICE_KEY", "").strip()
BASES = [("KorService2", "2"), ("KorService1", "1")]
stats = {"calls": 0, "ok": 0, "fail": 0}


def kp(k: str) -> str:
    return k if "%" in k else urllib.parse.quote(k, safe="")


def call(base: str, op: str, **params):
    stats["calls"] += 1
    q = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in params.items())
    url = f"https://apis.data.go.kr/B551011/{base}/{op}?serviceKey={kp(KEY)}&MobileOS=ETC&MobileApp=LetsArt&_type=json&{q}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
            body = r.read().decode("utf-8", "replace")
        stats["ok"] += 1
        return json.loads(body)
    except urllib.error.HTTPError as e:  # noqa: PERF203
        stats["fail"] += 1
        print(f"  ✗ {base}/{op} HTTP {e.code} {e.read()[:120]!r}", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        stats["fail"] += 1
        print(f"  ✗ {base}/{op} {type(e).__name__} {str(e)[:100]}", file=sys.stderr)
    return None


def items(d):
    it = (((d or {}).get("response") or {}).get("body") or {}).get("items") or {}
    it = it.get("item") if isinstance(it, dict) else None
    return it if isinstance(it, list) else ([it] if it else [])


def nk(t: str) -> str:
    return re.sub(r"[\s·()\-.,]", "", t or "")


# e뮤지엄 기관 이름이 잘려 있는 곳(속초시립 → 속초시립박물관 …)은 검색할 이름 후보를 만든다 — 이름이 정확히 같은 항목만 받는다
ALIAS = {"속초시립": ["속초시립박물관"], "전주역사": ["전주역사박물관"], "부평역사": ["부평역사박물관"], "밀양시립": ["밀양시립박물관"], "대한민국술테마": ["대한민국술테마박물관"],
         "광주광역시시립민속박물관": ["광주광역시립민속박물관", "광주민속박물관"], "한국민화박물관": ["민화박물관", "한국민화박물관"], "인천시립박물관": ["인천광역시립박물관", "인천시립박물관"],
         "충청남도역사문화연구원": ["충남역사박물관"], "수원시박물관": ["수원박물관"], "안동시립민속박물관": ["안동민속박물관"], "남양주역사박물관": ["남양주시립박물관"]}


def variants(n: str) -> list[str]:
    out = [n] + ALIAS.get(n, [])
    if not re.search(r"(박물관|미술관|기념관|역사관|전시관|문화원)$", n):
        out.append(n + "박물관")
    return list(dict.fromkeys(out))


def names() -> list[str]:
    f = json.loads((ROOT / "data" / "v2" / "facets.json").read_text(encoding="utf-8"))
    pa = json.loads((ROOT / "data" / "enrich" / "museum_photos_auto.json").read_text(encoding="utf-8")) if (ROOT / "data" / "enrich" / "museum_photos_auto.json").exists() else {}
    out = []
    for m in f["museums"]:
        n = re.sub(r"\s*\(.*?\)", "", m["name"]).strip()
        if not m.get("building_photo") and n not in pa and n not in out and (m["id"].startswith("emu_")):
            out.append(n)
    return out


def main():
    if not KEY:
        print("[tour] DATA_GO_KR_SERVICE_KEY 가 없어 건너뜁니다.")
        return
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    todo = [n for n in names() if n not in data or (data[n].get("none") and not data[n].get("reason"))]  # 못 찾은 곳은 이름 후보를 넓혀 다시
    print(f"[tour] 대상 {len(todo)}곳")
    base = op_s = None
    for n in todo[:80]:
        found = None
        for b, suf in ([(base, op_s)] if base else BASES):
            for kw in variants(n):
                d = call(b, f"searchKeyword{suf}", keyword=kw, numOfRows=10, pageNo=1, contentTypeId=14)
                if d is None:
                    break
                base, op_s = b, suf
                for it in items(d):
                    t = it.get("title") or ""
                    if nk(kw) == nk(t) or (len(nk(kw)) >= 5 and len(nk(t)) >= 5 and (nk(kw) in nk(t) or nk(t) in nk(kw))):
                        found = it
                        break
                if found:
                    break
            if base:
                break
        else:
            if not base:
                print("[tour] 두 서비스 모두 응답 없음 — 키가 한국관광공사 국문 관광정보 서비스에 활용신청되어 있는지 확인해 주세요.")
                break
        if not found:
            data[n] = {"none": True}
            continue
        cid = found.get("contentid")
        img = None
        di = call(base, f"detailImage{op_s}", contentId=cid, imageYN="Y", numOfRows=20, pageNo=1)
        for im in items(di):
            if str(im.get("cpyrhtDivCd") or "").strip() in ("Type1", "1", "공공누리 제1유형") and im.get("originimgurl"):
                img = im
                break
        if img:
            data[n] = {"url": img["originimgurl"].replace("http://", "https://"), "title": found.get("title"), "contentid": cid, "license": "공공누리 제1유형(출처표시)",
                       "credit": "한국관광공사 · 대한민국 구석구석", "page": f"https://korean.visitkorea.or.kr/detail/ms_detail.do?cotid={found.get('cotid') or ''}".rstrip("=")}
        else:
            data[n] = {"none": True, "reason": "이용 조건이 제1유형인 사진 없음", "title": found.get("title")}
        time.sleep(0.3)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    got = [n for n, v in data.items() if v.get("url")]
    print(f"[tour] 호출 {stats['calls']} · 성공 {stats['ok']} · 실패 {stats['fail']} · 사진 {len(got)}곳: {got[:20]}")


if __name__ == "__main__":
    main()
