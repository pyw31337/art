#!/usr/bin/env python3
"""translate_desc_en 검증기(2026-12-29) 단위 테스트 — 네트워크 없이 (저장소 루트에서 실행):

    python3 tests/test_translate_desc_en.py

무엇을 확인하나
  1) NASA 해설의 고유 약어·사진 번호(JAXA, HTV-3, ISS032-E-010758…)는 통과한다
  2) Oct. 18 → 10월 18일, around the clock → 24시간 같은 충실한 변환을 숫자 오류로 보지 않는다
  3) 원문에 없는 숫자(환산 kg 등)와 번역되지 않은 일반 영문 단어(Metal 등)는 그대로 잡는다
  4) Image Credit 꼬리는 프롬프트에서 떼어 낸다
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "enrich"))

import translate_desc_en as t  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("  ✓ " if cond else "  ✗ ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


EN_ISS032 = (
    "ISS032-E-010758 (27 July 2012) --- The unpiloted Japan Aerospace Exploration Agency "
    "(JAXA) H-II Transfer Vehicle (HTV-3) approaches the International Space Station. The "
    "Japan Aerospace Exploration Agency launched HTV-3 aboard an H-IIB launch vehicle "
    "from the Tanegashima Space Center in southern Japan at 10:06 p.m. EDT July 20 (11:06 "
    "a.m. July 21, Japan time). The HTV is bringing 7,000 pounds of cargo including food "
    "and clothing for the crew members, an aquatic habitat experiment, a "
    "remote-controlled Earth-observation camera for environmental studies, a catalytic "
    "reactor for the station’s water"
)
KO_ISS032 = [
    "ISS032-E-010758 (27일 2012년) --- 일본항공우주연구기구(JAXA)의 무인 H-II 전송 차량(HTV-3)이 국제우주정거장으로 "
    "접근하고 있습니다.",
    "일본항공우주연구기구는 7월 20일 밤 10시 6분 (7월 21일 오전 11시 6분, 일본 시간) 태네가시마 우주센터에서 H-IIB 발사 로켓을 "
    "이용하여 HTV-3을 발사했습니다.",
    "HTV는 식량과 의류를 포함하여 7,000파운드의 화물을 싣고 있으며, 우주 비행사들을 위한 수영 환경 실험, 지구 관측용 원격 제어 카메라, 그리고 "
    "정거장의 물을 위한 촉매 반응기를 가지고 있습니다.",
]

EN_MEIR = (
    "NASA astronauts Jessica Meir (left) and Christina Koch (right) put on their "
    "spacesuits as they prepare to leave the hatch of the International Space Station and "
    "begin the historical first-ever all-female spacewalk. The two ventured outside the "
    "International Space Station on Friday, Oct. 18, to replace faulty equipment on the "
    "station’s exterior. The astronauts replaced a faulty battery charge/discharge unit "
    "(BCDU) that failed to activate following the Oct. 11 installation of new lithium-ion "
    "batteries on the space station’s exterior structure. The BCDUs regulate the amount "
    "of charge put into the"
)
KO_MEIR = [
    "NASA의 제시카 마이어와 크리스티나 코크 우주 비행사님은 국제 우주 정거장 출입문을 통해 우주 밖으로 나가는 준비를 하고 있습니다.",
    "이들은 역대 최초의 여성만으로 이루어진 우주 산책을 시작하기 위해 우주복을 착용했습니다.",
    "두 우주 비행사님은 10월 18일 금요일에 국제 우주 정거장 밖으로 나가 정거장 외부에 고장난 장비를 교체했습니다.",
    "새로운 리튬 이온 배터리가 설치된 직후, 충전/방전 장치(BCDU)가 작동하지 않았던 문제를 해결한 것입니다.",
    "BCDU는 배터리 충전량을 조절하는 역할을 합니다.",
]

EN_CLOCK = (
    "STS073-E-5135 (26 Oct. 1995) --- Baseball caps from the two 1995 World Series representative "
    "franchises float near the cabin windows of the Earth-orbiting space shuttle Columbia. The crew "
    "will continue working in shifts around the clock during the 16-day mission."
)


def t_allows_source_acronyms() -> None:
    why = t.validate(EN_ISS032, KO_ISS032)
    check("NASA 약어·사진 번호는 통과", why is None, str(why))


def t_allows_month_numbers() -> None:
    why = t.validate(EN_MEIR, KO_MEIR)
    check("Oct. → 10월 숫자 변환은 통과", why is None, str(why))
    check("월 숫자 허용 목록에 10 포함", "10" in t.allowed_numbers(EN_MEIR))
    check("around the clock → 24 허용", "24" in t.allowed_numbers(EN_CLOCK))


def t_catches_hallucinated_numbers() -> None:
    ko = KO_ISS032 + ["무게는 2,721kg이고 27년 7월 12일에 촬영했습니다."]
    why = t.validate(EN_ISS032, ko)
    check("원문에 없는 숫자 12·721은 거부", bool(why and why.startswith("원문에 없는 숫자") and "12" in why and "721" in why), str(why))


def t_catches_untranslated_words() -> None:
    ko = KO_ISS032 + ["이 Metal Mesh 안테나는 시험 중입니다."]
    why = t.validate(EN_ISS032, ko)
    check("일반 영문 단어 Metal 은 거부", bool(why and "영어 단어" in why and "Metal" in why), str(why))


def t_strips_credit_line() -> None:
    en = (
        "jsc2020e040941 (9/3/2018) --- Copper zirconium alloy wire being produced. "
        "Image Credit: NGK Insulators, Ltd., Taiyo Wire Cloth Co., Ltd."
    )
    out = t.without_credit(en)
    check("Image Credit 꼬리 제거", "Image Credit" not in out and out.endswith("produced."), out)


def main() -> int:
    t_allows_source_acronyms()
    t_allows_month_numbers()
    t_catches_hallucinated_numbers()
    t_catches_untranslated_words()
    t_strips_credit_line()
    print()
    if FAILS:
        print(f"✗ {len(FAILS)}건 실패: {FAILS}")
        return 1
    print("모두 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
