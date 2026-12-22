"""외장하드 마스터 볼트 경로 (RULE #78 & 분산 수집 표준).
회사 맥미니는 로컬 SSD 잔여 용량 고갈 방지를 위해 100% 외장하드 직행 강제(Zero Local Disk Policy).
집 아이맥은 외장하드 우선, 부재 시 로컬 스테이징(~/LETS_DATA_STAGING)에 격리 후 이관.
"""
from __future__ import annotations

import os
import platform
import socket
import time
from pathlib import Path


def get_node_id() -> str:
    """현재 실행 노드 식별 ('macmini' vs 'imac')"""
    if os.environ.get("LETSART_NODE_ID"):
        return os.environ["LETSART_NODE_ID"].strip().lower()
    # 렛츠아트 노드 이름(LETSART_NODE / ~/.letsart_node)을 먼저 따른다: home-imac → imac, office-macmini → macmini
    name = os.environ.get("LETSART_NODE", "")
    ptr = Path.home() / ".letsart_node"
    if not name and ptr.exists():
        try:
            name = ptr.read_text(encoding="utf-8").strip()
        except Exception:
            name = ""
    if name.lower() == "ci" or os.environ.get("GITHUB_ACTIONS") == "true":
        return "ci"  # GitHub Actions: 외장하드가 없다 (R2 에만 올린다)
    if "imac" in name.lower():
        return "imac"
    if "macmini" in name.lower():
        return "macmini"
    host = socket.gethostname().lower()
    if "imac" in host:
        return "imac"
    return "macmini"


IMAGE_NAMES = ("LETS-Developer.sparsebundle",)


def _image_candidates() -> list[Path]:
    """외장하드에 볼트가 디스크 이미지(.sparsebundle)로 들어 있는 경우 (exFAT 외장하드에 APFS 이미지).
    주의: exFAT 외장하드는 폴더 목록 읽기(ls/glob)가 멈출 때가 있어, 정해진 경로만 stat 으로 확인한다."""
    out: list[Path] = []
    if os.environ.get("LETSART_VAULT_IMAGE"):
        out.append(Path(os.environ["LETSART_VAULT_IMAGE"]))
    ptr = Path.home() / ".letsart" / "vault_image"
    if ptr.exists():
        try:
            val = ptr.read_text(encoding="utf-8").strip()
            if val:
                out.append(Path(val))
        except Exception:
            pass
    vols = Path("/Volumes")
    if vols.exists():
        for v in sorted(vols.iterdir()):  # /Volumes 자체 목록은 안전
            for name in IMAGE_NAMES:
                out += [v / "Developer" / name, v / name]
    return [c for c in out if c.exists()]


def _mounted_images() -> list[tuple[str, str]]:
    """(이미지 경로, 마운트 위치) — 파일 시스템을 건드리지 않고 hdiutil 로만 확인"""
    import plistlib
    import subprocess
    try:
        info = plistlib.loads(subprocess.run(["hdiutil", "info", "-plist"], capture_output=True, timeout=60).stdout)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for im in info.get("images", []):
        for ent in im.get("system-entities", []):
            if ent.get("mount-point"):
                out.append((im.get("image-path", ""), ent["mount-point"]))
    return out


def ensure_vault_image() -> Path | None:
    """볼트 이미지가 꽂혀 있는데 아직 열리지 않았으면 열어 둔다 (macOS, Finder 에 보이게 → ⏏ 로 꺼낼 수 있게).
    이미 열려 있으면 외장하드를 건드리지 않고 바로 돌려준다. 연결된 볼륨 경로 또는 None."""
    if platform.system() != "Darwin":
        return None
    import plistlib
    import subprocess
    for img, mnt in _mounted_images():
        if Path(img).name in IMAGE_NAMES or os.environ.get("LETSART_VAULT_IMAGE") == img:
            return Path(mnt)
    for img in _image_candidates():
        try:
            r = subprocess.run(["hdiutil", "attach", "-plist", str(img)], capture_output=True, timeout=300)
            if r.returncode == 0:
                for ent in plistlib.loads(r.stdout).get("system-entities", []):
                    if ent.get("mount-point"):
                        print(f"[vault] 외장하드의 볼트 이미지를 열었습니다: {img.name} → {ent['mount-point']}")
                        return Path(ent["mount-point"])
            else:
                print(f"[vault] 볼트 이미지를 열지 못했습니다 ({img.name}): {r.stderr.decode(errors='ignore').strip()[:200]}")
        except Exception as e:  # noqa: BLE001
            print(f"[vault] 볼트 이미지 확인 실패 ({img}): {e}")
    return None


def room(root: Path) -> dict:
    """볼트에 실제로 더 쓸 수 있는 공간(GB). 볼트가 디스크 이미지면 이미지를 담은 외장하드의 여유도 함께 본다.

    이미지 안쪽은 넉넉해 보여도 담고 있는 외장하드가 꽉 차면 쓰기가 끊겨 이미지가 깨진다."""
    import shutil
    u = shutil.disk_usage(root)
    out = {"free_gb": round(u.free / 1e9, 1), "total_gb": round(u.total / 1e9, 1)}
    if platform.system() == "Darwin":
        for img, mnt in _mounted_images():
            if Path(mnt) in (root, *root.parents):
                try:
                    out["host_free_gb"] = round(shutil.disk_usage(Path(img).parent).free / 1e9, 1)
                except OSError:
                    pass
    out["usable_gb"] = min(out["free_gb"], out.get("host_free_gb", out["free_gb"]))
    return out


VAULT_DIRS = ("blobs", "thumbs", "audio", "metadata", "ledger", "manifests", "checkpoints/tmp", "logs")
PROBLEMS: list[str] = []   # 이번 실행에서 건너뛴 고장 난 볼트 (하트비트에 남긴다)


def _missing_entries(d: Path) -> int:
    """폴더에 있어야 할 항목 수보다 덜 읽히는 개수. APFS·HFS+ 는 폴더의 링크 수 = 항목 수 + 2 이다.
    링크 수를 세지 않는 파일시스템(exFAT 등은 1)에서는 판단하지 않는다(0)."""
    expected = d.stat().st_nlink - 2
    return max(0, expected - len(os.listdir(d))) if expected > 0 else 0


def vault_problem(root: Path) -> str | None:
    """볼트가 고장 났으면 이유를, 쓸 수 있으면 None 을 돌려준다.

    2026-12-20 집 아이맥: 디스크 이미지의 APFS 가 손상돼 폴더가 '없는 것'처럼 보이고 만들 수도 없어
    매 실행이 시작하자마자 죽었다. 고장 난 볼트에는 파일을 쓰지 않는다."""
    try:
        for d in (".", *VAULT_DIRS):
            p = root / d
            p.mkdir(parents=True, exist_ok=True)   # 이름만 남고 내용이 사라진 폴더는 여기서 오류가 난다
            if platform.system() == "Darwin" and _missing_entries(p):
                n = _missing_entries(p)   # 다른 작업이 막 쓰는 중이었을 수 있어 한 번 더 센다
                if n:
                    return f"{d} 폴더 항목 {n:,}개가 읽히지 않음 (디스크 손상 의심)"
    except OSError as e:
        return f"읽기·쓰기 오류: {e}"
    return None


def find_vault(explicit: str | None = None, node: str | None = None) -> Path | None:
    """우선순위: 인자 > LETSART_VAULT_ROOT > ~/.letsart_vault_path > /Volumes/*/LETS_DATA_VAULT/services/art
    - macmini 노드: 외장하드 마운트 필수 (로컬 SSD 적재 절대 불가)
    - imac 노드: 외장하드 우선, 없으면 ~/LETS_DATA_STAGING/services/art 로컬 스테이징 사용
    """
    node = (node or get_node_id()).lower()
    cands: list[Path] = []

    if explicit:
        cands.append(Path(explicit))
    if os.environ.get("LETSART_VAULT_ROOT"):
        cands.append(Path(os.environ["LETSART_VAULT_ROOT"]))

    ptr = Path.home() / ".letsart_vault_path"
    if ptr.exists():
        try:
            val = ptr.read_text(encoding="utf-8").strip()
            if val:
                cands.append(Path(val))
        except Exception:
            pass

    found_image = False
    if node != "ci":
        mnt = ensure_vault_image()
        if mnt and (mnt / "LETS_DATA_VAULT" / "services" / "art").is_dir():
            cands.append(mnt / "LETS_DATA_VAULT" / "services" / "art")
            found_image = vault_problem(cands[-1]) is None  # 고장 났으면 아래에서 다른 외장하드를 찾는다. 정상으로 열려 있으면 다른 외장하드(exFAT 포함)는 뒤지지 않는다
    vols = Path("/Volumes")
    if vols.exists() and not found_image:
        for v in sorted(vols.iterdir()):
            unified = v / "LETS_DATA_VAULT" / "services" / "art"
            legacy = v / "LETSART_MASTER_VAULT"
            if unified.exists() and unified.is_dir():
                cands.append(unified)
            elif legacy.exists() and legacy.is_dir():
                cands.append(legacy)

    for c in cands:
        if c and c.exists() and c.is_dir():
            problem = vault_problem(c)
            if not problem:
                return c
            msg = f"{c}: {problem}"
            if msg not in PROBLEMS:
                PROBLEMS.append(msg)
                print(f"[vault] ✗ 고장 난 볼트라 쓰지 않습니다 — {msg}")

    # 노드별 폴백 정책
    if node == "ci":
        return None  # 서버 실행: 볼트 없이 (호출하는 쪽이 None 을 '외장하드 없음'으로 처리)
    if node == "macmini":
        raise RuntimeError(
            "[RULE #78 VIOLATION] 회사 맥미니에는 로컬 SSD 용량이 없습니다. "
            "외장하드 볼트(LETS_DATA_VAULT/services/art)가 연결돼 있어야 합니다."
        )

    # 아이맥(imac) 노드: 외장하드가 아직 연결되지 않았을 때 로컬 스테이징 허용
    staging = Path.home() / "LETS_DATA_STAGING" / "services" / "art"
    staging.mkdir(parents=True, exist_ok=True)
    return staging


class Vault:
    """services/art 아래 표준 볼트 구조
      blobs/<sha256>.webp        고화질 원화 (RULE #74 WebP 규격)
      thumbs/<sha256>.webp       썸네일
      audio/<sha256>.mp3         음성 도슨트
      metadata/<work_id>.json    미술관 API 원본 레코드
      checkpoints/tmp/           외장하드 내부 임시 버퍼 (로컬 SSD 소모 0바이트)
      ledger/<node>/media.jsonl  노드별 수집 원장
      manifests/                 무결성 검증 매니페스트
    """

    def __init__(self, root: Path | str | None = None, node: str | None = None):
        self.node = (node or get_node_id()).lower()
        if root is None:
            self.root = find_vault(node=self.node)
        else:
            self.root = Path(root)

        # 필수 디렉터리 구조 자동 생성 (외장하드 파티션 내부)
        for d in VAULT_DIRS:
            (self.root / d).mkdir(parents=True, exist_ok=True)

        self.tmp_dir = self.root / "checkpoints" / "tmp"

    def blob(self, sha: str, kind: str = "blobs", ext: str = "webp") -> Path:
        return self.root / kind / f"{sha}.{ext}"

    def has(self, sha: str, kind: str = "blobs", ext: str = "webp") -> bool:
        return self.blob(sha, kind, ext).exists()

    def sweep_tmp(self, hours: float = 1.0) -> int:
        """중단된 실행이 남긴 임시 파일(.part)을 치운다.
        남은 임시 파일의 이름이 다음 rename 을 EILSEQ 로 막는 원인이 되기도 한다(2026-12 아이맥)."""
        cut = time.time() - hours * 3600
        removed = 0
        try:
            entries = list(self.tmp_dir.glob("*.part"))
        except OSError:
            return 0
        for f in entries:
            try:
                if f.stat().st_mtime < cut:
                    f.unlink()
                    removed += 1
            except OSError:
                continue
        return removed

    def write(self, sha: str, data: bytes, kind: str = "blobs", ext: str = "webp") -> Path:
        """외장하드 내부 임시 버퍼를 거쳐 원자적(atomic rename)으로 저장.
        로컬 SSD /tmp 를 전혀 사용하지 않아 내장 디스크 용량 0바이트 소모 보장.

        외장하드가 rename 을 EILSEQ(92 Illegal byte sequence)로 거부하는 이름이 있다(2026-12 집 아이맥 실측).
        그 한 점 때문에 회차 전체가 멈추지 않도록 ① 새 임시 이름으로 다시 시도 ② 그래도 안 되면
        rename 없이 목적지에 직접 쓴다(원자성은 포기, 내용은 남긴다).
        """
        p = self.blob(sha, kind, ext)
        if p.exists():
            return p
        # 내장 임시 폴더(LETS_DATA_STAGING)처럼 처음 쓰는 곳은 종류별 폴더가 없다 → 만들어 둔다(2026-12-23 음성 작업이 이 때문에 멈춤)
        p.parent.mkdir(parents=True, exist_ok=True)
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        # 임시 파일도 외장하드 내부 self.tmp_dir 에 생성하여 동일 파티션 atomic rename 보장
        tmp = self.tmp_dir / f"{sha}.{kind}.part"
        try:
            tmp.write_bytes(data)
            os.replace(tmp, p)
            return p
        except OSError:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        # 이미 있던 임시 파일 항목이 깨졌을 수 있다 → 겹치지 않는 새 임시 이름으로 한 번 더
        alt = self.tmp_dir / f"{sha}.{kind}.{os.getpid()}.{int(time.time() * 1000) % 1000000}.part"
        try:
            alt.write_bytes(data)
            os.replace(alt, p)
            return p
        except OSError:
            try:
                alt.unlink(missing_ok=True)
            except OSError:
                pass
        p.write_bytes(data)
        return p

    def write_metadata(self, work_id: str, meta: dict) -> Path:
        """미술관 원본 메타데이터를 외장하드 metadata/ 에 안전하게 원자적 저장"""
        import json
        p = self.root / "metadata" / f"{work_id}.json"
        tmp = self.tmp_dir / f"{work_id}.meta.part"
        text = json.dumps(meta, ensure_ascii=False, indent=2)
        tmp.write_text(text, encoding="utf-8")
        try:
            os.replace(tmp, p)
        except OSError:  # rename 이 막히는 이름 — 직접 쓰기로 남긴다
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            p.write_text(text, encoding="utf-8")
        return p

    def log_ledger(self, entry: dict):
        """노드별 수집 원장에 한 줄씩 추가"""
        import json
        ledger_dir = self.root / "ledger" / self.node
        ledger_dir.mkdir(parents=True, exist_ok=True)
        ledger_file = ledger_dir / "media.jsonl"
        with open(ledger_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
