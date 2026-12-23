#!/usr/bin/env python3
"""
용어 사전 빌드 → data/v2/glossary.json  (scripts/build_site_data.py 가 끝에 부른다)

  편집 원고   config/glossary.json             정의·시기·기원·특징·대표 작가·대표 작품·관련 용어 (렛츠아트 편집)
  위키 보충   data/enrich/glossary_wiki.json    한국어 위키백과 요약·영어 이름·시기·대표 이미지 (원고가 없는 용어는 이것만)
  카탈로그    data/v2/artists · facets · lists  이 용어를 가진 우리 카탈로그의 작가(초상)와 그 작품(썸네일)

같은 뜻의 다른 표기(초상회화·바로크 회화…)는 aliases 로 같은 문서에 모은다.
"""
from __future__ import annotations

import glob
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "data" / "v2"
TYPE_KO = {"movement": "사조", "genre": "장르", "technique": "기법"}


def load(p: Path, d=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return d


def norm(s: str) -> str:
    return re.sub(r"[\s·,.()\[\]'\"《》〈〉「」]", "", s or "").lower()


# 장르 용어는 같은 뜻의 테마가 있으면 그 테마를 그대로 재생한다 (작가의 다른 장르 작품이 섞이지 않게)
TERM_THEME = {"정물화": "stilllife", "풍경화": "landscape", "초상": "portrait", "인물화": "portrait", "해양풍경화": "sea",
              "화훼화": "flowers", "조각": "g-sculpture", "판화": "g-print", "도시 경관": "city", "동물 미술": "animals", "신화화": "myth"}


def hero_picks(items: list, n: int = 6) -> list:
    """히어로 배경 후보 — 목록용 축소판(480px)이 아니라 큰 그림(im)만. 넓은 화면이라 가로 그림을 먼저, 우리 저장소 사본을 먼저 쓴다."""
    ok = [x for x in items if x.get("im") and not x.get("u") and "artic.edu" not in x["im"]]
    ok.sort(key=lambda x: ((x.get("r") or 1) < 1.2, ".r2.dev/" not in x["im"]))   # 안정 정렬: 대표 작품이 앞을 지킨다
    return [{k: x[k] for k in ("i", "t", "a", "im", "r", "f") if x.get(k)} for x in ok[:n]]


def main():
    cfg = load(ROOT / "config" / "glossary.json", {"terms": {}})["terms"]
    wiki = load(ROOT / "data" / "enrich" / "glossary_wiki.json", {}) or {}
    facets = load(V2 / "facets.json", {}) or {}
    arts = {a["id"]: a for a in facets.get("artists", [])}
    alias = {}
    for t, g in cfg.items():
        alias[t] = t
        for a in g.get("aliases", []):
            alias.setdefault(a, t)
    # 작가 정보의 사조·장르 → 용어별 작가
    by_term: dict[str, list] = {}
    kinds: dict[str, str] = {}
    for p in glob.glob(str(V2 / "artists" / "*.json")):
        aid = Path(p).stem
        for f in load(Path(p), {}).get("facts", []):
            if f.get("k") not in ("사조", "장르"):
                continue
            for t in [x.strip() for x in f["v"].split(",") if x.strip()]:
                c = alias.get(t, t)
                kinds.setdefault(c, "movement" if f["k"] == "사조" else "genre")
                if aid not in by_term.setdefault(c, []):
                    by_term[c].append(aid)
    # 작품 찾기용: 작가 목록 파일 (작가별 작품, 썸네일)
    def works_of(aid, n):
        lst = load(V2 / "lists" / "artist" / f"{aid}.json", {}) or {}
        items = [w for w in lst.get("items", []) if w.get("th") and not w.get("g")] or [w for w in lst.get("items", []) if w.get("th")]
        items.sort(key=lambda w: (w.get("u", 0), w.get("o", 0)))
        return items[:n]
    name_to_aid = {}
    for a in arts.values():
        for nm in (a.get("name"), a.get("name_en")):
            if nm:
                name_to_aid.setdefault(norm(nm), a["id"])

    def artist_card(aid):
        a = arts.get(aid) or {}
        return {"id": aid, "name": a.get("name") or aid, "name_en": a.get("name_en"), "life": a.get("life"), "avatar": a.get("avatar") or a.get("thumb"), "count": a.get("count", 0)}

    out = {}
    term_dir = V2 / "lists" / "term"
    term_dir.mkdir(parents=True, exist_ok=True)
    for old in term_dir.glob("*.json"):
        old.unlink()

    def play_list(c, first, aids):
        """'테마 재생'이 틀 목록 → (참조, 히어로 후보). 대표 작품을 앞에 두고 이 용어 작가들의 작품을 번갈아 잇는다."""
        theme = TERM_THEME.get(c)
        tl = load(V2 / "lists" / "theme" / f"{theme}.json", {}) if theme else {}
        if tl.get("items"):
            return f"theme:{theme}", hero_picks(first + tl["items"][:200])
        cols = [[it for it in (load(V2 / "lists" / "artist" / f"{a}.json", {}) or {}).get("items", []) if it.get("im") and not it.get("u")][:12] for a in aids[:24]]
        items, seen = [], set()
        for it in first + [col[k] for k in range(12) for col in cols if k < len(col)]:
            if it["i"] not in seen and it.get("im"):
                seen.add(it["i"])
                items.append(it)
        items = items[:160]
        if not items:
            return None, []
        tid = "t" + hashlib.sha1(c.encode("utf-8")).hexdigest()[:10]
        (term_dir / f"{tid}.json").write_text(json.dumps({"type": "term", "id": tid, "title": c, "count": len(items), "items": items, "meta": {"name": c}}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        return f"term:{tid}", hero_picks(items)

    for c in sorted(set(cfg) | set(by_term)):
        g = cfg.get(c, {})
        w = wiki.get(c) or next((wiki[a] for a in g.get("aliases", []) if a in wiki), {}) or {}
        if not g and not w and not by_term.get(c):
            continue
        aids = sorted(by_term.get(c, []), key=lambda a: -(arts.get(a, {}).get("count", 0)))
        # 편집 원고의 대표 작가를 우리 카탈로그 작가와 잇는다
        named = []
        for nm in g.get("artists", []):
            aid = name_to_aid.get(norm(re.sub(r"\s*\(.*\)$", "", nm)))
            named.append({"name": nm, "id": aid if aid in arts else None})
        named_ids = [x["id"] for x in named if x["id"]]
        cat_artists = [artist_card(a) for a in dict.fromkeys(named_ids + aids) if a in arts][:16]
        # 대표 작품: 원고의 작품 제목을 그 작가의 우리 작품에서 찾고, 그 밖에는 이 용어 작가들의 작품을 고루
        rep, rep_items = [], []
        for s in g.get("works", []):
            title, _, rest = s.partition(" — ")
            who = rest.split(",")[0].strip()
            aid = name_to_aid.get(norm(who)) or next((x["id"] for x in named if x["id"] and norm(who) in norm(x["name"])), None)
            hit = None
            if aid:
                for it in (load(V2 / "lists" / "artist" / f"{aid}.json", {}) or {}).get("items", []):
                    if norm(title) and (norm(title) in norm(it.get("t")) or norm(it.get("t")) in norm(title)) and len(norm(it.get("t"))) >= 2:
                        hit = it
                        rep_items.append(it)
                        break
            rep.append({"label": s, "work": {"i": hit["i"], "th": hit["th"], "t": hit["t"], "a": hit.get("a"), "y": hit.get("y")} if hit else None})
        gallery, seen = [], {r["work"]["i"] for r in rep if r["work"]}
        for aid in (named_ids + aids)[:12]:
            for it in works_of(aid, 3):
                if it["i"] not in seen:
                    seen.add(it["i"])
                    gallery.append({"i": it["i"], "th": it["th"], "t": it["t"], "a": it.get("a"), "y": it.get("y")})
        play, heroes = play_list(c, rep_items, list(dict.fromkeys(named_ids + aids)))
        period = g.get("period") or ("~".join(x for x in (w.get("start"), w.get("end")) if x) + ("년" if w.get("start") else "") if w.get("start") else "")
        out[c] = {"term": c, "type": g.get("type") or kinds.get(c, "genre"), "type_ko": TYPE_KO.get(g.get("type") or kinds.get(c, "genre")),
                  "en": g.get("en") or w.get("en"), "period": period or None, "origin": g.get("origin") or None,
                  "summary": g.get("summary") or w.get("summary") or w.get("desc"), "body": g.get("body", []),
                  "wiki_summary": w.get("summary") if g else None, "features": g.get("features", []),
                  "named_artists": named, "artists": cat_artists, "artist_total": len(aids),
                  "works": rep, "gallery": gallery[:24], "related": [r for r in g.get("related", []) if r in cfg or r in by_term],
                  "play": play, "heroes": heroes, "aliases": g.get("aliases", []), "image": w.get("image"), "wiki_url": w.get("wiki_url"), "qid": w.get("qid"),
                  "edited": bool(g), "sources": (["렛츠아트 편집"] if g else []) + (["한국어 위키백과 (CC BY-SA 4.0)"] if w.get("summary") else []) + (["위키데이터 (CC0)"] if w.get("qid") else [])}
    index = sorted(({"term": k, "type": v["type"], "type_ko": v["type_ko"], "en": v["en"], "artists": v["artist_total"], "edited": v["edited"]} for k, v in out.items() if v["summary"]),
                   key=lambda x: (-x["artists"], x["term"]))
    data = {"terms": {k: v for k, v in out.items() if v["summary"] or v["artists"]}, "aliases": {a: c for a, c in alias.items() if a != c}, "index": index}
    (V2 / "glossary.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"[glossary] 용어 {len(data['terms'])} (편집 원고 {sum(1 for v in out.values() if v['edited'])} · 요약 있음 {len(index)})")


if __name__ == "__main__":
    main()
