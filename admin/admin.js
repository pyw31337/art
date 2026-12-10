/* 렛츠아트 관리 대시보드 — 읽기 전용.
 * 데이터: ../data/admin/status.json · history.json (빌드가 만든 실측 파일), ../data/observability/latest.json,
 *         GitHub 공개 API(실행 기록·열린 이슈, 인증 없음), 렛츠허브의 live_operations.json (공개 파일)
 * 비밀값·토큰은 이 화면에 없다. */
(function () {
  "use strict";
  var REPO = "pyw31337/art", HUB_RAW = "https://raw.githubusercontent.com/pyw31337/lets/main/data/live_operations.json";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var esc = function (v) { return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); };
  var num = function (v) { return v == null ? "—" : Number(v).toLocaleString("ko-KR"); };
  var kst = function (iso, short) {
    var d = new Date(iso); if (!iso || isNaN(d)) return "—";
    return d.toLocaleString("ko-KR", short ? { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }
      : { timeZone: "Asia/Seoul", year: "numeric", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }) + (short ? "" : " (한국 시간)");
  };
  var ago = function (iso) {
    var d = new Date(iso); if (!iso || isNaN(d)) return "—";
    var m = Math.round((Date.now() - d) / 60000);
    if (m < 1) return "방금"; if (m < 60) return m + "분 전"; if (m < 2880) return Math.round(m / 60) + "시간 전"; return Math.round(m / 1440) + "일 전";
  };
  var bytes = function (b) { if (b == null) return "—"; var u = ["B", "KB", "MB", "GB", "TB"], i = 0; while (b >= 1000 && i < 4) { b /= 1000; i++; } return (i > 1 ? b.toFixed(1) : Math.round(b)) + " " + u[i]; };
  var pctTxt = function (p) { return p == null ? "—" : p.toFixed(p < 10 ? 1 : 0) + "%"; };
  var base = new URL("../", location.href).href;
  var S = null, H = [], OBS = null, GH = {}, HUB = null;

  function getJSON(url, opt) {
    return fetch(url, opt || { cache: "no-cache" }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
  }
  function cached(key, ttlMs, loader) {
    try { var c = JSON.parse(sessionStorage.getItem(key) || "null"); if (c && Date.now() - c.t < ttlMs) return Promise.resolve(c.v); } catch (e) {}
    return loader().then(function (v) { try { sessionStorage.setItem(key, JSON.stringify({ t: Date.now(), v: v })); } catch (e) {} return v; });
  }
  function loadAll(force) {
    if (force) ["la_gh_runs", "la_gh_issues", "la_hub"].forEach(function (k) { sessionStorage.removeItem(k); });
    return Promise.all([
      getJSON(base + "data/admin/status.json").then(function (v) { S = v; }),
      getJSON(base + "data/admin/history.json").then(function (v) { H = v.points || []; }).catch(function () { H = []; }),
      getJSON(base + "data/observability/latest.json").then(function (v) { OBS = v; }).catch(function () { OBS = null; }),
      cached("la_gh_runs", 300000, function () { return getJSON("https://api.github.com/repos/" + REPO + "/actions/runs?per_page=30", { headers: { Accept: "application/vnd.github+json" } }); })
        .then(function (v) { GH.runs = v.workflow_runs || []; }).catch(function (e) { GH.runs = null; GH.err = String(e.message || e); }),
      cached("la_gh_issues", 300000, function () { return getJSON("https://api.github.com/repos/" + REPO + "/issues?state=open&per_page=30", { headers: { Accept: "application/vnd.github+json" } }); })
        .then(function (v) { GH.issues = v.filter(function (i) { return !i.pull_request; }); GH.prs = v.filter(function (i) { return i.pull_request; }); }).catch(function () { GH.issues = null; }),
      cached("la_hub", 300000, function () { return getJSON(HUB_RAW); }).then(function (v) { HUB = v; }).catch(function () { HUB = null; })
    ]);
  }

  /* ---------------- 공통 조각 */
  var head = function (ey, title, sub) { return '<div class="ph"><p class="ey">' + esc(ey) + '</p><h1>' + esc(title) + '</h1>' + (sub ? '<p>' + sub + '</p>' : "") + '</div>'; };
  var dot = function (cls) { return '<span class="dot ' + cls + '"></span>'; };
  var stCls = function (s) { return s === "success" ? "ok" : (s === "partial" || s === "degraded" ? "warn" : (s === "not_started" || s === "manual" || s === "unknown" ? "" : "bad")); };
  var stWord = { success: "정상", partial: "일부 실패", failed: "실패", failure: "실패", not_started: "시작 전", manual: "수동 입력", unknown: "미확인", degraded: "주의" };
  function delta(cur, key) {
    var pts = H.filter(function (p) { return p[key] != null; });
    if (pts.length < 2) return '<span class="flat">추이 쌓는 중</span>';
    var d = cur - pts[pts.length - 2][key];
    if (!d) return '<span class="flat">지난 빌드와 같음</span>';
    return '<b class="' + (d > 0 ? "up" : "down") + '">' + (d > 0 ? "+" : "") + num(d) + '</b> 지난 빌드 대비';
  }
  function cov(label, c, note, tone) {
    var p = c.pct == null ? 0 : c.pct;
    return '<div class="cov-row"><div class="h"><b>' + esc(label) + '</b><span>' + num(c.n) + ' / ' + num(c.of) + (note ? " · " + esc(note) : "") + '</span><em>' + pctTxt(c.pct) + '</em></div>' +
      '<div class="bar ' + (tone || "") + '"><i class="a" style="width:' + Math.max(0.6, p) + '%"></i></div></div>';
  }
  function chart(key, label, color) {
    var pts = H.filter(function (p) { return p[key] != null; });
    if (pts.length < 2) return '<p class="empty">추이는 빌드가 쌓일수록 그려져요 (현재 ' + pts.length + '일치).</p>';
    var W = 560, Hh = 150, pl = 8, pr = 8, pt = 14, pb = 26, mn = Math.min.apply(null, pts.map(function (p) { return p[key]; })), mx = Math.max.apply(null, pts.map(function (p) { return p[key]; }));
    if (mx === mn) { mx += 1; }
    var x = function (i) { return pl + (W - pl - pr) * i / (pts.length - 1); }, y = function (v) { return pt + (Hh - pt - pb) * (1 - (v - mn) / (mx - mn)); };
    var line = pts.map(function (p, i) { return (i ? "L" : "M") + x(i).toFixed(1) + " " + y(p[key]).toFixed(1); }).join(" ");
    var area = line + " L" + x(pts.length - 1).toFixed(1) + " " + (Hh - pb) + " L" + x(0).toFixed(1) + " " + (Hh - pb) + " Z";
    var lbl = pts.map(function (p, i) { return (i === 0 || i === pts.length - 1 || pts.length < 7) ? '<text x="' + x(i).toFixed(1) + '" y="' + (Hh - 6) + '" text-anchor="' + (i === 0 ? "start" : (i === pts.length - 1 ? "end" : "middle")) + '">' + esc(p.date.slice(5).replace("-", "/")) + '</text>' : ""; }).join("");
    var dots = pts.map(function (p, i) { return '<circle cx="' + x(i).toFixed(1) + '" cy="' + y(p[key]).toFixed(1) + '" r="3.5" fill="#fff" stroke="' + color + '" stroke-width="2"><title>' + esc(p.date + " · " + num(p[key])) + '</title></circle>'; }).join("");
    return '<svg class="chart" viewBox="0 0 ' + W + ' ' + Hh + '" role="img" aria-label="' + esc(label) + ' 추이"><path d="' + area + '" fill="' + color + '" opacity=".1"/><path d="' + line + '" fill="none" stroke="' + color + '" stroke-width="2.5" stroke-linejoin="round"/>' + dots + lbl + '</svg>';
  }
  function runRow(r) {
    var ok = r.conclusion === "success", run = r.status !== "completed";
    var cls = run ? "run" : (ok ? "ok" : (r.conclusion === "cancelled" || r.conclusion === "skipped" ? "" : "bad"));
    var word = run ? "진행 중" : ({ success: "성공", failure: "실패", cancelled: "취소", skipped: "건너뜀", timed_out: "시간 초과" }[r.conclusion] || r.conclusion);
    var dur = (!run && r.run_started_at) ? Math.max(1, Math.round((new Date(r.updated_at) - new Date(r.run_started_at)) / 1000)) : null;
    var msg = (r.head_commit && r.head_commit.message || "").split("\n")[0];
    return '<div class="run"><div>' + dot(cls) + '</div><div><h4><a href="' + esc(r.html_url) + '" target="_blank" rel="noopener">' + esc(r.name) + '</a> <span class="t-' + (cls === "ok" ? "ok" : cls === "bad" ? "bad" : "mute") + '" style="font-size:13px;font-weight:700">' + esc(word) + '</span></h4>' +
      '<p>' + esc(msg || r.display_title || "") + ' · ' + esc(r.event === "schedule" ? "예약 실행" : r.event === "workflow_dispatch" ? "수동 실행" : r.event === "push" ? "푸시" : r.event === "dynamic" ? "자동 배포" : r.event === "pull_request" ? "PR 점검" : r.event) + '</p></div>' +
      '<div class="when"><b>' + esc(ago(r.created_at)) + '</b>' + esc(kst(r.created_at, true)) + (dur ? " · " + (dur >= 60 ? Math.floor(dur / 60) + "분 " + (dur % 60) + "초" : dur + "초") : "") + '</div></div>';
  }

  /* ---------------- 화면 */
  var V = {};
  V.overview = function () {
    var t = S.totals, o = S.overall, c = S.coverage, r = S.rights;
    var failed = S.collect.sources.filter(function (s) { return s.auto && s.status !== "success"; });
    var lastRun = GH.runs && GH.runs.filter(function (x) { return x.name === "Daily Open Access Ingest"; })[0];
    var lead = o.level === "ok" ? "모든 파이프라인이 정상이에요" : (failed.length ? "수집 " + failed.length + "곳이 실패했고, 확인할 항목이 " + (o.high + o.medium + o.low) + "건 있어요" : "확인할 항목이 " + (o.high + o.medium + o.low) + "건 있어요");
    var iss = S.issues.slice(0, 4).map(issueRow).join("") || '<p class="empty">지금은 확인할 항목이 없어요.</p>';
    var rt = r.by_rights || {}, wk = t.works || 1;
    var seg = [["cc0", "CC0", "a"], ["pd", "퍼블릭 도메인", "b"], ["curated", "직접 확인", "c"], ["unverified", "확인 중", "d"]];
    var rbar = seg.map(function (s) { return '<i class="' + s[2] + '" style="width:' + (100 * (rt[s[0]] || 0) / wk) + '%" title="' + s[1] + '"></i>'; }).join("");
    var rleg = seg.map(function (s, i) { return '<span style="--c:' + ["#2F5E5F", "#5B9A9B", "#E3A23B", "#C8503F"][i] + '">' + s[1] + ' ' + num(rt[s[0]] || 0) + '</span>'; }).join("");
    return head("개요", "렛츠아트 운영 현황", "마지막 빌드 " + esc(kst(S.build.built_at)) + " · " + esc(ago(S.build.built_at))) +
      '<section class="banner ' + (o.level === "ok" ? "" : "attn") + '"><div><div class="k">' + dot(o.level === "ok" ? "ok" : "warn") + (o.level === "ok" ? "정상 운영" : "확인 필요") + '</div><h2>' + esc(lead) + '</h2><p>' +
      (lastRun ? "마지막 일일 수집 " + esc(ago(lastRun.created_at)) + " · " + esc(lastRun.conclusion === "success" ? "성공" : lastRun.conclusion || "진행 중") : "수집은 매일 06:00(한국 시간)에 돌아요") + '</p></div>' +
      '<div class="pills">' + (o.high ? '<span class="pill">높음 ' + o.high + '</span>' : "") + (o.medium ? '<span class="pill">보통 ' + o.medium + '</span>' : "") + (o.low ? '<span class="pill">낮음 ' + o.low + '</span>' : "") + '</div></section>' +
      '<section class="sec"><div class="grid g4">' +
      kpi("명화", t.works, delta(t.works, "works")) + kpi("풍경 사진", t.photos, delta(t.photos, "photos")) +
      kpi("미술관·박물관", t.museums, "자동 수집 " + (t.major_museums || 0) + "곳 · 나머지는 수동 입력") + kpi("작가", t.artists, "테마 " + num(t.themes) + "개") + '</div></section>' +
      '<section class="sec"><div class="cols"><div class="card"><h2 class="serif" style="font-size:20px;font-weight:600;letter-spacing:-.04em;margin-bottom:22px">콘텐츠 커버리지</h2><div class="cov">' +
      cov("한국어 해설", c.docent_ko, "음성 도슨트·포커스 스크립트의 원천", c.docent_ko.pct < 20 ? "warn" : "") + cov("음성 녹음", c.voice, "", c.voice.pct < 5 ? "warn" : "") +
      cov("작품별 초점(액자 줌인 중심)", c.focal, "", "") + cov("색 팔레트", c.palette, "무드·색 검색", "") +
      cov("이미지 R2 보관", c.r2_images || { n: 0, of: 0, pct: 0 }, "외부 CDN 대신 우리 서버", "") + '</div></div>' +
      '<div class="card"><h2 class="serif" style="font-size:20px;font-weight:600;letter-spacing:-.04em;margin-bottom:6px">이용조건 상태</h2><p style="font-size:14px;color:var(--mute);margin-bottom:20px">명화 ' + num(t.works) + '점 기준</p>' +
      '<div style="font-family:\'Noto Serif KR\',serif;font-size:44px;font-weight:600;letter-spacing:-.05em">' + pctTxt(r.verified_pct) + '</div><p style="font-size:14px;color:var(--ink2);margin:2px 0 16px">확인 완료 ' + num(r.verified) + '점</p><div class="bar">' + rbar + '</div><div class="legend">' + rleg + '</div></div></div></section>' +
      '<section class="sec"><h2>먼저 볼 항목</h2><div class="card" style="margin-top:14px">' + iss + '</div>' + (S.issues.length > 4 ? '<p style="margin-top:12px"><a class="link" href="#/quality">전체 ' + S.issues.length + '건 보기 →</a></p>' : "") + '</section>' +
      '<section class="sec"><div class="cols"><div class="card"><h2 class="serif" style="font-size:20px;font-weight:600;letter-spacing:-.04em;margin-bottom:6px">명화 수 추이</h2><p style="font-size:14px;color:var(--mute);margin-bottom:10px">빌드마다 하루 한 점씩 쌓여요</p>' + chart("works", "명화 수", "#2F5E5F") + '</div>' +
      '<div class="card"><h2 class="serif" style="font-size:20px;font-weight:600;letter-spacing:-.04em;margin-bottom:6px">최근 실행</h2><p style="font-size:14px;color:var(--mute);margin-bottom:6px">GitHub Actions</p>' +
      (GH.runs ? GH.runs.slice(0, 4).map(function (r2) { return '<div style="padding:12px 0;border-top:1px solid var(--line);font-size:14px">' + dot(r2.status !== "completed" ? "run" : r2.conclusion === "success" ? "ok" : "bad") + '<b>' + esc(r2.name) + '</b><span class="t-mute" style="float:right;font-size:13px">' + esc(ago(r2.created_at)) + '</span></div>'; }).join("") + '<p style="margin-top:10px"><a class="link" href="#/deploy">배포 기록 →</a></p>' : '<p class="empty">GitHub 기록을 불러오지 못했어요. <a class="link" target="_blank" rel="noopener" href="' + esc(S.links.actions) + '">직접 열기</a></p>') + '</div></div></section>';
  };
  function kpi(l, v, d) { return '<div class="kpi"><div class="l">' + esc(l) + '</div><div class="v">' + num(v) + '</div><div class="d">' + d + '</div></div>'; }
  function issueRow(i) {
    return '<div class="issue"><span class="sev ' + i.severity + '">' + { high: "높음", medium: "보통", low: "낮음" }[i.severity] + '</span><div><h4>' + esc(i.title) + '</h4><p>' + esc(i.detail) + '</p>' +
      (i.action ? '<a class="act" target="_blank" rel="noopener" href="' + esc(i.action.url) + '">' + esc(i.action.label) + ' →</a>' : "") + '</div>' +
      '<div class="cnt">' + (i.count != null ? num(i.count) + '<small>건</small>' : "") + '</div></div>';
  }

  V.pipeline = function () {
    var cl = S.collect, st = cl.stages || {}, names = { collect: "수집", analyze: "분석", quality: "품질", publish: "배포" };
    var info = { collect: function (s) { return s.failed_sources && s.failed_sources.length ? "실패: " + s.failed_sources.join(", ").toUpperCase() : num(s.ok) + "건 새로 저장"; },
      analyze: function (s) { return "팔레트 누적 " + num(s.ok) + "점"; }, quality: function (s) { return "한국어 해설 " + num(s.with_korean_docent) + "점"; }, publish: function (s) { return s.built_at ? kst(s.built_at, true) : "—"; } };
    var flow = ["collect", "analyze", "quality", "publish"].map(function (k, i) {
      var s = st[k] || {};
      return '<div class="st"><div class="n">단계 ' + (i + 1) + '</div><h4>' + dot(stCls(s.status)) + names[k] + '</h4><p>' + esc(stWord[s.status] || s.status || "—") + ' · ' + esc((info[k] || function () { return ""; })(s)) + '</p></div>';
    }).join("");
    var rows = cl.sources.map(function (s) {
      var cur = s.cursor ? Object.keys(s.cursor).map(function (k) { return k + " " + s.cursor[k]; }).join(" · ") : "—";
      return '<tr class="' + (s.auto && s.status !== "success" ? "row-bad" : "") + '"><td><b>' + esc(s.label || s.id.toUpperCase()) + '</b><small>' + (s.auto ? "자동 수집" : "수동 입력·외부 보관") + '</small></td>' +
        '<td>' + dot(stCls(s.status)) + esc(stWord[s.status] || s.status) + (s.error ? '<small>' + esc(s.error.slice(0, 90)) + '…</small>' : "") + '</td>' +
        '<td class="num">' + num(s.stored) + '</td><td class="num">' + (s.auto ? num(s.new) : "—") + '</td><td class="num">' + (s.seconds != null ? Math.round(s.seconds) + "초" : "—") + '</td>' +
        '<td>' + esc(cur) + (s.cursor_updated_at ? '<small>' + esc(ago(s.cursor_updated_at)) + ' 갱신</small>' : "") + '</td></tr>';
    }).join("");
    var nodes = cl.nodes.map(function (n) {
      var m = n.materialize || {};
      return '<div class="node"><h4>' + dot(n.age_hours != null && n.age_hours < 36 ? "ok" : "warn") + esc(n.label) + '</h4><div class="roles">' + n.roles.map(function (r) { return '<span>' + esc(r) + '</span>'; }).join("") + '</div>' +
        '<dl class="kv"><dt>마지막 실행</dt><dd>' + esc(ago(n.finished_at)) + '</dd><dt>외장 볼트 여유</dt><dd>' + (n.vault_free_gb != null ? num(Math.round(n.vault_free_gb)) + " GB / " + num(Math.round(n.vault_total_gb)) + " GB" : "—") + '</dd>' +
        '<dt>이미지 처리</dt><dd>' + num(m.processed) + '점 · 실패 ' + num(m.failed) + '</dd><dt>음성 엔진</dt><dd>' + esc(n.voice_engine || "—") + '</dd></dl></div>';
    }).join("");
    return head("수집 파이프라인", "출처별 수집과 단계 상태", "마지막 수집 " + esc(kst(cl.finished_at)) + " · " + esc(cl.node || "—") + " · 새 작품 " + num(cl.total_new) + "점") +
      '<div class="card flush"><div class="flow">' + flow + '</div></div>' +
      '<section class="sec"><h2>출처별 마지막 실행</h2><div class="card flush scroll" style="margin-top:14px"><table class="tbl"><thead><tr><th>출처</th><th>결과</th><th class="num">저장된 작품</th><th class="num">신규</th><th class="num">소요</th><th>이어받기 위치</th></tr></thead><tbody>' + rows + '</tbody></table></div></section>' +
      '<section class="sec"><h2>수집 기기</h2><p class="sub">이미지·음성 처리를 나눠 맡는 기기예요. 회사 맥미니는 12월 말 반납 예정이에요.</p><div class="grid g2">' + nodes + '</div></section>';
  };

  V.deploy = function () {
    var wf = {}, list = GH.runs || [];
    list.forEach(function (r) { wf[r.name] = (wf[r.name] || 0) + 1; });
    var filter = sessionStorage.getItem("la_wf") || "";
    var chips = '<button class="chip ' + (!filter ? "on" : "") + '" data-wf="">전체 ' + list.length + '</button>' + Object.keys(wf).map(function (k) { return '<button class="chip ' + (filter === k ? "on" : "") + '" data-wf="' + esc(k) + '">' + esc(k) + ' ' + wf[k] + '</button>'; }).join("");
    var rows = list.filter(function (r) { return !filter || r.name === filter; }).slice(0, 20).map(runRow).join("");
    var fails = list.filter(function (r) { return r.conclusion === "failure"; }).length;
    var issues = (GH.issues || []).slice(0, 6).map(function (i) { return '<div class="run"><div>' + dot("warn") + '</div><div><h4><a target="_blank" rel="noopener" href="' + esc(i.html_url) + '">#' + i.number + ' ' + esc(i.title) + '</a></h4><p>' + esc((i.labels || []).map(function (l) { return l.name; }).join(", ")) + '</p></div><div class="when"><b>' + esc(ago(i.updated_at)) + '</b>' + esc(kst(i.updated_at, true)) + '</div></div>'; }).join("");
    return head("배포·빌드", "실행 기록", GH.runs ? "최근 " + list.length + "건 중 실패 " + fails + "건 · 사이트 데이터 빌드 " + esc(S.build.id || "—") + " (" + num(S.build.shards) + "개 조각)" : "GitHub 공개 API를 불러오지 못했어요 (시간당 호출 한도일 수 있어요).") +
      '<div class="chips" id="wfChips">' + chips + '</div><div class="card flush">' + (rows || '<p class="empty" style="padding:24px">기록이 없어요. <a class="link" target="_blank" rel="noopener" href="' + esc(S.links.actions) + '">GitHub Actions에서 보기</a></p>') + '</div>' +
      '<section class="sec"><h2>열린 이슈</h2><p class="sub">수집이 실패하면 자동으로 열리고, 정상화되면 닫혀요.</p><div class="card flush">' + (GH.issues ? (issues || '<p class="empty" style="padding:24px">열린 이슈가 없어요.</p>') : '<p class="empty" style="padding:24px">불러오지 못했어요.</p>') + '</div>' +
      '<p style="margin-top:12px"><a class="link" target="_blank" rel="noopener" href="' + esc(S.links.issues) + '">이슈 전체 →</a> <a class="link" target="_blank" rel="noopener" href="' + esc(S.links.pulls) + '">PR →</a></p></section>';
  };

  V.quality = function () {
    var ms = S.museums, mx = Math.max.apply(null, ms.map(function (m) { return m.count || 0; })) || 1;
    var rows = ms.map(function (m) {
      return '<tr><td><b>' + esc(m.name) + '</b><small>' + esc(m.city || "") + '</small></td><td>' + (m.auto ? "자동 수집" : "수동 입력") + '</td><td class="num">' + num(m.count) + '<span class="mini"><i style="width:' + Math.max(2, 100 * (m.count || 0) / mx) + '%"></i></span></td><td>' + ((m.count || 0) < 10 ? '<span class="t-warn" style="font-weight:700">적음</span>' : '<span class="t-ok">충분</span>') + '</td></tr>';
    }).join("");
    var bs = {}; var c = S.coverage;
    return head("데이터 품질", "점검 항목과 미술관별 현황", "실측값으로만 판단해요. 항목은 빌드마다 다시 계산돼요.") +
      '<div class="card">' + (S.issues.map(issueRow).join("") || '<p class="empty">점검 항목이 없어요.</p>') + '</div>' +
      '<section class="sec"><h2>콘텐츠 커버리지</h2><div class="card" style="margin-top:14px"><div class="cov">' +
      cov("한국어 해설", c.docent_ko, "", c.docent_ko.pct < 20 ? "warn" : "") + cov("음성 녹음", c.voice, "", c.voice.pct < 5 ? "warn" : "") + cov("작품별 초점", c.focal, "얼굴·주인공") + cov("색 팔레트", c.palette) + cov("이미지 R2 보관", c.r2_images || { n: 0, of: 0, pct: 0 }, "외부 CDN 대신 우리 서버") + cov("위키백과 연결", c.wikipedia) + cov("해설 영상", c.video) + cov("이용조건 확인", c.rights_verified, "", c.rights_verified.pct < 60 ? "warn" : "") + '</div></div></section>' +
      '<section class="sec"><h2>미술관·박물관별 작품 수</h2><p class="sub">작품이 10점 미만이면 홈·검색에서 묶여 보여요.</p><div class="card flush scroll"><table class="tbl"><thead><tr><th>미술관</th><th>수집 방식</th><th class="num">작품</th><th>상태</th></tr></thead><tbody>' + rows + '</tbody></table></div></section>';
  };

  V.storage = function () {
    var s = S.storage, r2 = s.r2, bd = s.breakdown, tot = s.site_bytes;
    var names = { data: "데이터(JSON)", w: "작품별 페이지", assets: "앱 자산·음악", app: "화면 파일" };
    var parts = Object.keys(bd).map(function (k) { return '<tr><td><b>' + esc(names[k] || k) + '</b></td><td class="num">' + bytes(bd[k]) + '</td><td class="num">' + pctTxt(100 * bd[k] / tot) + '</td></tr>'; }).join("");
    var pref = (r2.by_prefix || []).map(function (p) { return '<tr><td>' + esc(p.name) + '</td><td class="num">' + num(p.objects) + '</td><td class="num">' + bytes(p.bytes) + '</td></tr>'; }).join("");
    var sp = 100 * tot / s.site_limit_bytes;
    return head("저장소", "사이트 용량과 R2", "GitHub Pages 배포물은 1GB 이하를 권장해요. 큰 원화·음성은 R2와 외장 볼트에 둬요.") +
      '<div class="grid g2"><div class="card"><h2 class="serif" style="font-size:20px;font-weight:600;letter-spacing:-.04em">사이트 배포 용량</h2><div style="font-family:\'Noto Serif KR\',serif;font-size:40px;font-weight:600;letter-spacing:-.05em;margin:12px 0 4px">' + bytes(tot) + '</div><p style="font-size:14px;color:var(--mute);margin-bottom:16px">권장 한도 1 GB 중 ' + pctTxt(sp) + '</p><div class="bar ' + (sp > 80 ? "bad" : sp > 60 ? "warn" : "") + '"><i class="a" style="width:' + sp + '%"></i></div></div>' +
      '<div class="card"><h2 class="serif" style="font-size:20px;font-weight:600;letter-spacing:-.04em">Cloudflare R2</h2><div style="font-family:\'Noto Serif KR\',serif;font-size:40px;font-weight:600;letter-spacing:-.05em;margin:12px 0 4px">' + bytes(r2.bytes) + '</div><p style="font-size:14px;color:var(--mute);margin-bottom:16px">무료 한도 ' + bytes(r2.limit_bytes) + ' 중 ' + pctTxt(r2.used_pct) + ' · 객체 ' + num(r2.objects) + '개 · ' + esc(ago(r2.measured_at)) + ' 측정</p><div class="bar ' + (r2.used_pct > 80 ? "bad" : r2.used_pct > 60 ? "warn" : "") + '"><i class="a" style="width:' + (r2.used_pct || 0) + '%"></i></div></div></div>' +
      '<section class="sec"><div class="grid g2"><div class="card flush"><table class="tbl"><thead><tr><th>배포물 구성</th><th class="num">용량</th><th class="num">비중</th></tr></thead><tbody>' + parts + '</tbody></table></div>' +
      '<div class="card flush"><table class="tbl"><thead><tr><th>R2 종류</th><th class="num">객체</th><th class="num">용량</th></tr></thead><tbody>' + (pref || '<tr><td colspan="3" class="t-mute">측정 기록 없음</td></tr>') + '</tbody></table></div></div></section>' +
      '<section class="sec"><h2>용량 추이</h2><div class="card" style="margin-top:14px">' + chart("site_bytes", "배포 용량", "#5B9A9B") + '</div></section>';
  };

  V.hub = function () {
    var h = S.hub, o = OBS || {}, age = o.observed_at ? (Date.now() - new Date(o.observed_at)) / 3600000 : null;
    var st = o.stages || {}, cn = o.counts || {};
    var checks = [
      ["원장 형식(schema)", o.schema === "lets_observability_v1", o.schema || "없음", "lets_observability_v1"],
      ["run_id가 실행마다 고유", !!o.run_id, o.run_id || "없음", ""],
      ["observed_at이 36시간 이내", age != null && age < 36, o.observed_at ? kst(o.observed_at, true) + " (" + ago(o.observed_at) + ")" : "없음", ""],
      ["단계 상태(stages.collect.status)", !!(st.collect && st.collect.status), st.collect ? (stWord[st.collect.status] || st.collect.status) : "없음", ""],
      ["수집 성공 근거", st.collect && st.collect.status === "success", st.collect && st.collect.status === "success" ? "수집 정상" : "수집이 일부 실패해 허브가 ‘수집 미관측’으로 표시해요", "warn"],
      ["records(전체 건수) 실측", typeof cn.records === "number", num(cn.records), ""],
      ["increment(이번 증분) 실측", typeof cn.increment === "number", num(cn.increment), ""]
    ];
    var chk = checks.map(function (c) { var cls = c[1] ? "ok" : (c[3] === "warn" ? "warn" : "bad"); return '<div class="check">' + dot(cls) + '<div><b>' + esc(c[0]) + '</b><small>' + esc(c[2]) + '</small></div><span class="' + (c[1] ? "t-ok" : cls === "warn" ? "t-warn" : "t-bad") + '" style="font-weight:700;font-size:13px">' + (c[1] ? "충족" : cls === "warn" ? "주의" : "미충족") + '</span></div>'; }).join("");
    var hub = HUB && (HUB.services || []).filter(function (x) { return x.id === "art"; })[0];
    var hubCard = hub ? '<div class="card"><h2 class="serif" style="font-size:20px;font-weight:600;letter-spacing:-.04em;margin-bottom:6px">허브가 보는 렛츠아트</h2><p style="font-size:14px;color:var(--mute)">' + esc(kst(HUB.generated_at, true)) + ' 집계 (' + esc(ago(HUB.generated_at)) + ')</p>' +
      '<div style="font-size:22px;font-weight:700;margin:16px 0 4px;letter-spacing:-.03em">' + dot(hub.status === "healthy" ? "ok" : "warn") + esc(hub.label || hub.status) + '</div><p style="font-size:14px;color:var(--ink2)">' + esc(hub.detail || "") + '</p>' +
      '<dl class="kv" style="margin-top:18px"><dt>다음 조치(허브 제안)</dt><dd>' + esc(hub.next || "—") + '</dd><dt>열린 이슈</dt><dd>' + num(hub.open_issues) + '건</dd><dt>최근 실행</dt><dd>' + esc(hub.latest_run && hub.latest_run.name || "—") + ' · ' + esc(hub.latest_run && hub.latest_run.conclusion || "—") + '</dd></dl></div>'
      : '<div class="card"><h2 class="serif" style="font-size:20px;font-weight:600;letter-spacing:-.04em;margin-bottom:6px">허브가 보는 렛츠아트</h2><p class="empty">허브 파일을 불러오지 못했어요. <a class="link" target="_blank" rel="noopener" href="' + esc(h.hub_url) + '">렛츠허브 열기</a></p></div>';
    var eps = [["허브가 읽는 관측 원장", h.observability_url, "수집·분석·품질·배포 단계와 건수. 허브의 source_registry에 이미 등록돼 있어요."],
      ["관리 상태 JSON (이 화면의 원본)", h.status_url, "KPI·커버리지·점검 항목·저장소. 공개 읽기 전용, CORS 허용."],
      ["관리 화면", h.admin_url, "비밀번호 화면 잠금이 있는 화면"], ["렛츠허브 관제", h.hub_url, "전체 서비스 운영 현황"]];
    var ep = eps.map(function (e) { return '<div class="ep"><div><b>' + esc(e[0]) + '</b><code>' + esc(e[1]) + '</code><div style="font-size:12px;color:var(--mute);margin-top:3px">' + esc(e[2]) + '</div></div><div class="acts"><button class="link" data-copy="' + esc(e[1]) + '">복사</button><a class="link" target="_blank" rel="noopener" href="' + esc(e[1]) + '">열기</a></div></div>'; }).join("");
    return head("렛츠허브 연동", "허브와 이어지는 데이터", "렛츠허브는 서비스마다 <code>data/observability/latest.json</code>을 5분 주기로 읽어 운영 현황을 만들어요.") +
      '<div class="grid g2"><div class="card"><h2 class="serif" style="font-size:20px;font-weight:600;letter-spacing:-.04em;margin-bottom:18px">허브 원장 계약 점검</h2>' + chk + '</div>' + hubCard + '</div>' +
      '<section class="sec"><h2>연동 주소</h2><div class="card" style="margin-top:14px">' + ep + '</div></section>' +
      '<section class="sec"><h2>바로가기</h2><div class="card"><div style="display:flex;gap:6px 22px;flex-wrap:wrap">' +
      [["사이트", S.links.site], ["저장소", S.links.repo], ["Actions", S.links.actions], ["이슈", S.links.issues], ["Pages 설정", S.links.pages_settings], ["운영 문서", S.links.docs]].map(function (l) { return '<a class="link" target="_blank" rel="noopener" href="' + esc(l[1]) + '">' + esc(l[0]) + ' ↗</a>'; }).join("") + '</div></div></section>';
  };

  /* ---------------- 라우터 */
  var ROUTES = [["overview", "개요"], ["pipeline", "수집 파이프라인"], ["deploy", "배포·빌드"], ["quality", "데이터 품질"], ["storage", "저장소"], ["hub", "렛츠허브 연동"]];
  function route() { var r = (location.hash.replace(/^#\/?/, "") || "overview"); return V[r] ? r : "overview"; }
  function render() {
    if (!S) return;
    var r = route(), nIssues = S.issues.filter(function (i) { return i.severity === "high"; }).length;
    $("#rail").innerHTML = '<div class="grp">운영</div>' + ROUTES.map(function (x) { return '<a href="#/' + x[0] + '" class="' + (x[0] === r ? "on" : "") + '"' + (x[0] === r ? ' aria-current="page"' : "") + '>' + x[1] + (x[0] === "quality" && nIssues ? '<span class="n">' + nIssues + '</span>' : "") + '</a>'; }).join("") +
      '<div class="grp">바로가기</div><a class="ext" target="_blank" rel="noopener" href="../">사이트 보기</a><a class="ext" target="_blank" rel="noopener" href="' + esc(S.links.actions) + '">Actions</a><a class="ext" target="_blank" rel="noopener" href="' + esc(S.hub.hub_url) + '">렛츠허브</a>';
    $("#topMeta").innerHTML = '<span>빌드 <b>' + esc(ago(S.build.built_at)) + '</b></span><span>읽기 전용</span>';
    $("#main").innerHTML = V[r]() + '<p class="foot">이 화면의 수치는 빌드가 남긴 실측 파일(data/admin/status.json)과 GitHub·렛츠허브의 공개 파일을 그대로 보여 줘요. 수정 기능과 비밀값은 없어요. 비밀번호 잠금은 브라우저 안의 화면 잠금이며 서버 인증이 아니에요.</p>';
    document.title = ROUTES.filter(function (x) { return x[0] === r; })[0][1] + " · 관리 · 렛츠아트";
    var chips = $("#wfChips"); if (chips) chips.addEventListener("click", function (e) { var b = e.target.closest("[data-wf]"); if (!b) return; sessionStorage.setItem("la_wf", b.getAttribute("data-wf")); render(); });
  }
  function start() {
    document.body.classList.remove("locked"); $("#gate").hidden = true; $("#app").hidden = false;
    loadAll(false).then(render).catch(function () { $("#main").innerHTML = head("오류", "상태 파일을 불러오지 못했어요", "data/admin/status.json 이 아직 만들어지지 않았을 수 있어요. 잠시 뒤 새로고침해 주세요."); });
    window.scrollTo(0, 0);
  }
  $("#main").addEventListener("click", function (e) { var b = e.target.closest("[data-copy]"); if (!b) return; if (navigator.clipboard) navigator.clipboard.writeText(b.getAttribute("data-copy")); b.textContent = "복사됨"; setTimeout(function () { b.textContent = "복사"; }, 1400); });
  window.addEventListener("hashchange", function () { render(); window.scrollTo(0, 0); });

  /* ---------------- 잠금·비밀번호 */
  var form = $("#gateForm"), msg = $("#gateMsg");
  if (!LAAuth.supported) { msg.textContent = "이 브라우저는 보안 연결(HTTPS)에서만 로그인할 수 있어요."; $("#gateBtn").disabled = true; }
  if (LAAuth.needsSetup()) { $("#gateTitle").innerHTML = "관리 화면<br>비밀번호를 처음 설정해 주세요"; $("#gateBtn").textContent = "비밀번호 설정하고 들어가기"; }
  form.addEventListener("submit", function (e) {
    e.preventDefault(); var pw = $("#gatePw").value; $("#gateBtn").disabled = true;
    // 이 기기에 비밀번호가 없으면 처음 입력한 비밀번호로 설정한다 (공용 초기 비밀번호 없음).
    var act = LAAuth.needsSetup() ? LAAuth.setup(pw) : LAAuth.login(pw);
    act.then(function (r) {
      $("#gateBtn").disabled = false;
      if (r.ok) { $("#gatePw").value = ""; start(); }
      else { msg.textContent = r.wait ? r.wait + "초 뒤에 다시 시도해 주세요." : (r.reason || "비밀번호가 맞지 않아요."); $("#gatePw").select(); }
    });
  });
  $("#btnOut").addEventListener("click", function () { LAAuth.logout(); location.reload(); });
  $("#btnRefresh").addEventListener("click", function () { $("#main").innerHTML = '<p class="loading">불러오는 중…</p>'; loadAll(true).then(render); });
  var dlg = $("#pwDlg"), pm = $("#pwMsg");
  $("#btnPw").addEventListener("click", function () { pm.textContent = ""; $("#pwForm").reset(); $("#pwReset").hidden = !LAAuth.isCustom(); dlg.showModal(); });
  $("#pwCancel").addEventListener("click", function () { dlg.close(); });
  $("#pwReset").addEventListener("click", function () { LAAuth.resetLocal(); pm.style.color = "var(--ok)"; pm.textContent = "이 기기의 비밀번호를 지웠어요. 다음에는 새로 설정해야 해요."; $("#pwReset").hidden = true; });
  $("#pwForm").addEventListener("submit", function (e) {
    e.preventDefault(); pm.style.color = "";
    LAAuth.change($("#pwOld").value, $("#pwNew").value).then(function (r) {
      if (r.ok) { pm.style.color = "var(--ok)"; pm.textContent = "바꿨어요. 이 기기에서만 적용돼요."; $("#pwForm").reset(); $("#pwReset").hidden = false; }
      else pm.textContent = r.reason;
    });
  });
  if (LAAuth.isLoggedIn()) start();
})();
