#!/usr/bin/env python3
"""
v1 수집기가 맥미니에서 직접 고쳐 쓴 data/federated_open_masterpieces.json 을 새 구조로 옮긴다.

v1 은 이 파일에 수집 결과를 바로 써서, git 에 올라가지 않은 작품이 맥미니에만 남아 있을 수 있다.
  1) git pull 전에 백업:   cp data/federated_open_masterpieces.json ~/letsart_federated_backup.json
  2) git pull 후 실행:     python3 scripts/node/import_legacy.py ~/letsart_federated_backup.json
→ 카탈로그에 없는 작품만 data/catalog/<node>/works.jsonl 에 추가한다 (여러 번 실행해도 중복 없음).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    src = Path(sys.argv[1]).expanduser()
    rows = json.loads(src.read_text(encoding="utf-8"))
    node = catalog.current_node()
    known = set(catalog.load_catalog().keys())
    new = [r for r in rows if r.get("id") and r["id"] not in known and r.get("remote_image_url")]
    for r in new:
        r.setdefault("collected_by", node)
        r.setdefault("museum_id", r["id"].split("_")[0])
    catalog.append_ledger(catalog.node_dir(node) / "works.jsonl", new)
    print(f"백업 {len(rows):,}건 중 새 작품 {len(new):,}건을 {node} 원장에 옮겼습니다.")


if __name__ == "__main__":
    main()
