# 렛츠아트 운영 수리 메모 — 2026-12-11

한 번에 적용하기 어려운 워크플로 수정은 여기에 모아 둡니다. `.github/workflows/*` 는 GitHub App 토큰에
`workflows` 쓰기 권한이 없어 API 로 올릴 수 없으므로, 브라우저 편집(또는 저장소 설정에서 권한을 준 뒤)으로 적용합니다.

## 1. `rebuild_on_ledger.yml` — 빌드 결과 커밋이 조용히 실패하던 문제

증상: "Rebuild site after node upload" 실행은 성공으로 끝나는데 사이트 데이터가 바뀌지 않음.
원인: 커밋 단계가 `git add data/ w/ sitemap.xml README.md` 만 스테이징해서, 함께 바뀐
`sitemap-1.xml`·`sitemap-2.xml`·`sitemap-3.xml` 이 unstaged 로 남고
`git pull --rebase` 가 `You have unstaged changes` 로 4번 모두 실패했다(2026-12-11 07:57 KST 실행에서 확인).

```diff
       - name: Commit and push
         run: |
           git config --local user.email "action@github.com"
           git config --local user.name "GitHub Action Bot"
-          git add data/ w/ sitemap.xml README.md
+          git add -A          # sitemap-N.xml 까지 — 남은 변경이 있으면 pull --rebase 가 거부한다
           if ! git diff --staged --quiet; then
             git commit -q -m "chore(build): rebuild after node upload"
             for i in 1 2 3 4; do
               git pull --rebase -X theirs -q origin "${GITHUB_REF_NAME}" && git push -q && break
               git rebase --abort 2>/dev/null || true
               sleep $((i * 5))
             done
           fi
```

## 2. `daily_ingest.yml` — 초점·팔레트 보강량 상향 (이미 `reports/art-admin-2026-12-10/daily_ingest.patch` 에 있던 것)

```diff
-    timeout-minutes: 50
+    timeout-minutes: 65
@@
-        timeout-minutes: 12
+        timeout-minutes: 16
@@
-          python scripts/enrich/focal_points.py --budget 800 --workers 4
+          python scripts/enrich/focal_points.py --budget 1600 --workers 4
@@
-        timeout-minutes: 3
-        run: python scripts/enrich/palettes.py --budget 400
+        timeout-minutes: 6
+        run: python scripts/enrich/palettes.py --budget 1200
```

## 3. `pages_slim.yml` — 배포에서 빼도 되는 것

사이트가 읽지 않는 대용량 파일을 배포본에서 제외하면 Pages 용량이 바로 줄어듭니다.

```diff
           rsync -a --exclude='.git' --exclude='.github' --exclude='_site' \
             --exclude='scripts' --exclude='docs' --exclude='ops' --exclude='tests' --exclude='design' --exclude='config' \
             --exclude='data/catalog' --exclude='data/enrich' --exclude='data/state' --exclude='data/media' \
             --exclude='data/raw_*' --exclude='data/curated_ambient_themes_db.json' --exclude='data/digital_gallery_master_db.json' \
+            --exclude='data/*_master_db.json' --exclude='data/federated_open_masterpieces.json' \
+            --exclude='data/r2_sha256_registry.json' --exclude='data/r2_blobs_index.json' \
             --exclude='*.md' ./ _site/
```

(2026-12-11 기준 이 파일들은 화면이 읽지 않으면서 약 6MB 를 차지합니다.)
