"""렛츠피플 인물 링크 규칙 검증.

- 정확히 한 명(names) → 상세, 동명이인(ambiguous) → 검색, 없음 → 무링크
- URN 슬러그만 있던 대표 작가는 urn 표에 QID 가 있어야 한다
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
QID = re.compile(r"^Q[1-9][0-9]*$")


def load_map():
    return json.loads((ROOT / "data" / "people_qid_map.json").read_text(encoding="utf-8"))


def test_map_structure():
    m = load_map()
    assert m["names"], "정확 매칭 이름이 비어 있다"
    assert all(QID.match(q) for q in m["names"].values())
    assert not (set(m["names"]) & set(m["ambiguous"])), "상세와 동명이인에 같은 이름이 있다"
    assert len(m["ambiguous"]) == len(set(m["ambiguous"]))


def test_urn_slugs_resolved():
    masters = json.loads((ROOT / "data" / "lets_people_artists.json").read_text(encoding="utf-8"))
    m = load_map()
    for person in masters["featured_masters"]:
        slug = person["urn"].split(":")[-1]
        assert slug in m["urn"], f"URN 슬러그 미해결: {slug}"
        assert QID.match(m["urn"][slug]["qid"])


def test_link_module_rules():
    js = (ROOT / "assets" / "app" / "people-link.js").read_text(encoding="utf-8")
    assert "person.html?id=wd-" in js      # 정확 매칭 → 상세
    assert "people.html?q=" in js          # 동명이인 → 검색
    assert "people_qid_map.json" in js
    core = (ROOT / "assets" / "app" / "core.js").read_text(encoding="utf-8")
    assert "people-link.js" in core        # 전 페이지에서 로드


if __name__ == "__main__":
    test_map_structure()
    test_urn_slugs_resolved()
    test_link_module_rules()
    print("people link tests ok")
