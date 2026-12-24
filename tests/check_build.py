#!/usr/bin/env python3
"""빌드 결과 점검 — `python scripts/build_site_data.py` 다음에 실행한다 (PR 마다 CI 가 자동 실행).

실패하면 0 이 아닌 값으로 끝나고 무엇이 왜 틀렸는지 한국어로 찍는다.
예전 형식 데이터(search.json 한 파일)와 새 형식(search/paintings.json + photos.json) 모두 받아들인다.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
V2 = ROOT / "data" / "v2"
fails: list = []
notes: list = []


def check(ok: bool, msg: str):
    (notes if ok else fails).append(("✅ " if ok else "❌ ") + msg)


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


# 1) 보안: 비밀번호 원문·토큰이 박힌 페이지가 없어야 한다.
#    관리자 화면(admin/)도 원문 비밀번호·비밀키는 계속 막으며, 화면 잠금은 Cloudflare Access 가 맡는다.
gate = re.compile(r"DEFAULT_PW\s*=|마스터 비밀번호|초기 (?:마스터 )?비밀번호\s*[:：]|password\s*[:=]=*\s*['\"][^'\"]{1,}['\"]|pass(?:word)?[\"']?\s*[:=]\s*[\"']\d{3,}[\"']", re.I)
secret = re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY|AIza[0-9A-Za-z_-]{30,}|(?:secret|token|api[_-]?key)[\"']?\s*[:=]\s*[\"'][A-Za-z0-9_\-]{16,}[\"']", re.I)
read = lambda p: p.read_text(encoding="utf-8", errors="ignore")
bad = [str(p.relative_to(ROOT)) for p in ROOT.glob("*.html") if gate.search(read(p)) or secret.search(read(p))]
check(not bad, f"비밀번호·비밀키가 박힌 공개 페이지 없음 {bad or ''}")

ADMIN = ROOT / "admin"
if ADMIN.exists():
    files = [p for p in ADMIN.rglob("*") if p.is_file() and p.suffix in {".html", ".js", ".css", ".json"}]
    bad = [str(p.relative_to(ROOT)) for p in files if gate.search(read(p)) or secret.search(read(p))]
    check(not bad, f"관리자 화면에 비밀번호 원문·비밀키 없음 {bad or ''}")
    # 주의: 예전에는 초기 비밀번호 원문 문자열을 이 파일에 직접 적어 검사했으나,
    # 그 자체가 원문을 저장소에 남기는 꼴이라 삭제했다. 공용 초기 비밀번호가
    # 존재하지 않는다는 것은 아래 auth.js 부재·박힌 해시 없음 검사로 보장한다.
    # 2026-12: 기기별 화면 잠금(auth.js)은 Cloudflare Access 로 대체되어 제거됐다.
    # auth.js 가 있으면 내용과 무관하게 실패한다 — 더미 파일에 PBKDF2·crypto.subtle 문자열만 넣어 검사를 통과하거나 해시 검사를 약한 분기로 우회할 수 없어야 하며, 해시 검사는 auth.js 유무와 무관하게 모든 관리자 파일에 항상 적용한다.
    auth = ADMIN / "auth.js"
    embedded_hash = re.compile(r"(?i)[\"'`]?\b\w*hash\w*[\"'`]?\s*[:=]\s*[\"'`][0-9a-f]{64}[\"'`]")
    check(not auth.exists()
          and not any(embedded_hash.search(read(p)) for p in files),
          "관리자 화면 잠금은 Cloudflare Access 가 맡고 auth.js·코드에 박힌 해시가 없음")
    idx = read(ADMIN / "index.html") if (ADMIN / "index.html").exists() else ""
    check("noindex" in idx, "관리자 화면에 noindex 가 있음")
    sm = (ROOT / "sitemap.xml").read_text(encoding="utf-8") if (ROOT / "sitemap.xml").exists() else ""
    check("/admin" not in sm and "status.html" not in sm, "사이트맵에 관리자·상태 페이지가 없음")
    st = ROOT / "status.html"
    check(st.exists() and "admin/" in read(st), "status.html 은 /admin 으로 넘겨 줌")
    sj = ROOT / "data" / "admin" / "status.json"
    if sj.exists():
        d = load(sj)
        check(d.get("schema") == "lets_art_admin_status_v1" and isinstance(d.get("totals", {}).get("works"), int), "data/admin/status.json 형식(렛츠허브·관리 화면 공용)")
        check(not secret.search(read(sj)) and "/Volumes/" not in read(sj) and ".local" not in read(sj), "status.json 에 비밀값·내 컴퓨터 경로·호스트명 없음")

# 2) 필수 데이터 파일
for f in ["manifest.json", "stats.json", "facets.json", "lists/special/highlights.json"]:
    check((V2 / f).exists(), f"data/v2/{f} 존재")
stats = load(V2 / "stats.json") if (V2 / "stats.json").exists() else {}
check(int(stats.get("works", 0)) > 1000, f"작품 수가 1,000점 넘음 ({stats.get('works')})")

# 3) 검색 색인 모양
new = V2 / "search" / "paintings.json"
if new.exists():
    for name in ["paintings", "photos"]:
        p = V2 / "search" / f"{name}.json"
        check(p.exists(), f"검색 색인 search/{name}.json 존재")
        if p.exists():
            d = load(p)
            ok = isinstance(d, dict) and isinstance(d.get("rows"), list) and len(d["rows"]) > 0
            check(ok, f"search/{name}.json 에 rows 가 있음 ({len(d.get('rows', [])) if isinstance(d, dict) else '?'})")
            check(p.stat().st_size < 6_000_000, f"search/{name}.json 이 6MB 미만 ({p.stat().st_size / 1e6:.1f}MB)")
    voc = V2 / "search" / "vocab.json"
    if voc.exists():
        v = load(voc)
        check(len(v.get("concepts", [])) >= 50, f"통합 검색 어휘 50개 이상 ({len(v.get('concepts', []))})")
        for part in v.get("parts", []):
            p = V2 / "search" / f"{part}.json"
            check(p.exists() and p.stat().st_size < 6_000_000, f"검색 조각 search/{part}.json 존재·6MB 미만")
        um = V2 / "lists" / "topic" / "umbrella.json"
        check(um.exists() and load(um).get("count", 0) >= 10, "주제 목록 '우산'(umbrella)에 작품 10점 이상")
    check(not (V2 / "search.json").exists() or (V2 / "search.json").stat().st_size < 12_000_000, "예전 search.json 이 남아 있다면 12MB 미만")
else:
    p = V2 / "search.json"
    check(p.exists(), "검색 색인(search.json) 존재 — 예전 형식")

# 3b) 제목에 HTML 엔티티가 남아 있으면 안 된다.
#     위키데이터 레이블에 `Vulcan &#32; and&#32; Maia`처럼 숫자 엔티티가 섞여 들어와 화면에 그대로 보인 적이 있다.
ENT = re.compile(r"&(?:#\d+|#x[0-9a-fA-F]+|[a-zA-Z]{2,6});")
ent_bad: list = []
for p in sorted((V2 / "search").glob("*.json")):
    if p.name == "vocab.json":
        continue
    for row in load(p).get("rows") or []:
        for cell in row[1:3]:
            if isinstance(cell, str) and ENT.search(cell):
                ent_bad.append(f"{p.name}: {cell[:40]}")
for p in sorted((V2 / "lists").rglob("*.json")):
    for it in load(p).get("items") or []:
        for key in ("t", "a", "m"):
            v = it.get(key)
            if isinstance(v, str) and ENT.search(v):
                ent_bad.append(f"{p.relative_to(V2)}: {v[:40]}")
legacy = ROOT / "search-index.json"
if legacy.exists():
    for it in load(legacy).get("items") or []:
        for key in ("t", "k"):
            v = it.get(key)
            if isinstance(v, str) and ENT.search(v):
                ent_bad.append(f"search-index.json: {v[:40]}")
check(not ent_bad, "제목·검색어에 HTML 엔티티(&#32; 등)가 남아 있지 않음 " + (f"({ent_bad[:3]})" if ent_bad else ""))

# 4) 오늘의 명작: 앞쪽 300점은 이용조건이 확인된 작품이어야 한다 (새 형식 데이터에 u 표시가 있을 때만)
hl = V2 / "lists" / "special" / "highlights.json"
if hl.exists():
    items = load(hl).get("items") or []
    check(len(items) >= 100, f"오늘의 명작 {len(items)}점 (100점 이상)")
    if any("u" in it for it in items):
        head = items[:300]
        unv = sum(1 for it in head if it.get("u"))
        check(unv == 0, f"오늘의 명작 앞 300점 중 이용조건 미확인 {unv}점 (0이어야 함)")
    else:
        notes.append("… 오늘의 명작 이용조건 표시(u)가 없는 예전 형식 데이터 — 비율 검사는 건너뜀")

# 4-1) 작가 사조·시대 분류: 모든 작가가 정확히 한 카테고리에 들어가고, 합계 = 전체, 조선 > 0
facets = load(V2 / "facets.json")
artist_movements = load(V2 / "artist_movements.json")
artist_ids = [a["id"] for a in facets.get("artists", [])]
check(set(artist_movements) == set(artist_ids),
      f"사조 분류 작가 집합 = 전체 작가 ({len(artist_movements):,}명 / {len(artist_ids):,}명)")
_mv_counts: dict = {}
for _cid in artist_movements.values():
    _mv_counts[_cid] = _mv_counts.get(_cid, 0) + 1
check(sum(_mv_counts.values()) == len(artist_ids),
      f"사조 카테고리 합계 {sum(_mv_counts.values()):,}명 = 전체 {len(artist_ids):,}명")
check(_mv_counts.get("joseon", 0) > 0, f"조선 작가 {_mv_counts.get('joseon', 0):,}명 (0보다 큼)")
_known = {"medieval", "renaissance", "baroque", "joseon", "asia-traditional", "rococo",
          "romantic", "impression", "post", "fin", "late19", "korean-modern",
          "asia-modern", "modern", "unknown"}
check(set(_mv_counts) <= _known, f"사조 카테고리 id가 알려진 목록 안에 있음 {sorted(set(_mv_counts) - _known)}")
notes.append("… 사조·시대 분류: " + " · ".join(f"{k} {v:,}" for k, v in sorted(_mv_counts.items(), key=lambda x: -x[1])))

# 5) 작품 상세 샤드 하나를 열어 형식 확인
shards = sorted((V2 / "works").glob("*.json"))
check(len(shards) > 0, f"작품 샤드 {len(shards)}개")
if shards:
    d = load(shards[0])
    sample = next(iter(d.values())) if isinstance(d, dict) and d else {}
    check(bool(sample.get("title") or sample.get("t")), "작품 샤드에 제목이 있음")

# 6) 도슨트 문장 나누기: 이름 머리글자(P.)에서 자막이 끊기지 않아야 한다 ('이 작품은 릴리 P.' / '블리스 유산의…' 회귀 방지)
split_bad = []
for sh in shards:
    for wid, w in load(sh).items():
        for l in w.get("docent") or []:
            if l.get("l") == "ko" and re.search(r"(?:^|\s)[A-Z]\.$", l.get("t", "")):
                split_bad.append(f"{wid}: {l['t'][-30:]}")
check(not split_bad, f"도슨트 문장이 이름 머리글자에서 끊기지 않음 ({len(split_bad)}건) {split_bad[:3] if split_bad else ''}")
fixed_bad = [str(p.name) for p in shards if "미영 P. 블리스" in p.read_text(encoding="utf-8")]
check(not fixed_bad, f"알려진 원문 오기('미영 P. 블리스')가 교정됨 {fixed_bad[:3] if fixed_bad else ''}")

# 7) 홈·탐색이 쓰는 묶음: 시대 · 도슨트 하이라이트
eras = V2 / "eras.json"
if eras.exists():
    ev = load(eras).get("eras") or []
    check(len(ev) >= 4, f"시대 묶음 {len(ev)}개 (4개 이상)")
    for e in ev:
        check((V2 / "lists" / "era" / f"{e['id']}.json").exists(), f"시대 목록 lists/era/{e['id']}.json 존재")
dl = V2 / "lists" / "special" / "docent.json"
if dl.exists():
    check(len(load(dl).get("items") or []) >= 10, "도슨트 하이라이트 10점 이상")

# 8) 원장 조각: 한 파일이 GitHub 단일 파일 100MB 한도에 닿지 않았는지
#    (2026-12-14 collect 작업이 data/catalog/ci/works.jsonl 100.09MB 로 푸시를 거부당했다)
CAT = ROOT / "data" / "catalog"
big = [(str(p.relative_to(ROOT)), round(p.stat().st_size / 1048576, 1))
       for p in (CAT.rglob("*.jsonl") if CAT.exists() else []) if p.stat().st_size > 90 * 1048576]
check(not big, f"원장 파일 하나가 90MB 를 넘지 않음 (catalog.append_ledger 가 조각을 굳힌다) {big or ''}")

# 9) 홈 히어로: 이미지는 사이트 안(assets/hero)에서만 — 외부 주소를 직접 부르면 429·차단 때 첫 화면이 통째로 빈다
#    (2026-12-20 사고: 위키미디어 원본 직접 호출이 막혀 히어로가 비어 있었는데 알아채지 못했다)
import re as _re
_home = (ROOT / "index.html").read_text(encoding="utf-8")
_hero = _home[_home.find("MUSEUM_SLIDES"):_home.find("const shuffled")]
_imgs = _re.findall(r'img:\s*"([^"]+)"', _hero)
check(len(_imgs) >= 10, f"히어로 슬라이드 이미지 {len(_imgs)}장 (10장 이상)")
check(not _re.findall(r'img:\s*C\s*\+', _hero) and not [u for u in _imgs if u.startswith("http")],
      "히어로 이미지가 외부 주소를 직접 쓰지 않음 (assets/hero/ 자체 보관)")
for _u in _imgs:
    for _f in (_u, _u.replace(".webp", "-t.webp")):
        check((ROOT / _f).exists() and (ROOT / _f).stat().st_size > (20000 if not _f.endswith("-t.webp") else 3000), f"히어로 이미지 파일 존재 {_f}")

# 9-1) 홈이 여는 액자 재생목록이 실제로 있어야 한다 (로댕 슬라이드가 없는 museum:louvre_paris 를 열던 사고)
for _l, _st in sorted(set(_re.findall(r'frame: \{ list: "([^"]+)"(?:, start: "([^"]+)")?', _home))):
    _t, _i = _l.split(":", 1)
    _p = V2 / "lists" / _t / f"{_i}.json"
    _its = {x.get("i") for x in load(_p).get("items") or []} if _p.exists() else set()
    check(bool(_its) and (not _st or _st in _its), f"홈 액자 목록 {_l}{' 시작 작품 ' + _st if _st else ''} 존재")

# 10) data/v2 를 읽는 보강 단계는 같은 job 안에서 빌드 다음에 와야 한다 (data/v2 는 git 에 없다)
_wf = (ROOT / ".github/workflows/daily_ingest.yml").read_text(encoding="utf-8")
_pub = _wf[_wf.index("\n  publish:"):]
for _s in ("focal_points.py", "extract_palettes.py", "cache_avatars.py"):
    check(0 < _pub.find("run: python scripts/build_site_data.py") < _pub.find(f"python scripts/{'media' if 'avatars' in _s else 'enrich'}/{_s}"),
          f"매일 수집: {_s} 앞에 사이트 빌드가 있음")

# 홈이 시대 목록 전체(12개 22MB)를 받지 않고 eras.json 의 대표작 후보만 쓰는지, 공통 바닥글 링크가 실제 목록을 가리키는지
_eras = load(V2 / "eras.json").get("eras") or []
check(bool(_eras) and all(len(e.get("picks") or []) >= 5 for e in _eras), f"시대 {len(_eras)}개 모두 홈용 대표작 후보가 있음")
check('LA.list("era:' not in read(ROOT / "index.html"), "홈이 시대 목록 전체를 내려받지 않음")
_links = re.findall(r"collection\.html\?type=(\w+)&id=([\w-]+)", read(ROOT / "assets/app/core.js"))
_dead = [f"{t}:{i}" for t, i in _links if not (V2 / "lists" / t / f"{i}.json").exists()]
check(bool(_links) and not _dead, f"공통 메뉴·바닥글의 컬렉션 링크 {len(_links)}개가 모두 실제 목록을 가리킴 {_dead or ''}")

_same = {o: k for k, v in load(ROOT / "config" / "same_works.json").items() if not k.startswith("_") for o in v}
_ids = {x["i"] for p in (V2 / "lists").rglob("*.json") for x in (load(p).get("items") or []) if isinstance(x, dict) and "i" in x}
_left = sorted(set(_same) & _ids)
check(not _left, f"합친 작품 {len(_same)}개가 목록에 다시 나오지 않음 {_left[:5] or ''}")
_noref = [o for o, k in _same.items() if (ROOT / "w").exists() and not (ROOT / "w" / f"{o}.html").exists()]
check(not _noref, f"합친 작품의 옛 주소가 살아 있음 {_noref[:5] or ''}")

_terms = load(V2 / "glossary.json").get("terms") or {}
_noplay = [t for t, g in _terms.items() if not g.get("play") or not (V2 / "lists" / (g["play"].replace(":", "/") + ".json")).exists()]
check(bool(_terms) and not _noplay, f"용어 {len(_terms)}개 모두 '테마 재생' 목록이 있음 {_noplay[:5] or ''}")
_nohero = [t for t, g in _terms.items() if not g.get("heroes")]
check(not _nohero, f"용어 화면 모두 히어로용 큰 그림이 있음 {_nohero[:5] or ''}")

print("\n".join(notes + fails))
if fails:
    print(f"\n점검 실패 {len(fails)}건")
    sys.exit(1)
print("\n모든 점검 통과")
