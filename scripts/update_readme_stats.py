#!/usr/bin/env python3
"""README.md 의 '데이터' 숫자를 data/v2/stats.json 실측값으로 다시 쓴다.

README 안의 <!-- stats:start --> ~ <!-- stats:end --> 사이만 바꾸므로 나머지 글은 그대로 둔다.
빌드 뒤 워크플로가 실행한다 (손으로 숫자를 고치지 않아도 늘 최신).
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
STATS = ROOT / "data" / "v2" / "stats.json"
START, END = "<!-- stats:start -->", "<!-- stats:end -->"


def n(v) -> str:
    try:
        return f"{int(v):,}"
    except (TypeError, ValueError):
        return "?"


def block(s: dict) -> str:
    built = s.get("built_at") or ""
    try:
        day = (datetime.fromisoformat(built.replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=9)))).strftime("%Y-%m-%d")
    except ValueError:
        day = built[:10] or "?"
    rights = s.get("by_rights") or {}
    lines = [
        START,
        f"_빌드 {day} 기준 실측 · `scripts/update_readme_stats.py` 가 자동으로 고칩니다._",
        "",
        f"- 명화 {n(s.get('works'))}점 · 풍경 사진 {n(s.get('photos'))}장 · 미술관 {n(s.get('museums'))}곳 · 작가 {n(s.get('artists'))}명 · 주제 {n(s.get('themes'))}개",
        f"- 이용조건이 확인된 작품 {n(int(rights.get('cc0', 0)) + int(rights.get('pd', 0)) + int(rights.get('curated', 0)))}점"
        f" · 확인 중(ECO 출처) {n(rights.get('unverified', 0))}점",
        f"- 한국어 해설 {n(s.get('with_korean_docent'))}점 · 위키백과 보강 {n(s.get('with_wikipedia'))}점 · 해설 영상 연결 {n(s.get('with_videos'))}점",
        f"- 미리 녹음한 신경망 음성 도슨트 {n(s.get('with_voice_audio'))}점 (나머지는 기기 내장 음성으로 읽어 줍니다)",
        f"- 실제 색 팔레트 {n(s.get('palettes'))}점",
    ]
    lc = s.get("last_collect") or {}
    if lc.get("sources"):
        # 상태를 한 덩어리 '실패'로 보이지 않게 나눈다:
        #   blocked = 그 서버가 이 러너 IP를 막은 것(다른 노드가 이어받음), partial = 일부만 실패, failed = 수집 자체 실패
        groups = {"failed": [], "blocked": [], "partial": [], "skipped": []}
        for k, v in lc["sources"].items():
            st = (v or {}).get("status")
            if st in groups:
                groups[st].append(k)
        note = ""
        if groups["failed"]:
            note += f" · 실패한 출처: {', '.join(groups['failed'])}"
        if groups["blocked"]:
            note += f" · 차단된 출처: {', '.join(groups['blocked'])}"
        if groups["partial"]:
            note += f" · 일부 실패: {', '.join(groups['partial'])}"
        if groups["skipped"]:
            note += f" · 건너뛴 출처: {', '.join(groups['skipped'])}"
        lines.append(f"- 마지막 수집: 신규 {n(lc.get('total_new', 0))}점" + (note or " · 모든 출처 정상"))
    lines.append(END)
    return "\n".join(lines)


def main() -> int:
    if not STATS.exists():
        print("stats.json 없음 — 건너뜀")
        return 0
    s = json.loads(STATS.read_text(encoding="utf-8"))
    text = README.read_text(encoding="utf-8")
    if START not in text or END not in text:
        print("README 에 stats 표시가 없음 — 건너뜀")
        return 0
    new = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: block(s), text, flags=re.S)
    if new != text:
        README.write_text(new, encoding="utf-8")
        print("README 숫자 갱신")
    else:
        print("README 변경 없음")
    return 0


if __name__ == "__main__":
    sys.exit(main())
