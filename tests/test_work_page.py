#!/usr/bin/env python3
"""작품 상세 페이지는 9만 5천 장이라 한 장이 1KB 늘면 배포본이 95MB 는다 — 되풀이되는 틀이 다시 들어오지 않게 지킨다.
python3 tests/test_work_page.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import render_pages  # noqa: E402

page = render_pages.work_page({"id": "x_1", "title": "제목", "artist": "작가", "artist_id": "a-1", "img": "https://e/i.webp", "thumb": "https://e/t.webp",
                               "holding": {"name": "미술관", "src": "museum", "url": "https://e/"}}, {}, "https://e/art/")
js = (ROOT / "assets/app/work.js").read_text(encoding="utf-8")
for i in ("actions", "docent", "ext", "related", "relTitle", "relMore", "relRow", "lightbox", "lbImg"):
    assert f'id="{i}"' not in page and f'id="{i}"' in js, f"{i}: 페이지가 아니라 work.js 의 shell() 이 만든다"
for need in ('class="by"', 'class="w-body"', 'class="w-info"', '<main class="wrap">', 'data-src="museum"', 'rel="canonical"', 'og:image'):
    assert need in page, need
# 수집됐지만 안 보이던 필드: 값이 있을 때만 행이 생긴다(없는 값 만들지 않기)
rich = render_pages.work_page({"id": "x_2", "title": "제목", "artist": "작가", "img": "https://e/i.webp", "thumb": "https://e/t.webp",
                               "genre_code": "print", "object_name": "Woodcut", "origin": "Japanese Edo", "subj": ["바다", "배"]},
                              {}, "https://e/art/")
for need in ("<dt>장르</dt><dd>판화·드로잉</dd>", "<dt>작품 종류</dt><dd>Woodcut</dd>",
             "<dt>양식·문화권</dt><dd>Japanese Edo</dd>", "<dt>주제어</dt><dd>바다, 배</dd>"):
    assert need in rich, need
for absent in ("<dt>장르</dt>", "<dt>작품 종류</dt>", "<dt>양식·문화권</dt>", "<dt>주제어</dt>"):
    assert absent not in page, absent  # 값 없는 작품에는 행 자체가 없다
assert "specRows" in js and "d.subj" in js and "d.origin" in js, "기존 정적 페이지에도 work.js 가 같은 행을 붙인다"
size = len(page.encode())
assert size < 2600, f"빈 작품 페이지가 {size}바이트 — 모든 페이지에 되풀이되는 내용을 넣었는지 확인"
print(f"작품 페이지 크기·틀 테스트 통과 ({size}바이트)")
