#!/usr/bin/env python3
"""
e뮤지엄(국립중앙박물관 운영 · 전국 400여 박물관 소장품) 작품 수집기 — 한국 박물관 소장품을 작품·미술관 목록에 넣는다.

키: 환경변수 DATA_GO_KR_SERVICE_KEY (GitHub Actions 시크릿에만 있다 → CI 에서만 실행)
API: https://apis.data.go.kr/1371027/openapi/list · /detail (공공데이터포털, 개발계정 하루 1,000회)

규칙
  - 공공누리(KOGL) 유형이 확인되는 소장품만 넣는다. 유형을 license 에 적고,
    제3유형(변경금지)·제4유형(비영리·변경금지)은 no_crop=true — 화면에서 자르기·확대·시네마틱 움직임 없이 '전체 맞춤'으로만 보여 준다.
  - 이미지 주소(e뮤지엄 이미지 서버, http · 발급 토큰 포함)는 공개하지 않는다. CI 가 원본 파일을 그대로(변환·자르기 없이) R2 에 올리고
    원장에는 R2 주소만 남긴다 (변경금지 유형도 원본 그대로).
  - 원장 data/catalog/<node>/works.jsonl (id emu_<소장품ID>), 커서 data/state/<node>/emuseum_state.json

  python3 scripts/collect/emuseum_collector.py --probe            # 응답 구조 확인(값 일부만, 키·토큰 가림)
  python3 scripts/collect/emuseum_collector.py --max-calls 800 --budget 500
"""
from __future__ import annotations

import argparse
import hashlib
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

BASE = "https://apis.data.go.kr/1371027/openapi"
UA = "LetsArt-Collect/2.0 (+https://github.com/pyw31337/art)"
# 검색어: 회화·서예·도자·공예 중심 (액자로 보기 좋은 것부터)
QUERIES = ["산수", "화조", "풍속", "초상", "민화", "책가도", "어해", "영모", "사군자", "묵죽", "매화", "병풍", "화첩", "진경", "도석",
           "백자", "청자", "분청", "달항아리", "나전", "금동", "불화", "괘불", "서예", "글씨", "지도", "탈", "자수", "부채", "연적"]
KOGL_URL = "https://www.kogl.or.kr/info/licenseType{}.do"


def key_param(key: str) -> str:
    return key if "%" in key else urllib.parse.quote(key, safe="")


class Api:
    def __init__(self, key: str, max_calls: int):
        self.key, self.max_calls, self.calls = key, max_calls, 0
        self._lock = __import__("threading").Lock()
        self.quota_hit = 0   # 연속 429(일일 호출 한도 초과) 횟수 — 일정 횟수를 넘기면 오늘은 접는다 (한도 초과 호출을 헛되이 쌓지 않는다)
        self.deadline: float | None = None   # 이 시각을 넘기면 남은 시간만큼만 기다린다 (단계 타임아웃에 잘리지 않게)

    def ok(self):
        return self.calls < self.max_calls and self.quota_hit < 6

    def raw(self, op: str, **params) -> str:
        q = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in params.items())
        url = f"{BASE}/{op}?serviceKey={key_param(self.key)}&{q}"
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/xml"})
        with self._lock:
            self.calls += 1
        last = None
        for i in range(3):
            if self.deadline and time.time() > self.deadline:
                break
            wait = 45
            if self.deadline:
                wait = max(12, min(45, self.deadline - time.time()))
            try:
                with urllib.request.urlopen(req, timeout=wait) as r:
                    self.quota_hit = 0
                    return r.read().decode("utf-8", "replace").strip()
            except Exception as e:  # noqa: BLE001
                last = e
                if getattr(e, "code", None) == 429:
                    self.quota_hit += 1
                    break  # 한도 초과는 재시도해도 소용없다
                time.sleep(3 * (i + 1))
        raise RuntimeError(f"{op} 요청 실패: {type(last).__name__} {str(last)[:80]}")

    def rows(self, op: str, **params) -> tuple[int, list[dict], ET.Element | None]:
        raw = self.raw(op, **params)
        if raw.startswith("{"):
            d = json.loads(raw)
            return int(d.get("totalCount") or 0), d.get("list") or [], None
        root = ET.fromstring(raw)
        err = root.findtext(".//returnAuthMsg") or root.findtext(".//errMsg")
        if err:
            raise RuntimeError(f"인증/요청 오류: {err}")
        total = 0
        for el in root.iter():
            if el.tag.lower() == "totalcount" and (el.text or "").strip().isdigit():
                total = int(el.text.strip())
                break
        out = []
        lst = root.find("list")
        for data in (lst if lst is not None else []):
            f = {}
            for c in data:
                if c.get("key") is not None:
                    k, v = c.get("key"), (c.get("value") or "").strip()
                    if k in f and v:
                        f.setdefault(k + "_all", [f[k]]).append(v)
                    else:
                        f[k] = v
            if f:
                out.append(f)
        return total, out, root


def mask(v: str) -> str:
    v = str(v)
    if "serviceKey" in v or "imageId" in v:
        return re.sub(r"(serviceKey|imageId)=[^&]+", r"\1=***", v)[:90]
    return v[:80]


# 작가 이름으로 찾기(--artists): 조선·근대 한국 화가. 목록 검색(name)에 작가 이름을 넣고,
# 상세의 작가 칸에 그 이름이 있는 소장품만 받는다(다른 작가·같은 글자 유물은 버린다).
ARTISTS = ["정선", "김홍도", "신윤복", "김정희", "안견", "장승업", "김득신", "이인문", "강세황", "심사정", "윤두서", "이암", "조희룡",
           "김명국", "허련", "이정", "김응환", "이재관", "남계우", "채용신", "김준근", "이한철", "신사임당", "최북", "정수영", "변상벽",
           "안중식", "조석진", "이도영", "김윤겸", "이징", "전기", "정약용", "이하응", "김수철", "이상범", "변관식", "이당 김은호", "고희동",
           "나혜석", "이중섭", "박수근", "장욱진"]


def probe(api: Api):
    tot, rows, _ = api.rows("list", name="산수", numOfRows=3, pageNo=1)
    print(f"[probe] list total={tot} rows={len(rows)}")
    for r in rows[:2]:
        print("  list fields:", {k: mask(v) for k, v in r.items()})
    if rows:
        tot, d, root = api.rows("detail", id=rows[0]["id"])
        print(f"[probe] detail rows={len(d)}")
        for r in d[:3]:
            print("  detail fields:", {k: mask(v) for k, v in r.items()})
        if root is not None:
            tags = sorted({el.tag for el in root.iter()})
            print("  detail tags:", tags)
            txt = ET.tostring(root, encoding="unicode")
            for m in re.finditer(r"공공누리|KOGL|kogl|copyright|license|저작", txt):
                print("  rights hint:", mask(txt[max(0, m.start() - 120): m.start() + 120]))
    # 용도/기능 분류 코드 체계 (PS09) — 목록 응답의 purposeCode 로 교과서류를 상세 조회 없이 걸러내기 위해
    for pc in ("PS09", "PS09009", "PS09009003"):
        try:
            tot, rs, _ = api.rows("code", parentCode=pc, numOfRows=100, pageNo=1)
            print(f"[probe] code {pc} total={tot}:", " | ".join(f"{r.get('code')}={r.get('nameKr') or r.get('name')}" for r in rs))
        except Exception as e:  # noqa: BLE001
            print(f"[probe] code {pc} 실패: {str(e)[:100]}")
    # 전수 수집 가능성: 키워드 없이·기관 코드로 목록을 받을 수 있는지, 한 번에 몇 건까지 받는지
    for label, params in (("키워드 없음", {}), ("museumCode=PS01003027001", {"museumCode": "PS01003027001"}),
                          ("pageSize 100", {"numOfRows": 100})):
        try:
            kw = {"numOfRows": 3, "pageNo": 1}
            kw.update(params)
            tot, rows, _ = api.rows("list", **kw)
            print(f"[probe] list {label}: total={tot} rows={len(rows)}", [{k: mask(v) for k, v in rows[0].items() if k in ("id", "museumCode", "museumName2", "glsv")}] if rows else "")
        except Exception as e:  # noqa: BLE001
            print(f"[probe] list {label} 실패: {str(e)[:120]}")
    for op, params in (("code", {"parentCode": ""}), ("code", {})):
        try:
            tot, rows, _ = api.rows(op, numOfRows=30, **params)
            print(f"[probe] {op} {params} total={tot}", [{k: mask(v) for k, v in r.items()} for r in rows[:30]])
            break
        except Exception as e:  # noqa: BLE001
            print(f"[probe] {op} {params} 실패: {e}")


def probe_new(key: str):
    """2026-12 e뮤지엄 안내: 기존 '전국 박물관 유물정보' OpenAPI 는 신규 'e뮤지엄 박물관 소장품 정보'로 대체(기존 주소는 90일 유지 후 중단).
    새 주소가 같은 키로 열리는지 확인한다 (키·토큰은 가린다)."""
    for base in ("https://www.emuseum.go.kr/openapi", "http://www.emuseum.go.kr/openapi", "https://apis.data.go.kr/1371028/openapi"):
        for op, q in (("relic/list", "name=%EC%82%B0%EC%88%98&numOfRows=2&pageNo=1"), ("code", "")):
            url = f"{base}/{op}?serviceKey={key_param(key)}&{q}"
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=40) as r:
                    body = r.read().decode("utf-8", "replace")
                    codes = re.findall(r"<(resultCode|resultMsg|totalCount)>([^<]*)<", body)
                    print(f"[probe-new] {base}/{op} → HTTP {r.status} · {len(body)}자 · {codes}")
            except Exception as e:  # noqa: BLE001
                print(f"[probe-new] {base}/{op} → 실패 {type(e).__name__} {str(e)[:100]}")


NOT_ART = re.compile(r"교과용도서|학사자료|학습용교구|교수자료|교재|참고서|지도서")


def is_art_like(d: dict) -> bool:
    """분류(purposeName3·4)가 교과서·학사자료·학습교구면 미술 작품이 아니다 (한밭·제주·대구 교육박물관의 산수(算數) 교과서 등 — 2026-12-04)"""
    return not NOT_ART.search(" ".join(str(d.get(k) or "") for k in ("purposeName2", "purposeName3", "purposeName4")))


def kogl_type(f: dict) -> int | None:
    """공공누리 유형: 응답 필드 glsv (1~4, 'OPEN-API 가이드' 명세). 없으면 다른 필드에서 문구로 찾는다."""
    g = str(f.get("glsv") or "").strip()
    if g in ("1", "2", "3", "4"):
        return int(g)
    blob = " ".join(f"{k}={v}" for k, v in f.items() if not re.search(r"img", k, re.I))
    m = re.search(r"(?:공공누리|KOGL)[^0-9]{0,12}([1-4])\s*유형|제\s*([1-4])\s*유형|(?:kogl|copyright|license)\w*=\s*(?:type)?\s*0?([1-4])\b", blob, re.I)
    if not m:
        return None
    return int(next(g for g in m.groups() if g))


def fetch_bytes(url: str) -> bytes:
    if url and not url.startswith("http"):
        url = "http://" + url
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def ctype(data: bytes) -> tuple[str, str]:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg", "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    return "", ""


def to_webp(data: bytes, edge: int, quality: int) -> bytes | None:
    """RULE #74: EXIF 방향 반영 → 긴 변 edge 이하 → WebP. 실패하면 None (원본을 그대로 쓴다)."""
    try:
        from PIL import Image, ImageOps
        import io
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
        im.thumbnail((edge, edge))
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=quality, method=4)
        out = buf.getvalue()
        return out if 0 < len(out) < len(data) * 1.2 else None
    except Exception:  # noqa: BLE001
        return None


ADDED_BYTES = 0   # 이번 실행에서 R2 에 올린 바이트 (측정값에 더해 상한을 지킨다)


def r2_room() -> int:
    """R2 상한(config/r2_budget.json storage_limit_bytes)까지 남은 바이트. 측정값이 없으면 넉넉하다고 본다."""
    try:
        used = json.loads((ROOT / "data/state/r2_usage.json").read_text(encoding="utf-8"))["bytes"]
        limit = json.loads((ROOT / "config/r2_budget.json").read_text(encoding="utf-8"))["storage_limit_bytes"]
        return int(limit - used - ADDED_BYTES)
    except Exception:  # noqa: BLE001
        return 10**12


def img_size(data: bytes) -> tuple[int, int]:
    try:
        from PIL import Image
        import io
        return Image.open(io.BytesIO(data)).size
    except Exception:  # noqa: BLE001
        return 0, 0


def museum_slug(code: str, name: str) -> str:
    return "emu_" + (re.sub(r"[^0-9A-Za-z]", "", code or "") or hashlib.sha1(name.encode()).hexdigest()[:8]).lower()


def discover_museums(api: Api, known: set, state: dict) -> list[str]:
    """기관(소장처) 코드 목록 — 코드 API(PS01 아래)와 이미 받은 작품 ID 앞 13자리에서 모은다. 저장해 두고 이어 쓴다."""
    codes = set(state.get("museums") or [])
    codes |= {k[4:17] for k in known if k.startswith("emu_PS") and len(k) >= 17}
    if len(state.get("museums") or []) >= 50 and not state.get("rediscover"):
        return sorted(codes)  # 이미 찾아 둔 기관 코드는 다시 조회하지 않는다 (호출 절약)
    todo, seen = ["PS01"], set()
    while todo and api.ok() and len(seen) < 80:
        pc = todo.pop(0)
        if pc in seen:
            continue
        seen.add(pc)
        try:
            _, rs, _ = api.rows("code", parentCode=pc, numOfRows=100, pageNo=1)
        except Exception as e:  # noqa: BLE001
            print(f"  ! code {pc}: {str(e)[:80]}", file=sys.stderr)
            continue
        for r in rs:
            c = r.get("code") or ""
            if len(c) == 13 and c.startswith("PS01"):
                codes.add(c)
            elif c.startswith("PS01") and len(c) < 13:
                todo.append(c)
    state["museums"] = sorted(codes)
    print(f"[emuseum] 기관 코드 {len(codes)}곳 (코드 API 조회 {len(seen)}회)")
    return sorted(codes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--max-calls", type=int, default=800, help="이번 실행 최대 API 호출 (개발계정 하루 1,000회)")
    ap.add_argument("--budget", type=int, default=500, help="이번 실행 신규 작품 상한")
    ap.add_argument("--keywords", action="store_true", help="기관 전수 대신 예전 키워드 검색 방식으로 수집")
    ap.add_argument("--artists", action="store_true", help="기관 전수 대신 한국 화가 이름(ARTISTS)으로 검색해 수집")
    ap.add_argument("--max-seconds", type=int, default=600,
                    help="이번 실행 시간 상한(초). 시간이 다 되면 지금까지 모은 작품·커서를 저장하고 정상 종료한다")
    a = ap.parse_args()
    t0 = time.time()

    def left() -> float:
        return a.max_seconds - (time.time() - t0)
    key = os.environ.get("DATA_GO_KR_SERVICE_KEY", "").strip()
    if not key:
        print("[emuseum] DATA_GO_KR_SERVICE_KEY 가 없어 건너뜁니다.")
        return
    api = Api(key, a.max_calls)
    api.deadline = t0 + a.max_seconds
    if a.probe:
        probe(api)
        probe_new(key)
        return
    from lib.r2 import R2, public_url
    r2 = R2()
    if not r2.available:
        print("[emuseum] R2 를 쓸 수 없어 건너뜁니다 (이미지를 R2 에 올려야 화면에 보일 수 있음):", r2.reason)
        return
    node = catalog.current_node(a.node)
    state_path = catalog.state_dir(node) / "emuseum_state.json"
    state = catalog.load_json(state_path, {}) or {}
    ledger = catalog.node_dir(node) / "works.jsonl"
    known = set(state.get("seen") or [])
    for n in catalog.all_nodes_on_disk():
        for r in catalog.read_ledger(catalog.node_dir(n) / "works.jsonl"):
            if r.get("id", "").startswith("emu_"):
                known.add(r["id"])
    stat = {"list": 0, "detail": 0, "new": 0, "no_kogl": 0, "no_img": 0, "fail": 0}
    kogl_n: dict[int, int] = {}
    new_rows = []
    sweep = not (a.keywords or a.artists)
    targets = discover_museums(api, known, state) if sweep else []
    if sweep and not targets:
        print("[emuseum] 기관 코드를 얻지 못해 키워드 방식으로 진행합니다")
        sweep = False
    if not sweep:
        targets = ARTISTS if a.artists else QUERIES
    PAGE = 100 if sweep else 50
    qkey, ckey = ("qa", "qn") if a.artists else (("qs", "m") if sweep else ("qi", "q"))
    qi = int(state.get(qkey, 0))
    tried = 0
    timeout_hit = False
    while api.ok() and stat["new"] < a.budget and tried < len(targets) and left() > 30:
        q = targets[qi % len(targets)]
        cur = state.setdefault(ckey, {}).setdefault(q, {"page": 1})
        if cur.get("done"):
            qi += 1
            tried += 1
            continue
        try:
            total, rows, _ = api.rows("list", numOfRows=PAGE, pageNo=cur["page"], **({"museumCode": q} if sweep else {"name": q}))
        except Exception as e:  # noqa: BLE001
            print(f"  ! list {q}: {e}", file=sys.stderr)
            break
        stat["list"] += 1
        # 1) 목록 응답만으로 거를 수 있는 것은 상세 조회 없이 거른다 (공공누리 없음·이미지 없음·이미 받음·미술이 아닌 것으로 확인된 분류)
        pending = []
        for f in rows:
            wid = "emu_" + str(f.get("id") or "")
            if wid == "emu_" or wid in known:
                continue
            if str(f.get("glsv") or "").strip() not in ("1", "2", "3", "4"):
                stat["no_kogl"] += 1  # 공공누리 유형이 없는 소장품은 상세 조회도 하지 않는다 (호출 절약)
                known.add(wid)
                continue
            if not (f.get("imgThumUriL") or f.get("imgUri") or f.get("imgThumUriM")):
                stat["no_img"] += 1
                known.add(wid)
                continue
            cs = state.setdefault("code_stats", {}).get((f.get("purposeCode") or "")[:12])
            if cs and cs[1] >= 6 and cs[0] == 0:  # 이 용도 분류는 지금까지 전부 미술이 아니었다 → 상세 조회 생략 (자동 학습)
                stat["skip_code"] = stat.get("skip_code", 0) + 1
                known.add(wid)
                continue
            pending.append((wid, f))
        # 2) 상세 조회·이미지 받기·R2 올리기는 4개씩 동시에 (한 건씩 하면 600초에 135점뿐이었다)
        def work(wid, f):
            if not api.ok() or left() <= 20:
                return "stop", None
            try:
                _, det, _ = api.rows("detail", id=f["id"])
            except Exception as e:  # noqa: BLE001
                return "fail", f"detail {f['id']}: {e}"
            d = dict(f)
            for x in det:
                for k, v in x.items():
                    if v and not d.get(k):
                        d[k] = v
            if a.artists and q.split()[-1] not in (d.get("author") or ""):
                return "other", d  # 이름만 같은 다른 작가·유물
            if not is_art_like(d):  # 교과서·교구·학사자료는 미술 작품이 아니다 — 이미지도 올리지 않는다
                return "not_art", d
            kt = kogl_type(d)
            if not kt:
                return "no_kogl", d
            try:
                big = fetch_bytes(d.get("imgUri") or d.get("imgThumUriL"))
                th = fetch_bytes(d.get("imgThumUriL") or d.get("imgThumUriM") or d.get("imgUri"))
            except Exception as e:  # noqa: BLE001
                return "fail", f"image {f['id']}: {type(e).__name__}"
            if len(big) > 8_000_000:
                big = th
            ct, ext = ctype(big)
            ct2, ext2 = ctype(th)
            if not ct or not ct2:
                return "no_img", d
            if kt in (1, 2):  # 변경이 허용되는 유형(출처표시·비영리)만 RULE #74 WebP 로 줄인다. 3·4(변경금지)는 원본 그대로
                wb, wt = to_webp(big, 2400, 85), to_webp(th, 640, 80)
                if wb:
                    big, ct, ext = wb, "image/webp", "webp"
                if wt:
                    th, ct2, ext2 = wt, "image/webp", "webp"
            k1 = f"att/v1/blobs/{hashlib.sha256(big).hexdigest()}.{ext}"  # 원본 그대로 (변환·자르기 없음)
            k2 = f"att/v1/blobs/{hashlib.sha256(th).hexdigest()}.{ext2}"
            global ADDED_BYTES
            r2.put(k1, big, ct)
            r2.put(k2, th, ct2)
            ADDED_BYTES += len(big) + len(th)
            w, h = img_size(big)
            mname = d.get("museumName2") or d.get("museumName1") or "e뮤지엄"
            title = d.get("nameKr") or d.get("name") or ""
            return "new", {
                "id": wid, "museum": mname, "museum_id": museum_slug(d.get("museumCode", ""), mname), "museum_en": "",
                "source": "e뮤지엄 (국립중앙박물관 운영)", "title": title, "title_en": d.get("nameEn") or "", "title_cn": d.get("nameCn") or "",
                "artist": re.sub(r"\s*\([^)]*\)\s*$", "", d.get("author") or "") or "작가 미상", "artist_en": "",
                "year": d.get("nationalityName2") or d.get("periodName") or "",
                "nationality": d.get("nationalityName1") or "", "medium": d.get("materialName1") or d.get("materialName") or "",
                "dimensions": d.get("sizeInfo") or "", "classification": " · ".join(filter(None, [d.get("purposeName3"), d.get("purposeName4")])),
                "designation": d.get("designationInfo") or "",
                "relic_no": d.get("relicNo") or "", "desc": (d.get("desc") or "")[:1200],
                "remote_image_url": public_url(k1), "remote_thumb_url": public_url(k2), "width": w, "height": h,
                "license": f"KOGL Type {kt}", "kogl": kt, "license_url": KOGL_URL.format(kt),
                "no_crop": kt in (3, 4), "credit": f"{mname} · e뮤지엄", "korean": (d.get("nationalityName1") or "한국") == "한국",
                "genre": "painting" if re.search(r"회화|서예|글씨|탁본", " ".join(str(d.get(k) or "") for k in ("purposeName2", "purposeName3", "purposeName4"))) else "object",
                "source_url": f"https://www.emuseum.go.kr/detail?relicId={d.get('id')}", "harvested_at": catalog.now_iso(), "collected_by": node,
            }, kt

        from concurrent.futures import ThreadPoolExecutor
        for i in range(0, len(pending), 16):
            if r2_room() < 120_000_000:
                print("[emuseum] R2 저장 상한에 가까워 이번 수집을 접습니다 (config/r2_budget.json storage_limit_bytes)")
                break
            if not api.ok() or stat["new"] >= a.budget or left() <= 20:
                timeout_hit = left() <= 20
                break
            chunk = pending[i:i + 16]
            with ThreadPoolExecutor(int(os.environ.get('EMUSEUM_THREADS', '4'))) as ex:
                results = list(ex.map(lambda wf: work(*wf), chunk))
            for (wid, f), res in zip(chunk, results):
                kind = res[0]
                if kind == "stop":
                    continue
                stat["detail"] += 1 if kind != "fail" else 0
                if kind == "fail":
                    stat["fail"] += 1
                    print(f"  ! {res[1]}", file=sys.stderr)
                    continue
                if kind == "other":
                    continue  # 기관 전수 때 다시 볼 수 있게 '봤다'로 표시하지 않는다
                known.add(wid)
                cs = state.setdefault("code_stats", {}).setdefault((f.get("purposeCode") or "")[:12], [0, 0])
                if kind == "not_art":
                    stat["not_art"] = stat.get("not_art", 0) + 1
                    cs[1] += 1
                    continue
                if kind == "no_kogl":
                    stat["no_kogl"] += 1
                elif kind == "no_img":
                    stat["no_img"] += 1
                elif kind == "new":
                    row, kt = res[1], res[2]
                    new_rows.append(row)
                    stat["new"] += 1
                    kogl_n[kt] = kogl_n.get(kt, 0) + 1
                    cs[0] += 1
            if len(new_rows) >= 25:
                catalog.append_ledger(ledger, new_rows)
                new_rows = []
                state["seen"] = sorted(k for k in known if k.startswith("emu_"))[-20000:]
                catalog.save_json(state_path, state)
        cur["page"] += 1
        cur["done"] = (cur["page"] - 1) * PAGE >= total
        if sweep or cur["done"] or stat["new"] >= a.budget:
            qi += 1  # 전수 순회는 페이지마다 다음 기관으로 넘어가 모든 기관이 고루 쌓이게 한다
        state[qkey] = qi % len(targets)
    catalog.append_ledger(ledger, new_rows)
    state["seen"] = sorted(k for k in known if k.startswith("emu_"))[-20000:]
    catalog.save_json(state_path, state)
    if timeout_hit:
        print(f"[emuseum] 시간 상한({a.max_seconds}초) 도달 — {stat['new']}점까지 저장하고 다음 회차로 이어갑니다")
    print(f"[emuseum] 호출 {api.calls}회 · 신규 {stat['new']}점 (공공누리 유형별 {kogl_n}) · 분류 학습으로 건너뜀 {stat.get('skip_code', 0)} · 교과서류 제외 {stat.get('not_art', 0)} · 유형 미확인 {stat['no_kogl']} · 이미지 없음 {stat['no_img']} · 실패 {stat['fail']}")


if __name__ == "__main__":
    main()
