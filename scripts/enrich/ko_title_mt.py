#!/usr/bin/env python3
"""
작품 제목 기계 번역 (한국어 공식 제목·사전·규칙으로 못 채운 작품만) → data/enrich/ko_titles_mt.json

  DEEPL_API_KEY=... python3 scripts/enrich/ko_title_mt.py --max-chars 400000
  GOOGLE_TRANSLATE_KEY=... python3 scripts/enrich/ko_title_mt.py

키가 없으면 아무것도 하지 않는다 (GitHub Secrets 에 DEEPL_API_KEY 또는 GOOGLE_TRANSLATE_KEY 를 넣으면 매일 이어서 번역).
  DeepL API Free: 평생 100만 자 무료(한 번 쓰면 끝 — 2026-12 확인) · Google Cloud Translation: 월 50만 자 무료(매달) — 한 번에 --max-chars 까지만 (하루 한도 안에서 이어 받기, RULE #76)
번역 결과는 제목 자리에 넣지 않는다(공식 한글명이 아니라 혼란을 준다 — 2026-12-03). 빌드가 title_ko_ref 로만 두고 작품 페이지에 '참고 번역(기계 번역)'으로 따로 보여 준다.
대상 순서: 유명 작가(작품 수 많은 작가)·해설 있는 작품부터. 인공위성 사진·직물 견본 같은 자료성 사진은 제외.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "enrich" / "ko_titles_mt.json"
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
import ko_title_rules  # noqa: E402

SKIP = re.compile(r"earth observation|expedition \d+|crewmember|kennedy space center|air force base|cape canaveral|textile sample|^page from|folio|^untitled$", re.I)


def candidates() -> list[str]:
    seen, order = {}, []
    for p in sorted(glob.glob(str(ROOT / "data" / "v2" / "works" / "*.json"))):
        for w in json.load(open(p, encoding="utf-8")).values():
            t = w.get("title") or ""
            en = (w.get("title_en") or t).strip()
            if re.search(r"[가-힣]", t) or not en or SKIP.search(en) or ko_title_rules.ko_title(en) or w.get("kind") == "photo":
                continue
            if not re.search(r"[A-Za-z]", en):
                continue
            seen[en] = seen.get(en, 0) + (3 if w.get("docent") else 1)
    return sorted(seen, key=lambda x: -seen[x])


def deepl(texts, key):
    host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
    body = urllib.parse.urlencode([("target_lang", "KO"), ("source_lang", "EN"), ("context", "Titles of artworks (paintings, prints, drawings) in a museum catalog.")] + [("text", t) for t in texts]).encode()
    req = urllib.request.Request(f"https://{host}/v2/translate", data=body, headers={"Authorization": f"DeepL-Auth-Key {key}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return [x["text"] for x in json.loads(r.read())["translations"]]


def google(texts, key):
    body = json.dumps({"q": texts, "source": "en", "target": "ko", "format": "text"}).encode()
    req = urllib.request.Request(f"https://translation.googleapis.com/language/translate/v2?key={urllib.parse.quote(key)}", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return [x["translatedText"] for x in json.loads(r.read())["data"]["translations"]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-chars", type=int, default=400000)
    a = ap.parse_args()
    dk, gk = os.environ.get("DEEPL_API_KEY", "").strip(), os.environ.get("GOOGLE_TRANSLATE_KEY", "").strip()
    if not dk and not gk:
        print("[mt] 번역 키(DEEPL_API_KEY / GOOGLE_TRANSLATE_KEY)가 없어 건너뜁니다.")
        return
    eng, fn = ("deepl", lambda xs: deepl(xs, dk)) if dk else ("google", lambda xs: google(xs, gk))
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"titles": {}}
    todo = [t for t in candidates() if t not in data["titles"]]
    used = ok = 0
    batch = []
    for t in todo + [None]:
        if t is not None and used + len(t) <= a.max_chars and len(batch) < 50:
            batch.append(t)
            used += len(t)
            continue
        if batch:
            try:
                for src, ko in zip(batch, fn(batch)):
                    ko = re.sub(r"^[『「‘'\"“]+|[』」’'\"”]+$", "", ko.strip()).strip()
                    if re.search(r"[가-힣]", ko):
                        data["titles"][src] = ko
                        ok += 1
            except Exception as e:  # noqa: BLE001 — 한도 초과 등은 다음 실행에서
                print("[mt] 중단:", str(e)[:200])
                break
            batch = []
            time.sleep(0.5)
        if t is None or used >= a.max_chars:
            break
    data.update({"engine": eng, "updated_at": datetime.now().isoformat(timespec="seconds"), "count": len(data["titles"])})
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    print(f"[mt] {eng} 번역 {ok}개 ({used:,}자) · 누적 {len(data['titles'])} · 남은 후보 {max(0, len(todo) - ok)}")


if __name__ == "__main__":
    main()
