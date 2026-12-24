#!/usr/bin/env python3
"""구어체 대본·녹음 낭비 방지 확인 (네트워크 없음) — python3 tests/test_docent_audio.py"""
import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts" / "enrich")]
from lib import docent as dl  # noqa: E402
import generate_docent_audio as G  # noqa: E402
import naturalize_docent as N  # noqa: E402

L = lambda *t: [{"l": "ko", "t": x} for x in t]  # noqa: E731
orig = L("원문입니다. " * 20, "J.", "다비드의 그림입니다.")
src = dl.lines_hash(dl.join_initials(orig))
old, new, chained = L("옛 구어체. " * 20), L("새 구어체. " * 20), L("두 번 다듬은 글. " * 20)
spoken = {"w": [{"id": "w", "src_hash": dl.lines_hash(new), "lines": chained, "at": "3"},   # 다듬은 글을 또 다듬은 잘못된 결과
                {"id": "w", "src_hash": src, "lines": new, "at": "2"},
                {"id": "w", "src_hash": src, "lines": old, "at": "1"}]}

assert dl.effective("w", orig, spoken) == (new, True), "원문을 다듬은 것 중 최근 것"
assert dl.effective("w", orig, spoken, {dl.lines_hash(old)}) == (old, True), "녹음이 있는 구어체를 지킨다"
assert dl.effective("w", orig, spoken, {src}) == (dl.join_initials(orig), False), "원문 녹음만 있으면 원문을 지킨다"
assert dl.effective("w", L("바뀐 원문"), spoken) == (L("바뀐 원문"), False), "원문이 바뀌면 옛 구어체를 쓰지 않는다"

with tempfile.TemporaryDirectory() as t:
    d = Path(t) / "data/v2/works"
    d.mkdir(parents=True)
    write = lambda **k: (d / "0.json").write_text(json.dumps({"w": k}), encoding="utf-8")  # noqa: E731
    with mock.patch.object(N, "ROOT", Path(t)), mock.patch.object(G, "ROOT", Path(t)):
        write(docent=new, spoken=1)
        assert N.candidates({}) == [], "이미 다듬은 글은 다시 다듬지 않는다"
        assert G.candidates(spoken)[0]["lines"] == new, "사이트에 나온 대본 그대로 녹음한다"
        write(docent=dl.join_initials(orig))
        assert N.candidates(spoken) == [] and len(N.candidates({})) == 1
        assert G.candidates(spoken, {"w": {dl.lines_hash(old)}})[0]["lines"] == old
print("구어체·녹음 낭비 방지 테스트 통과")
