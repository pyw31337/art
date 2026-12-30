#!/usr/bin/env python3
"""표시 정제 규칙 테스트 — 전 서비스 데이터 포맷 정제 조사(2026-12-30) art 항목.

python3 tests/test_display_format.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import display_format as f  # noqa: E402

# 1) title_kr 에 영문 원제가 그대로 들어간 경우 → 원제 하나만
assert f.canonical_title("Head of a Peasant", "Head of a Peasant") == ("Head of a Peasant", "")
assert f.canonical_title("Head of a Peasant ", "head of a peasant") == ("Head of a Peasant", "")
assert f.canonical_title("별이 빛나는 밤", "The Starry Night") == ("별이 빛나는 밤", "The Starry Night")
assert f.canonical_title("", "The Starry Night") == ("The Starry Night", "")
assert f.canonical_title("별이 빛나는 밤", "별이 빛나는 밤") == ("별이 빛나는 밤", "")

# 2) 기계적으로 반복되는 감상 포인트(큐레이터 노트 템플릿) → 숨김
tpl = "기법: Oil on canvas. 규격: 30.2 cm × 39.4 cm. 인물화,초상화 분야의 뛰어난 미학적 구성을 보여주는 작품."
assert f.is_template_curator_note(tpl)
assert f.curator_note(tpl) == ""
real = "물감을 튜브째 짜 넣은 듯한 두터운 임파스토(Impasto) 기법과 원형으로 회전하는 붓질은 20세기 표현주의의 직접적인 모태가 되었습니다."
assert not f.is_template_curator_note(real)
assert f.curator_note(real) == real

# 3) description = historical_background 중복 → 한 번만
text = "빈센트 반 고흐는 네덜란드 화가이다. 그는 900여 점의 그림을 남겼다."
assert f.dedupe_background(text, text) == (text, "")
more = text + "\n\n반 고흐는 흔히 탈인상주의 화가로 분류된다."
d, h = f.dedupe_background(text, more)
assert d == text and h == "반 고흐는 흔히 탈인상주의 화가로 분류된다.", (d, h)
d, h = f.dedupe_background(more, text)
assert d == "반 고흐는 흔히 탈인상주의 화가로 분류된다." and h == text, (d, h)
d, h = f.dedupe_background("작품 설명", "다른 배경 설명")
assert (d, h) == ("작품 설명", "다른 배경 설명")

# 4) 본문 각주 [1]·NBSP 정리
assert f.clean_prose("고흐의 작품이다.[1]") == "고흐의 작품이다."
assert f.clean_prose("그림은 1889년에 그려졌다.[2][3] 널리 알려졌다.") == "그림은 1889년에 그려졌다. 널리 알려졌다."
assert f.clean_prose("Paul\u00a0Bril") == "Paul Bril"
assert f.clean_prose("별이\u200b빛나는 밤") == "별이빛나는 밤"
# 각주가 아닌 대괄호(규격·연도)는 건드리지 않는다 — 규격은 format_dimensions 에만, 연도는 그대로
assert f.format_dimensions("30.2 cm × 39.4 cm") == "30.2 × 39.4cm"
assert f.format_dimensions("73.7 cm × 92.1 cm") == "73.7 × 92.1cm"
assert f.format_dimensions("243.8cm x 182.8cm (96\" x 71 15/16\")") == "243.8 × 182.8cm (96\" x 71 15/16\")"
assert f.format_dimensions("높이 98cm") == "높이 98cm"
assert f.format_dimensions("235 pages, [7] leaves of plates") == "235 pages, [7] leaves of plates"

# 5) 재료 영문 병기 정리 (한국어가 앞에 있을 때만)
assert f.format_medium("캔버스에 유채 (Oil on canvas)") == "캔버스에 유채"
assert f.format_medium("캔버스, 유화 (Oil on canvas)") == "캔버스, 유화"
assert f.format_medium("지본수묵 (Ink on paper)") == "지본수묵"
assert f.format_medium("청동 (원작은 밀랍)") == "청동 (원작은 밀랍)"
assert f.format_medium("Steel, iron and brass") == "Steel, iron and brass"
assert f.format_medium("paper (overall material)") == "paper (overall material)"

print("표시 정제 규칙 테스트 통과")
