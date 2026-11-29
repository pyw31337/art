"""외장하드 마스터 볼트 경로 (RULE #78). 회사/집 외장하드 이름이 달라도 LETS_DATA_VAULT 를 자동으로 찾는다."""
from __future__ import annotations

import os
from pathlib import Path


def find_vault(explicit: str | None = None) -> Path | None:
    """우선순위: 인자 > LETSART_VAULT_ROOT > ~/.letsart_vault_path > /Volumes/*/LETS_DATA_VAULT/services/art"""
    cands = []
    if explicit:
        cands.append(Path(explicit))
    if os.environ.get("LETSART_VAULT_ROOT"):
        cands.append(Path(os.environ["LETSART_VAULT_ROOT"]))
    ptr = Path.home() / ".letsart_vault_path"
    if ptr.exists():
        cands.append(Path(ptr.read_text(encoding="utf-8").strip()))
    vols = Path("/Volumes")
    if vols.exists():
        for v in sorted(vols.iterdir()):
            cands.append(v / "LETS_DATA_VAULT" / "services" / "art")
    for c in cands:
        if c and c.exists() and c.is_dir():
            return c
    return None


class Vault:
    """services/art 아래 구조
      blobs/<sha256>.webp        고화질 원화 (RULE #74)
      thumbs/<sha256>.webp       썸네일
      audio/<sha256>.mp3         음성 도슨트
      metadata/<work_id>.json    미술관 API 원본 응답
      ledger/<node>/media.jsonl  이 볼트에 저장한 기록 (git 원장과 같은 형식, 볼트 병합 시 사용)
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        for d in ("blobs", "thumbs", "audio", "metadata", "ledger", "manifests"):
            (self.root / d).mkdir(parents=True, exist_ok=True)

    def blob(self, sha: str, kind: str = "blobs", ext: str = "webp") -> Path:
        return self.root / kind / f"{sha}.{ext}"

    def has(self, sha: str, kind: str = "blobs", ext: str = "webp") -> bool:
        return self.blob(sha, kind, ext).exists()

    def write(self, sha: str, data: bytes, kind: str = "blobs", ext: str = "webp") -> Path:
        p = self.blob(sha, kind, ext)
        if not p.exists():
            tmp = p.with_suffix(p.suffix + ".part")
            tmp.write_bytes(data)
            tmp.replace(p)
        return p
