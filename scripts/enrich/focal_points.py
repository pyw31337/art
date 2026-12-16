#!/usr/bin/env python3
"""
작품·사진마다 '주인공(초점)' 위치를 이미지에서 실제로 찾아 data/enrich/focal.json 에 기록한다 (증분).

왜: 액자(시네마틱·꽉 채우기)·히어로·썸네일이 화면 비율에 맞춰 그림을 자를 때 예전에는
제목 키워드로 "인물화면 위쪽 28%" 같은 고정값을 썼다. 그래서 '마담 X' 같은 전신 초상은
얼굴이 잘리고 드레스만 보였다. 이제는 그림마다
  1) 얼굴 검출 (OpenCV YuNet, 좌우 반전까지 검사) → 얼굴(여럿이면 주요 얼굴 묶음)이 주인공
  2) 얼굴이 없거나 아주 작은 군중이면 → 돌출 영역(saliency, U²-Netp) 중심과 핵심 상자
  3) 둘 다 약하면 → 중앙 (k=0)
  (얼굴이 안 잡히면 사람 상자(YOLOX)의 위쪽, 또는 제목이 인물화일 때 주제 위쪽을 '머리 자리'(k=4)로 보호)
결과 한 줄: id → [cx, cy, x0, y0, x1, y1, k]  (0~1 정규화 좌표, k: 0 중앙 · 1 얼굴 · 2 돌출 · 3 수동 · 4 머리 자리 추정)
  - (cx, cy): 화면 안에 두고 싶은 초점
  - (x0..y1): 잘려서는 안 되는 상자 (얼굴은 머리카락·턱까지 넉넉히)
수동 보정은 data/enrich/focal_manual.json 에 같은 형식으로 두면 빌드가 우선 적용한다.
분석에 실패한 이미지는 기록하지 않고(가짜 값 금지) focal_fail.json 에 횟수만 남겨 3회 넘으면 건너뛴다.

사용:
    pip install opencv-python-headless onnxruntime numpy Pillow
    python3 scripts/enrich/focal_points.py --budget 1500
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import re
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "enrich" / "focal.json"
FAIL = ROOT / "data" / "enrich" / "focal_fail.json"
LISTS = ROOT / "data" / "v2" / "lists"
MODEL_DIR = Path(os.environ.get("LETSART_MODEL_DIR", Path.home() / ".cache" / "letsart" / "models"))
MODELS = {
    "yunet.onnx": "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "u2netp.onnx": "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx",
    "yolox_s.onnx": "https://github.com/opencv/opencv_zoo/raw/main/models/object_detection_yolox/object_detection_yolox_2022nov.onnx",
}
# 제목으로 본 '인물화' 힌트 (얼굴 검출이 실패한 표현주의 초상 등에서 머리 자리를 지키는 데만 쓴다)
PORTRAIT_HINT = re.compile(r"초상|자화상|부인|여인|소녀|소년|남자|여자|신사|숙녀|아이|어머니|아버지|박사|마담|왕비|왕자|공주|성모|"
                           r"portrait|self-portrait|madame|mrs\.?|mme|lady|woman|girl|boy|\bman\b|head of|bust", re.I)
UA = "LetsArt-Focal/1.0 (+https://github.com/pyw31337/art)"
ANALYZE_LONG = 800  # 분석 해상도 (긴 변)


def ensure_models():
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in MODELS.items():
        p = MODEL_DIR / name
        if not p.exists() or p.stat().st_size < 10000:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                p.write_bytes(r.read())


def analysis_url(it: dict) -> str:
    """분석용으로 적당한 크기(500~1000px)의 이미지 주소."""
    th, im = it.get("th") or "", it.get("im") or ""
    if "images.unsplash.com" in th:
        return re.sub(r"([?&])w=\d+", r"\1w=800", th)
    if "/thumbnails/" in th and "r2.dev" in th:      # 에코 갤러리 썸네일은 252px 라 작다 → 원화(1920px)
        return im or th
    if "artic.edu/iiif" in im:
        return im
    if "nasa.gov" in th or "metmuseum.org" in th or "clevelandart.org" in th or "wikimedia.org" in th:
        return th
    if "/featured/thumbs/" in th:                    # 대표작 썸네일은 작다 → 원화
        return im or th
    return th or im


_tl = threading.local()


def nets():
    if not hasattr(_tl, "face"):
        import cv2
        import onnxruntime as ort
        cv2.setNumThreads(1)
        _tl.face = cv2.FaceDetectorYN.create(str(MODEL_DIR / "yunet.onnx"), "", (320, 320), 0.7, 0.3, 200)
        so = ort.SessionOptions()
        so.intra_op_num_threads = 1
        so.inter_op_num_threads = 1
        so.enable_cpu_mem_arena = False
        _tl.sal = ort.InferenceSession(str(MODEL_DIR / "u2netp.onnx"), so, providers=["CPUExecutionProvider"])
        _tl.person = PersonDetector(str(MODEL_DIR / "yolox_s.onnx"))
    return _tl.face, _tl.sal


class PersonDetector:
    """YOLOX-S (COCO) 의 'person' 클래스만 — 얼굴이 안 잡히는 뒷모습·작은 전신·양식화된 인물용"""

    def __init__(self, path):
        import cv2
        import numpy as np
        self.net = cv2.dnn.readNet(path)
        self.S = 640
        g, st = [], []
        for s in (8, 16, 32):
            n = self.S // s
            xv, yv = np.meshgrid(np.arange(n), np.arange(n))
            grid = np.stack((xv, yv), 2).reshape(1, -1, 2)
            g.append(grid)
            st.append(np.full((*grid.shape[:2], 1), s))
        self.grids = np.concatenate(g, 1)[0]
        self.strides = np.concatenate(st, 1)[0]

    def detect(self, bgr, thr=0.4):
        import cv2
        import numpy as np
        h, w = bgr.shape[:2]
        r = min(self.S / h, self.S / w)
        pad = np.full((self.S, self.S, 3), 114, np.uint8)
        rs = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), (max(1, int(w * r)), max(1, int(h * r))))
        pad[: rs.shape[0], : rs.shape[1]] = rs
        self.net.setInput(np.transpose(pad.astype(np.float32), (2, 0, 1))[None])
        d = self.net.forward(self.net.getUnconnectedOutLayersNames())[0][0].copy()
        d[:, :2] = (d[:, :2] + self.grids) * self.strides
        d[:, 2:4] = np.exp(d[:, 2:4]) * self.strides
        sc = d[:, 4] * d[:, 5]
        m = sc > thr
        if not m.any():
            return []
        b, sc = d[m, :4], sc[m]
        xywh = np.stack([b[:, 0] - b[:, 2] / 2, b[:, 1] - b[:, 3] / 2, b[:, 2], b[:, 3]], 1)
        out = []
        for k in np.array(cv2.dnn.NMSBoxes(xywh.tolist(), sc.tolist(), thr, 0.5)).flatten():
            x, y, bw, bh = (xywh[k] / r).tolist()
            x0, y0, x1, y1 = max(0.0, x), max(0.0, y), min(float(w), x + bw), min(float(h), y + bh)
            out.append((x0 / w, y0 / h, (x1 - x0) / w, (y1 - y0) / h, float(sc[k])))
        return out


def fetch(url: str) -> bytes:
    last = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            code = getattr(e, "code", 0)
            if code in (403, 404, 410):
                break
            time.sleep(1.5 * (i + 1) + (5 if code == 429 else 0))
    raise last


def detect_faces(bgr):
    """정규화된 얼굴 목록 [(x, y, w, h, score)] — 원본 + 좌우 반전, NMS."""
    import cv2
    import numpy as np
    face, _ = nets()
    h, w = bgr.shape[:2]
    found = []
    for flip in (False, True):
        img = cv2.flip(bgr, 1) if flip else bgr
        face.setInputSize((w, h))
        _, f = face.detect(img)
        if f is None:
            continue
        for r in f:
            x, y, fw, fh, sc = float(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[-1])
            if flip:
                x = w - x - fw
            found.append([x / w, y / h, fw / w, fh / h, sc])
    # NMS
    found.sort(key=lambda r: -r[4])
    keep = []
    for r in found:
        ok = True
        for k in keep:
            ix = max(0, min(r[0] + r[2], k[0] + k[2]) - max(r[0], k[0]))
            iy = max(0, min(r[1] + r[3], k[1] + k[3]) - max(r[1], k[1]))
            inter = ix * iy
            if inter / (r[2] * r[3] + k[2] * k[3] - inter + 1e-9) > 0.3:
                ok = False
                break
        if ok:
            keep.append(r)
    # 너무 작은 것(긴 변 대비 1.5% 미만)·화면 비율에 맞지 않는 상자는 오검출로 본다
    out = []
    for x, y, fw, fh, sc in keep:
        side = max(fw * w, fh * h) / max(w, h)
        asp = (fw * w) / max(1e-6, fh * h)
        if side < 0.015 or not (0.45 < asp < 1.6):
            continue
        out.append((x, y, fw, fh, sc))
    return out


def saliency(bgr):
    """U²-Netp 돌출 맵 → (cx, cy, x0, y0, x1, y1, 강도) 또는 None."""
    import cv2
    import numpy as np
    _, sal = nets()
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    x = cv2.resize(rgb, (320, 320), interpolation=cv2.INTER_AREA).astype(np.float32)
    x = x / max(1.0, float(x.max()))
    x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
    x = x.transpose(2, 0, 1)[None]
    m = sal.run(None, {sal.get_inputs()[0].name: x})[0][0, 0]
    lo, hi = float(m.min()), float(m.max())
    if hi - lo < 1e-6:
        return None
    m = (m - lo) / (hi - lo)
    mask = (m > 0.5).astype(np.uint8)
    frac = float(mask.mean())
    if frac < 0.004 or frac > 0.9:
        return None
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if n <= 1:
        return None
    areas = stats[1:, cv2.CC_STAT_AREA]
    big = areas.max()
    sel = np.zeros_like(mask)
    for i, a in enumerate(areas, start=1):
        if a >= 0.2 * big:
            sel[lab == i] = 1
    wmap = m * sel
    tot = float(wmap.sum())
    if tot <= 0:
        return None
    ys, xs = np.mgrid[0:320, 0:320]
    cx = float((wmap * xs).sum() / tot) / 320
    cy = float((wmap * ys).sum() / tot) / 320
    # 핵심 상자: 질량 10~90% 분위 (가장자리 잔털 제외)
    px = np.cumsum(wmap.sum(0)) / tot
    py = np.cumsum(wmap.sum(1)) / tot
    x0 = float(np.searchsorted(px, 0.10)) / 320
    x1 = float(np.searchsorted(px, 0.90) + 1) / 320
    y0 = float(np.searchsorted(py, 0.10)) / 320
    y1 = float(np.searchsorted(py, 0.90) + 1) / 320
    strength = float(m[sel > 0].mean()) * (1.0 - abs(frac - 0.25))
    return cx, cy, x0, y0, x1, y1, strength


def clamp01(v):
    return max(0.0, min(1.0, v))


RAW = ROOT / "data" / "enrich" / "focal_raw.jsonl"  # (선택) 원시 검출값 — 판정 규칙을 바꿀 때 다시 받지 않고 재계산


def save_json_atomic(path: Path, value: dict) -> None:
    """중단 시 기존 원장이나 부분 기록을 훼손하지 않고 교체한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def analyze(data: bytes, hint: bool = False, use_person: bool = True):
    import cv2
    import numpy as np
    from PIL import Image, ImageOps
    im = Image.open(io.BytesIO(data))
    im = ImageOps.exif_transpose(im).convert("RGB")
    s = ANALYZE_LONG / max(im.size)
    if s < 1:
        im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    elif max(im.size) < 500:  # 작은 썸네일은 키워서 작은 얼굴도 잡히게
        s2 = 640 / max(im.size)
        im = im.resize((round(im.width * s2), round(im.height * s2)), Image.BICUBIC)
    bgr = np.array(im)[:, :, ::-1].copy()
    faces = detect_faces(bgr)
    sal = saliency(bgr)
    persons = _tl.person.detect(bgr) if use_person and not any(f[4] >= 0.8 for f in faces) else []
    raw = {"faces": [[round(v, 4) for v in f] for f in faces], "sal": [round(v, 4) for v in sal] if sal else None,
           "persons": [[round(v, 4) for v in p] for p in persons]}
    return decide(faces, sal, persons, hint), raw


def decide(faces, sal, persons=(), hint=False):
    """얼굴 · 돌출 영역 · 사람 상자 · 인물화 힌트 → [cx, cy, x0, y0, x1, y1, k]
    k: 1 얼굴 · 4 머리 자리 추정(사람 상자/인물화의 주제 위쪽) · 2 돌출 영역 · 0 중앙"""
    def inside(f, box, pad=0.08):
        cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
        return box[0] - pad <= cx <= box[2] + pad and box[1] - pad <= cy <= box[3] + pad

    sal_ok = bool(sal and sal[6] > 0.25)
    sbox = sal[2:6] if sal_ok else None
    # 작은 얼굴은 확신이 높고(0.85+) 주제 영역 안에 있을 때만 주인공으로 본다 (풍경 속 오검출·구석 인물 배제)
    kept = []
    for f in faces:
        side, sc = max(f[2], f[3]), f[4]
        in_sal = bool(sbox) and inside(f, sbox)
        if sc >= 0.9 and (side >= 0.03 or in_sal or not sbox):
            kept.append(f)
        elif sc >= 0.8 and (side >= 0.06 or in_sal):
            kept.append(f)
        elif sc >= 0.7 and side >= 0.06 and in_sal:
            kept.append(f)
    if kept:
        wts = [f[2] * f[3] * f[4] ** 2 for f in kept]
        top = max(wts)
        main = kept[wts.index(top)]
        group = [f for f, wt in zip(kept, wts) if wt >= 0.3 * top]
        # 아주 작은 얼굴 여럿(군중·풍경 속 인물)이면 장면 전체가 주제 → 돌출 영역 우선
        crowd = main[2] * main[3] < 0.0025 and len(kept) >= 3 and sal_ok
        if not crowd:
            x0 = min(f[0] - 0.35 * f[2] for f in group)
            x1 = max(f[0] + 1.35 * f[2] for f in group)
            y0 = min(f[1] - 0.5 * f[3] for f in group)
            y1 = max(f[1] + 1.3 * f[3] for f in group)
            wsum = sum(f[2] * f[3] for f in group)
            cx = sum((f[0] + f[2] / 2) * f[2] * f[3] for f in group) / wsum
            cy = sum((f[1] + f[3] / 2) * f[2] * f[3] for f in group) / wsum
            return [cx, cy, x0, y0, x1, y1, 1]
    # 얼굴은 못 찾았지만 사람이 뚜렷하면(서 있거나 앉은 세로형 상자) 머리 자리 = 상자 위쪽 30%
    people = [p for p in persons if p[4] >= 0.4 and p[2] * p[3] >= 0.05 and p[3] >= p[2] * 0.8]
    if people:
        p = max(people, key=lambda p: p[2] * p[3] * p[4])
        x0, y0, pw, ph = p[0], p[1], p[2], p[3]
        hx0, hx1 = x0 + 0.1 * pw, x0 + 0.9 * pw
        return [x0 + pw / 2, y0 + 0.13 * ph, hx0, max(0.0, y0 - 0.02), hx1, y0 + 0.3 * ph, 4]
    # 제목이 인물화인데 아무것도 못 찾았으면: 주제(돌출 영역) 위쪽 35% 를 머리 자리로 보호
    if hint and sal_ok:
        cx, cy, x0, y0, x1, y1, _ = sal
        hy1 = y0 + 0.35 * (y1 - y0)
        return [cx, y0 + 0.15 * (y1 - y0), x0, max(0.0, y0 - 0.02), x1, hy1, 4]
    if sal_ok:
        cx, cy, x0, y0, x1, y1, _ = sal
        return [cx, cy, x0, y0, x1, y1, 2]
    return [0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0]


def round_rec(r):
    cx, cy, x0, y0, x1, y1, k = r
    v = [clamp01(cx), clamp01(cy), clamp01(x0), clamp01(y0), clamp01(x1), clamp01(y1)]
    return [round(a, 3) for a in v] + [int(k)]


def all_items():
    seen = {}
    for f in glob.glob(str(LISTS / "**" / "*.json"), recursive=True):
        try:
            d = json.loads(Path(f).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for it in d.get("items", []):
            if it.get("i") and it["i"] not in seen:
                seen[it["i"]] = it
    return seen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=1500, help="이번 실행에서 분석할 최대 개수")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--works-first", action="store_true", default=True)
    ap.add_argument("--only", default="", help="쉼표로 구분한 작품 id 만 (재분석)")
    ap.add_argument("--raw", action="store_true", help="원시 검출값을 focal_raw.jsonl 에 덧붙임 (로컬 분석용, 커밋하지 않음)")
    ap.add_argument("--skip-host", default="", help="쉼표로 구분한 호스트는 건너뜀 (예: www.artic.edu)")
    args = ap.parse_args()

    try:
        done = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        done = {}
    try:
        fails = json.loads(FAIL.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        fails = {}
    items = all_items()
    if not items:
        print("data/v2/lists 가 없습니다. build_site_data.py 를 먼저 실행하세요.", file=sys.stderr)
        return 1
    skip_hosts = [h for h in args.skip_host.split(",") if h]
    if args.only:
        todo = [items[i] for i in args.only.split(",") if i in items]
    else:
        todo = [it for i, it in items.items() if i not in done and fails.get(i, 0) < 3]
        todo = [it for it in todo if not any(h in analysis_url(it) for h in skip_hosts)]
        todo.sort(key=lambda it: ("q" in it, -int(bool(it.get("s")))))  # 작품 먼저, 해설 있는 대표작 먼저
    todo = todo[: args.budget]
    if not todo:
        print(f"초점 분석할 새 항목 없음 · 누적 {len(done):,}")
        return 0
    ensure_models()

    lock = threading.Lock()
    stat = {"face": 0, "head": 0, "sal": 0, "center": 0, "fail": 0}
    t0 = time.time()

    def job(it):
        try:
            hint = bool(PORTRAIT_HINT.search(f"{it.get('t') or ''}"))
            rec, raw = analyze(fetch(analysis_url(it)), hint, use_person="q" not in it)  # 풍경 사진은 사람 상자 검사 생략
            return it["i"], round_rec(rec), raw
        except Exception:  # noqa: BLE001
            return it["i"], None, None

    n = 0
    rawf = open(RAW, "a", encoding="utf-8") if args.raw else None
    def results(ex):
        for a in range(0, len(todo), 200):  # 조금씩 나눠 제출 (메모리·멈춤 방지)
            yield from ex.map(job, todo[a: a + 200])

    with ThreadPoolExecutor(args.workers) as ex:
        for wid, rec, raw in results(ex):
            n += 1
            with lock:
                if rawf and raw:
                    rawf.write(json.dumps({"i": wid, **raw}, separators=(",", ":")) + "\n")
                if rec:
                    done[wid] = rec
                    fails.pop(wid, None)
                    stat[{1: "face", 4: "head", 2: "sal", 0: "center"}[rec[6]]] += 1
                else:
                    fails[wid] = fails.get(wid, 0) + 1
                    stat["fail"] += 1
            if n % 100 == 0:
                print(f"  {n:,}/{len(todo):,} {stat} {time.time() - t0:.0f}s", flush=True)
                save_json_atomic(OUT, done)

    if rawf:
        rawf.close()
    save_json_atomic(OUT, done)
    save_json_atomic(FAIL, fails)
    print(f"초점 분석: 얼굴 {stat['face']} · 머리 추정 {stat['head']} · 돌출 {stat['sal']} · 중앙 {stat['center']} · 실패 {stat['fail']} · 누적 {len(done):,} ({time.time() - t0:.0f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
