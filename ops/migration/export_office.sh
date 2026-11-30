#!/bin/bash
# [회사 맥미니에서 1회] 자동 실행 설정·작업 저장소 상태·로컬 데이터 목록을 개인 외장하드로 내보낸다.
#   bash ops/migration/export_office.sh "/Volumes/<개인하드>/LETS_MIGRATION"
# 내보내는 것
#   launchd/     ~/Library/LaunchAgents 중 사용자가 만든 자동 실행(plist) — 애플·앱 기본 항목 제외
#   crontab.txt  crontab 예약 작업
#   repos.tsv    ~/Developer 아래 git 저장소: 원격 주소·브랜치·커밋 안 된 파일 수·푸시 안 된 커밋 수
#   local_data.tsv  홈 폴더의 렛츠 관련 로컬 데이터 폴더 크기 (외장하드로 옮겨야 할 것 찾기)
#   secrets/     ~/.letsart/*.env 등 키 파일 (개인 외장하드에만, 권한 600) — 아이맥에서 다시 입력하지 않게
# 아무것도 지우거나 끄지 않는다. 끄는 것은 이관 확인 뒤 retire / uninstall 로 따로 한다.
set -uo pipefail
DEST="${1:?내보낼 폴더를 주세요 (예: /Volumes/개인하드/LETS_MIGRATION)}"
DEV="${LETS_DEV_DIR:-$HOME/Developer}"
OUT="$DEST/office-macmini-$(date +%Y%m%d-%H%M)"
mkdir -p "$OUT/launchd" "$OUT/secrets"
chmod 700 "$OUT/secrets"
echo "→ $OUT"

# 1) launchd: 이 사용자 홈이나 Developer 를 가리키는 항목만 (com.apple.* 등 제외)
n=0
for f in "$HOME"/Library/LaunchAgents/*.plist; do
  [ -f "$f" ] || continue
  case "$(basename "$f")" in com.apple.*|com.google.*|com.microsoft.*|com.adobe.*|homebrew.*) continue;; esac
  if grep -q -e "$HOME" -e "Developer" -e "LETS" -e "letsart" "$f" 2>/dev/null; then
    cp "$f" "$OUT/launchd/"; n=$((n+1))
    loaded=$(launchctl list | grep -c "$(basename "$f" .plist)" || true)
    echo -e "$(basename "$f")\t로드됨=$loaded" >> "$OUT/launchd/_list.tsv"
  fi
done
echo "✓ 자동 실행(launchd) ${n}개"

# 2) crontab
crontab -l > "$OUT/crontab.txt" 2>/dev/null && echo "✓ crontab $(grep -cv '^#' "$OUT/crontab.txt") 줄" || echo "· crontab 없음"

# 3) git 저장소 상태 — 푸시 안 된 작업이 있으면 회사 기기를 지우기 전에 반드시 푸시
echo -e "repo\tremote\tbranch\tuncommitted\tunpushed" > "$OUT/repos.tsv"
if [ -d "$DEV" ]; then
  find "$DEV" -maxdepth 3 -name .git -type d 2>/dev/null | while read -r g; do
    r="$(dirname "$g")"
    remote=$(git -C "$r" remote get-url origin 2>/dev/null || echo "-")
    br=$(git -C "$r" rev-parse --abbrev-ref HEAD 2>/dev/null || echo "-")
    dirty=$(git -C "$r" status --porcelain 2>/dev/null | wc -l | tr -d ' ')
    unp=$(git -C "$r" log --oneline @{u}..HEAD 2>/dev/null | wc -l | tr -d ' ')
    echo -e "${r#$DEV/}\t$remote\t$br\t$dirty\t$unp" >> "$OUT/repos.tsv"
  done
  echo "✓ 저장소 $(($(wc -l < "$OUT/repos.tsv")-1))개 상태 기록"
  awk -F'\t' 'NR>1 && ($4>0 || $5>0) {print "  ⚠ " $1 ": 커밋 안 된 파일 " $4 "개 · 푸시 안 된 커밋 " $5 "개"}' "$OUT/repos.tsv"
fi

# 4) 홈 폴더의 로컬 데이터 (렛츠 관련 이름) 크기
echo -e "path\tsize" > "$OUT/local_data.tsv"
for d in "$HOME"/LETS* "$HOME"/.letsart "$HOME"/letsart* "$HOME"/*_DATA* "$DEV"/*/data "$DEV"/*/downloads "$DEV"/*/assets; do
  [ -e "$d" ] && echo -e "$d\t$(du -sh "$d" 2>/dev/null | cut -f1)" >> "$OUT/local_data.tsv"
done
echo "✓ 로컬 데이터 목록 → local_data.tsv"

# 5) 키 파일 (개인 외장하드에만)
for f in "$HOME"/.letsart/*.env "$HOME"/.letsart_node "$HOME"/.letsart_vault_path; do
  [ -f "$f" ] && cp "$f" "$OUT/secrets/" && chmod 600 "$OUT/secrets/$(basename "$f")"
done
echo "✓ 키 파일 $(ls "$OUT/secrets" | wc -l | tr -d ' ')개 (개인 외장하드에만 보관 — 깃·클라우드에 올리지 마세요)"
echo
echo "다음: 아이맥에서  bash ops/migration/import_imac.sh \"$OUT\""
