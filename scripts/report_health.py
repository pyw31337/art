#!/usr/bin/env python3
"""수집·빌드 실행 결과를 사람이 볼 수 있게 남긴다 (GitHub Actions 에서 마지막에 실행).

- 실행 요약($GITHUB_STEP_SUMMARY)에 출처별 결과 표를 쓴다.
- 실패한 출처나 실패한 단계가 있으면 GitHub 이슈 하나를 열고(이미 열려 있으면 댓글), 모두 정상이 되면 그 이슈를 닫는다.
  → 예전에는 continue-on-error 때문에 실패가 조용히 묻혔다 (예: 시카고 미술관 수집이 며칠째 0건).
- (선택) Secrets 에 LETSART_ALERT_WEBHOOK 이 있으면 같은 내용을 그 주소로 POST 한다 (Slack/Discord 호환 JSON).

환경변수: GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_SERVER_URL, GITHUB_RUN_ID, STEP_OUTCOMES(= toJSON(steps)).
토큰이 없으면(로컬 실행) 요약만 표준출력에 찍는다.
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABEL = "pipeline-health"
TITLE = "자동 수집 점검: 실패한 출처/단계가 있습니다"


def load(p: str) -> dict:
    try:
        return json.loads((ROOT / p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def api(method: str, path: str, body=None):
    tok, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not tok or not repo:
        return None
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "User-Agent": "letsart-health"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b"null")


def run_job_steps() -> dict[str, str]:
    """이번 실행(run)의 모든 job 단계 결과를 GitHub API 로 읽는다.

    수집·보강·배포를 job 으로 나눠 돌리므로 마지막 job 만 봐서는 앞 job 의 실패를 놓친다.
    (예전에는 continue-on-error 때문에 실패가 조용히 묻혔다)
    """
    run_id = os.environ.get("GITHUB_RUN_ID")
    if not run_id or not os.environ.get("GITHUB_TOKEN"):
        return {}
    try:
        d = api("GET", f"/actions/runs/{run_id}/jobs?per_page=100") or {}
    except Exception as e:  # noqa: BLE001 - 조회 실패가 보고를 막지 않게
        print(f"! 실행 단계 조회 실패: {e}")
        return {}
    out: dict[str, str] = {}
    for job in d.get("jobs") or []:
        for s in job.get("steps") or []:
            c = s.get("conclusion")
            if c and c not in ("success", "skipped"):
                out[f"{job.get('name')} / {s.get('name')}"] = c
    return out


def main() -> int:
    stats = load("data/v2/stats.json")
    obs = load("data/observability/latest.json")
    lc = stats.get("last_collect") or {}
    sources = lc.get("sources") or {}
    try:
        steps = json.loads(os.environ.get("STEP_OUTCOMES") or "{}")
    except ValueError:
        steps = {}
    failed_steps = [k for k, v in steps.items() if (v or {}).get("outcome") == "failure"]
    failed_steps += [f"{k} ({v})" for k, v in run_job_steps().items()]
    failed_sources = [k for k, v in sources.items() if (v or {}).get("status") not in ("success", "partial", "blocked", "skipped")]
    warn_sources = [k for k, v in sources.items() if (v or {}).get("status") in ("partial", "blocked", "skipped")]

    icon = {"success": "✅", "partial": "⚠️ 부분", "blocked": "⛔ 차단", "skipped": "⏭ 건너뜀", "failed": "❌ 실패"}
    rows = ["| 출처 | 결과 | 신규 | 메모 |", "|---|---|---|---|"]
    for k, v in sorted(sources.items()):
        v = v or {}
        rows.append(f"| {k} | {icon.get(v.get('status'), '❌ ' + str(v.get('status')))} | {v.get('new', 0)} | {(v.get('error') or '')[:140].replace('|', '/')} |")
    md = [
        "## 렛츠아트 수집 점검",
        f"- 작품 {stats.get('works', '?')}점 · 사진 {stats.get('photos', '?')}장 · 마지막 수집 노드 `{lc.get('node', '?')}` · 신규 {lc.get('total_new', 0)}점",
        f"- 실측 기록: `{obs.get('run_id', '?')}`",
        "",
        *rows,
    ]
    if failed_steps:
        md += ["", "### 실패한 단계 (continue-on-error 로 계속 진행됨)", *[f"- `{s}`" for s in failed_steps]]
    if warn_sources:
        md += ["", "### 부분 수집·차단 (다른 노드가 보완)", *[f"- `{s}` — {sources.get(s, {}).get('error') or ''}" for s in warn_sources]]
    # 단계가 성공으로 끝나도 결과가 늘지 않으면 문제다 (build_admin_status.py 가 추이로 판정)
    stalls = [i for i in load("data/admin/status.json").get("issues") or [] if str(i.get("key", "")).startswith("stalled-")]
    if stalls:
        md += ["", "### 며칠째 늘지 않는 보강 지표", *[f"- {i['title']} — {i['detail']}" for i in stalls]]
    text = "\n".join(md)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n")

    run_url = f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
    problem = bool(failed_sources or failed_steps or stalls)
    try:
        open_issues = api("GET", f"/issues?state=open&labels={LABEL}&per_page=5") or []
        if problem:
            body = text + f"\n\n[실행 기록]({run_url})"
            if open_issues:
                api("POST", f"/issues/{open_issues[0]['number']}/comments", {"body": body})
            elif os.environ.get("GITHUB_TOKEN"):
                api("POST", "/issues", {"title": TITLE, "body": body, "labels": [LABEL]})
        elif warn_sources and open_issues:
            # 하드 실패는 아니지만 부분 수집·차단이 남아 있으면 이슈를 닫지 않고 이유만 남긴다
            api("POST", f"/issues/{open_issues[0]['number']}/comments",
                {"body": text + f"\n\n부분 수집·차단이 남아 있어 열어 둡니다. [실행 기록]({run_url})"})
        elif open_issues:
            n = open_issues[0]["number"]
            api("POST", f"/issues/{n}/comments", {"body": f"모든 출처·단계가 정상으로 돌아왔습니다. [실행 기록]({run_url})"})
            api("PATCH", f"/issues/{n}", {"state": "closed"})
    except Exception as e:  # 알림 실패가 수집·커밋을 막지 않게
        print(f"! 이슈 기록 실패: {e}")

    hook = os.environ.get("LETSART_ALERT_WEBHOOK")
    if (problem or warn_sources) and hook:
        try:
            msg = (f"렛츠아트 수집 점검: 실패 출처 {failed_sources or '-'} · 부분/차단 {warn_sources or '-'} · "
                   f"실패 단계 {failed_steps or '-'} · 정체 {[i['title'] for i in stalls] or '-'}\n{run_url}")
            urllib.request.urlopen(urllib.request.Request(hook, data=json.dumps({"text": msg, "content": msg}).encode(),
                                                          headers={"Content-Type": "application/json"}), timeout=15)
        except Exception as e:
            print(f"! 웹훅 실패: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
