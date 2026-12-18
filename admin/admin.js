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
  var base = "https://pyw31337.github.io/art/";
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
  /* ---------------- 추이 (한국 날짜 하루 1점) */
  var chartSeq = 0, chartData = {}; /* 툴팁용 차트 레지스트리: trend()가 채우고 showChartTip이 읽는다 */
  function hSeries(key) {
    return H.filter(function (p) { return p[key] != null; })
      .map(function (p) { return { date: p.date, v: Number(p[key]) }; })
      .sort(function (a, b) { return a.date < b.date ? -1 : (a.date > b.date ? 1 : 0); });
  }
  function dayMs(d) { return Date.parse(d + "T00:00:00+09:00"); }
  function md(d) { return String(d || "").slice(5).replace("-", "/"); }
  function shortNum(v) {
    if (v == null) return "—"; var a = Math.abs(v);
    if (a >= 100000000) return (v / 100000000).toFixed(1) + "억";
    if (a >= 10000) return (v / 10000).toFixed(a >= 100000 ? 0 : 1) + "만";
    if (a >= 1000) return (v / 1000).toFixed(1) + "천";
    return String(v);
  }
  /* 전일(한국 날짜) 포인트 — 같은 날 재빌드는 한 점으로 합쳐졌으므로 '하루 전'이 진짜 비교 대상 */
  function prevPoint(key) {
    var s = hSeries(key); if (s.length < 2) return null;
    var last = s[s.length - 1].date;
    for (var i = s.length - 2; i >= 0; i--) { if (s[i].date !== last) return s[i]; }
    return null;
  }
  function delta(cur, key) {
    var p = prevPoint(key);
    if (!p) return '<span class="flat">첫 기록 — 내일부터 전일 대비가 나와요</span>';
    var d = (cur == null ? 0 : Number(cur)) - p.v;
    if (!d) return '<span class="flat">전일(' + md(p.date) + ')과 같음 · 늘지 않음</span>';
    return '<b class="' + (d > 0 ? "up" : "down") + '">' + (d > 0 ? "+" : "−") + num(Math.abs(d)) + '</b> 전일(' + md(p.date) + ') 대비';
  }
  /* 막대 = 그날 증가분(오른쪽 축 없이 높이만), 선 = 누적 */
  function trend(key, color, opt) {
    opt = opt || {};
    var s = hSeries(key);
    if (s.length < 2) return '<p class="empty">하루 한 점씩 쌓여요. 지금 ' + s.length + '일치' + (s.length === 1 ? " — 내일부터 선이 그립니다." : ".") + '</p>';
    var mob = window.innerWidth <= 900;
    var W = opt.w || (mob ? 340 : 520), Hh = opt.h || (mob ? 178 : 198);
    var pl = mob ? 38 : 46, pr = 10, pt = 16, pb = 26;
    var pw = W - pl - pr, ph = Hh - pt - pb;
    var t0 = dayMs(s[0].date), t1 = dayMs(s[s.length - 1].date), span = Math.max(1, t1 - t0);
    var X = function (p) { return pl + pw * (dayMs(p.date) - t0) / span; };
    var vs = s.map(function (p) { return p.v; });
    var mn = Math.min.apply(null, vs), mx = Math.max.apply(null, vs);
    var pad = (mx - mn) || Math.max(1, Math.abs(mx) * 0.04);
    var lo = Math.max(0, mn - pad * 0.35), hi = mx + pad * 0.2;
    var Y = function (v) { return pt + ph * (1 - (v - lo) / (hi - lo)); };
    var diffs = s.map(function (p, i) { return i ? p.v - s[i - 1].v : 0; });
    var dMax = Math.max.apply(null, diffs.map(function (v) { return Math.abs(v); }).concat([1]));
    var bw = Math.max(3, Math.min(24, pw / Math.max(1, s.length) * 0.5));
    var unit = opt.unit || "";
    var bars = s.map(function (p, i) {
      if (!i || !diffs[i]) return "";
      var h = Math.max(1.2, Math.abs(diffs[i]) / dMax * ph * 0.4);
      var col = diffs[i] < 0 ? "#C8503F" : color;
      return '<rect class="chart-bar" style="animation-delay:' + (i * 30) + 'ms" x="' + (X(p) - bw / 2).toFixed(1) + '" y="' + (pt + ph - h).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + h.toFixed(1) + '" rx="' + Math.min(3, bw / 2) + '" fill="' + col + '" opacity=".2"><title>' + esc(p.date + " " + (diffs[i] > 0 ? "+" : "−") + num(Math.abs(diffs[i])) + unit) + '</title></rect>';
    }).join("");
    var line = s.map(function (p, i) { return (i ? "L" : "M") + X(p).toFixed(1) + " " + Y(p.v).toFixed(1); }).join(" ");
    var areaD = line + " L" + X(s[s.length - 1]).toFixed(1) + " " + (pt + ph) + " L" + X(s[0]).toFixed(1) + " " + (pt + ph) + " Z";
    var ticks = [mx, (mx + mn) / 2, mn].filter(function (v, i, a) { return a.indexOf(v) === i; });
    var grid = ticks.map(function (v) { return '<line x1="' + pl + '" x2="' + (W - pr) + '" y1="' + Y(v).toFixed(1) + '" y2="' + Y(v).toFixed(1) + '" stroke="#E2DED6" stroke-dasharray="2 4"/><text x="' + (pl - 6) + '" y="' + (Y(v) + 3.5).toFixed(1) + '" text-anchor="end">' + esc((opt.fmt || shortNum)(Math.round(v))) + '</text>'; }).join("");
    var every = Math.max(1, Math.ceil(s.length / (mob ? 4 : 6)));
    var marks = [];
    s.forEach(function (p, i) {
      if (!(i === 0 || i === s.length - 1 || i % every === 0)) return;
      var x = X(p), prevM = marks[marks.length - 1];
      if (prevM && x - prevM.x < (mob ? 46 : 58)) {   // 날짜가 붙어 보이지 않게 — 마지막 날짜를 우선한다
        if (i === s.length - 1) marks.pop(); else return;
      }
      marks.push({ x: x, i: i, p: p });
    });
    var xl = marks.map(function (m) {
      return '<text x="' + m.x.toFixed(1) + '" y="' + (Hh - 6) + '" text-anchor="' + (m.i === 0 ? "start" : (m.i === s.length - 1 ? "end" : "middle")) + '">' + esc(md(m.p.date)) + '</text>';
    }).join("");
    var dots = s.map(function (p, i) {
      var last = i === s.length - 1;
      return '<circle class="chart-dot" style="animation-delay:' + (150 + i * 30) + 'ms" cx="' + X(p).toFixed(1) + '" cy="' + Y(p.v).toFixed(1) + '" r="' + (last ? 4 : 2.6) + '" fill="' + (last ? color : "#fff") + '" stroke="' + color + '" stroke-width="' + (last ? 1 : 1.8) + '"><title>' + esc(p.date + " · " + num(p.v) + unit) + '</title></circle>';
    }).join("");
    var cid = "c" + (chartSeq++);
    chartData[cid] = { s: s, diffs: diffs, unit: unit, color: color, pl: pl, pt: pt, pw: pw, ph: ph, W: W, Hh: Hh, lo: lo, hi: hi, t0: t0, span: span };
    return '<div class="chart-wrap" data-chart="' + cid + '"><svg class="chart" viewBox="0 0 ' + W + ' ' + Hh + '" role="img" aria-label="' + esc(opt.label || key) + ' 일별 추이">' + grid + bars +
      '<path class="chart-area" d="' + areaD + '" fill="' + color + '" opacity=".07"/><path class="chart-line" pathLength="1000" d="' + line + '" fill="none" stroke="' + color + '" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>' +
      '<line class="chart-guide" x1="0" x2="0" y1="' + pt + '" y2="' + (pt + ph) + '" stroke="' + color + '"/><circle class="chart-hover" r="5.5" fill="' + color + '" stroke="#fff" stroke-width="1.5"/>' + dots + xl + '</svg><div class="chart-tip" hidden></div></div>';
  }
  function trendCard(title, key, color, unit, note) {
    var s = hSeries(key), last = s.length ? s[s.length - 1].v : null, pv = prevPoint(key);
    var d = pv ? last - pv.v : null;
    var win = s.slice(-8), sum = 0, n = 0;
    for (var i = 1; i < win.length; i++) { sum += win[i].v - win[i - 1].v; n++; }
    var avg = n ? Math.round(sum / n) : null;
    var dTxt = d == null ? '<span class="flat">첫 기록</span>' : (d ? '<b class="' + (d > 0 ? "up" : "down") + '">' + (d > 0 ? "+" : "−") + num(Math.abs(d)) + '</b><span class="tc-sub">전일 대비</span>' : '<span class="flat">전일과 같음</span>');
    return '<div class="card tc"><div class="tc-head"><div><div class="tc-l">' + esc(title) + '</div><div class="tc-v">' + (last == null ? "—" : num(last)) + '</div></div><div class="tc-d">' + dTxt + '</div></div>' +
      trend(key, color, { unit: unit, label: title }) +
      '<p class="tc-note">' + (avg == null ? esc(note || "") : "최근 " + n + "일 하루 평균 " + (avg >= 0 ? "+" : "−") + num(Math.abs(avg)) + esc(unit) + (note ? " · " + esc(note) : "")) + '</p></div>';
  }
  /* ---------------- 차트 툴팁: 마우스 hover + 터치 탭/드래그 (pointer 이벤트 통합) */
  function chartXY(d, p) { return d.pl + d.pw * (dayMs(p.date) - d.t0) / d.span; }
  function chartY(d, v) { return d.pt + d.ph * (1 - (v - d.lo) / (d.hi - d.lo)); }
  function showChartTip(wrap, cx, cy) {
    var d = chartData[wrap.getAttribute("data-chart")]; if (!d) return;
    var svg = wrap.querySelector("svg.chart"); if (!svg) return;
    var r = svg.getBoundingClientRect(); if (!r.width) return;
    var vx = (cx - r.left) / r.width * d.W, best = 0, bd = 1e9;
    d.s.forEach(function (p, i) { var dd = Math.abs(chartXY(d, p) - vx); if (dd < bd) { bd = dd; best = i; } });
    var p = d.s[best], x = chartXY(d, p), y = chartY(d, p.v);
    var guide = wrap.querySelector(".chart-guide"), hov = wrap.querySelector(".chart-hover"), tip = wrap.querySelector(".chart-tip");
    if (guide) { guide.setAttribute("x1", x.toFixed(1)); guide.setAttribute("x2", x.toFixed(1)); guide.classList.add("on"); }
    if (hov) { hov.setAttribute("cx", x.toFixed(1)); hov.setAttribute("cy", y.toFixed(1)); hov.classList.add("on"); }
    if (tip) {
      var dv = best ? p.v - d.s[best - 1].v : null;
      var dHtml = dv == null ? '<span class="ct-flat">첫 기록</span>'
        : (dv ? '<span class="ct-' + (dv > 0 ? "up" : "down") + '">' + (dv > 0 ? "+" : "−") + num(Math.abs(dv)) + esc(d.unit) + ' 전일 대비</span>'
        : '<span class="ct-flat">전일과 같음</span>');
      tip.innerHTML = '<b>' + esc(md(p.date)) + '</b><span>누적 ' + num(p.v) + esc(d.unit) + '</span>' + dHtml;
      tip.style.left = Math.max(14, Math.min(86, x / d.W * 100)) + "%";
      tip.style.top = (y / d.Hh * 100) + "%";
      tip.hidden = false; tip.classList.add("on");
    }
  }
  function hideChartTip(wrap) {
    ["chart-guide", "chart-hover", "chart-tip"].forEach(function (c) { var el = wrap.querySelector("." + c); if (el) el.classList.remove("on"); });
    var tip = wrap.querySelector(".chart-tip"); if (tip) tip.hidden = true;
  }
  function hideAllChartTips() {
    Array.prototype.forEach.call(document.querySelectorAll(".chart-wrap"), hideChartTip);
  }
  function cov(label, c, note, tone) {
    var p = c.pct == null ? 0 : c.pct;
    return '<div class="cov-row"><div class="h"><b>' + esc(label) + '</b><span>' + num(c.n) + ' / ' + num(c.of) + (note ? " · " + esc(note) : "") + '</span><em>' + pctTxt(c.pct) + '</em></div>' +
      '<div class="bar ' + (tone || "") + '"><i class="a" style="width:' + Math.max(0.6, p) + '%"></i></div></div>';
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
    var failed = S.collect.sources.filter(function (s) { return s.auto && s.status !== "success" && s.status !== "skipped"; });
    var hardFail = failed.filter(function (s) { return s.status !== "blocked" && s.status !== "partial"; });
    var lastRun = GH.runs && GH.runs.filter(function (x) { return x.name === "Daily Open Access Ingest"; })[0];
    var nIssue = o.high + o.medium + o.low;
    var lead = o.level === "ok" ? "모든 파이프라인이 정상이에요"
      : (hardFail.length ? "수집 " + hardFail.length + "곳이 실패했고, 확인할 항목이 " + nIssue + "건 있어요"
        : (failed.length ? "수집 " + failed.length + "곳이 잠시 막혔고(자동 재시도), 확인할 항목이 " + nIssue + "건 있어요"
          : "확인할 항목이 " + nIssue + "건 있어요"));
    var iss = S.issues.slice(0, 4).map(issueRow).join("") || '<p class="empty">지금은 확인할 항목이 없어요.</p>';
    var rt = r.by_rights || {}, wk = t.works || 1;
    var seg = [["cc0", "CC0", "a"], ["pd", "퍼블릭 도메인", "b"], ["curated", "직접 확인", "c"], ["unverified", "확인 중", "d"]];
    var rbar = seg.map(function (s) { return '<i class="' + s[2] + '" style="width:' + (100 * (rt[s[0]] || 0) / wk) + '%" title="' + s[1] + '"></i>'; }).join("");
    var rleg = seg.map(function (s, i) { return '<span style="--c:' + ["#2F5E5F", "#5B9A9B", "#E3A23B", "#C8503F"][i] + '">' + s[1] + ' ' + num(rt[s[0]] || 0) + '</span>'; }).join("");
    var ct = (S.collect.collected_today || {}).total;
    return head("개요", "렛츠아트 운영 현황", "마지막 빌드 " + esc(kst(S.build.built_at)) + " · " + esc(ago(S.build.built_at))) +
      '<section class="banner ' + (o.level === "ok" ? "" : "attn") + '"><div><div class="k">' + dot(o.level === "ok" ? "ok" : "warn") + (o.level === "ok" ? "정상 운영" : "확인 필요") + '</div><h2>' + esc(lead) + '</h2><p>' +
      (lastRun ? "마지막 일일 수집 " + esc(ago(lastRun.created_at)) + " · " + esc(lastRun.conclusion === "success" ? "성공" : lastRun.conclusion || "진행 중") : "수집은 매일 06:00(한국 시간)에 돌아요") +
      (ct != null ? " · 오늘(한국 날짜) 새로 들어온 작품 " + num(ct) + "점" : "") + '</p></div>' +
      '<div class="pills">' + (o.high ? '<span class="pill">높음 ' + o.high + '</span>' : "") + (o.medium ? '<span class="pill">보통 ' + o.medium + '</span>' : "") + (o.low ? '<span class="pill">낮음 ' + o.low + '</span>' : "") + '</div></section>' +
      '<section class="sec"><div class="grid g4">' +
      kpi("명화", t.works, delta(t.works, "works")) + kpi("풍경 사진", t.photos, delta(t.photos, "photos")) +
      kpi("미술관·박물관", t.museums, delta(t.museums, "museums")) + kpi("작가", t.artists, delta(t.artists, "artists")) + '</div></section>' +
      '<section class="sec"><h2>데일리 추이</h2><p class="sub">막대 = 그날 늘어난 양, 선 = 누적. 하루에 여러 번 빌드돼도 한국 날짜로 하루 한 점이에요. 점을 짚으면 그날 숫자가 보입니다.</p>' +
      '<div class="tgrid">' + trendCard("명화", "works", "#2F5E5F", "점", "미술관 공개 컬렉션") + trendCard("풍경 사진", "photos", "#5B9A9B", "장", "위키미디어·NASA·NPS·Unsplash") +
      trendCard("미술관·박물관", "museums", "#3F6F8A", "곳", "작품이 담긴 기관") + trendCard("작가", "artists", "#B77A12", "명", "수록 작가") + '</div></section>' +
      '<section class="sec"><div class="cols"><div class="card"><h2 class="serif" style="font-size:20px;font-weight:600;letter-spacing:-.04em;margin-bottom:22px">콘텐츠 커버리지</h2><div class="cov">' +
      cov("한국어 해설", c.docent_ko, "음성 도슨트·포커스 스크립트의 원천", c.docent_ko.pct < 20 ? "warn" : "") + cov("음성 녹음", c.voice, "", c.voice.pct < 5 ? "warn" : "") +
      cov("작품별 초점(액자 줌인 중심)", c.focal, "", "") + cov("색 팔레트", c.palette, "무드·색 검색", "") +
      cov("이미지 R2 보관", c.r2_images || { n: 0, of: 0, pct: 0 }, "외부 CDN 대신 우리 서버", "") + '</div></div>' +
      '<div class="card"><h2 class="serif" style="font-size:20px;font-weight:600;letter-spacing:-.04em;margin-bottom:6px">이용조건 상태</h2><p style="font-size:14px;color:var(--mute);margin-bottom:20px">명화 ' + num(t.works) + '점 기준</p>' +
      '<div style="font-family:\'Noto Serif KR\',serif;font-size:44px;font-weight:600;letter-spacing:-.05em">' + pctTxt(r.verified_pct) + '</div><p style="font-size:14px;color:var(--ink2);margin:2px 0 16px">확인 완료 ' + num(r.verified) + '점</p><div class="bar">' + rbar + '</div><div class="legend">' + rleg + '</div></div></div></section>' +
      '<section class="sec"><h2>커버리지 일일 증가</h2><p class="sub">항목별로 하루에 얼마나 채워지는지 — 막대가 그날 처리한 양, 선이 누적입니다.</p><div class="tgrid">' +
      trendCard("한국어 해설", "docent_ko", "#2F5E5F", "점", "음성·포커스 스크립트의 원천") + trendCard("음성 녹음", "voice", "#5B9A9B", "점", "신경망 음성 도슨트") +
      trendCard("작품별 초점", "focal", "#3F6F8A", "점", "액자 줌인 중심") + trendCard("색 팔레트", "palettes", "#B77A12", "점", "무드·색 검색") +
      trendCard("이미지 R2 보관", "r2_images", "#7A5E9B", "점", "외부 CDN 대신 우리 서버") + '</div></section>' +
      '<section class="sec"><h2>먼저 볼 항목</h2><div class="card" style="margin-top:14px">' + iss + '</div>' + (S.issues.length > 4 ? '<p style="margin-top:12px"><a class="link" href="#/quality">전체 ' + S.issues.length + '건 보기 →</a></p>' : "") + '</section>' +
      '<section class="sec"><div class="card"><h2 class="serif" style="font-size:20px;font-weight:600;letter-spacing:-.04em;margin-bottom:6px">최근 실행</h2><p style="font-size:14px;color:var(--mute);margin-bottom:6px">GitHub Actions</p>' +
      (GH.runs ? GH.runs.slice(0, 4).map(function (r2) { return '<div style="padding:12px 0;border-top:1px solid var(--line);font-size:14px">' + dot(r2.status !== "completed" ? "run" : r2.conclusion === "success" ? "ok" : "bad") + '<b>' + esc(r2.name) + '</b><span class="t-mute" style="float:right;font-size:13px">' + esc(ago(r2.created_at)) + '</span></div>'; }).join("") + '<p style="margin-top:10px"><a class="link" href="#/deploy">배포 기록 →</a></p>' : '<p class="empty">GitHub 기록을 불러오지 못했어요. <a class="link" target="_blank" rel="noopener" href="' + esc(S.links.actions) + '">직접 열기</a></p>') + '</div></section>';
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
        '<td><span class="cellwrap">' + esc(cur) + '</span>' + (s.cursor_updated_at ? '<small>' + esc(ago(s.cursor_updated_at)) + ' 갱신</small>' : "") + '</td></tr>';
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
      '<section class="sec"><h2>용량 추이</h2><div class="card" style="margin-top:14px">' + trend("site_bytes", "#5B9A9B", { label: "배포 용량", unit: "B", fmt: function (v) { return (v / 1000000000).toFixed(2) + " GB"; } }) + '</div></section>';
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
    $("#main").innerHTML = V[r]() + '<p class="foot">이 화면의 수치는 빌드가 남긴 실측 파일(data/admin/status.json)과 GitHub·렛츠허브의 공개 파일을 그대로 보여 줘요. 수정 기능과 비밀값은 없어요. 이 화면은 Cloudflare Access(구글 로그인)로 보호돼요.</p>';
    document.title = ROUTES.filter(function (x) { return x[0] === r; })[0][1] + " · 관리 · 렛츠아트";
    var chips = $("#wfChips"); if (chips) chips.addEventListener("click", function (e) { var b = e.target.closest("[data-wf]"); if (!b) return; sessionStorage.setItem("la_wf", b.getAttribute("data-wf")); render(); });
  }
  function start() {
    document.body.classList.remove("locked");
    var __gate = $("#gate"); if (__gate) __gate.hidden = true;
    var __app = $("#app"); if (__app) __app.hidden = false;
    loadAll(false).then(render).catch(function () { $("#main").innerHTML = head("오류", "상태 파일을 불러오지 못했어요", "data/admin/status.json 이 아직 만들어지지 않았을 수 있어요. 잠시 뒤 새로고침해 주세요."); });
    window.scrollTo(0, 0);
  }
  $("#main").addEventListener("click", function (e) { var b = e.target.closest("[data-copy]"); if (!b) return; if (navigator.clipboard) navigator.clipboard.writeText(b.getAttribute("data-copy")); b.textContent = "복사됨"; setTimeout(function () { b.textContent = "복사"; }, 1400); });
  /* 차트 툴팁: 마우스 hover + 터치 탭/드래그. 차트는 render()가 다시 그리므로 #main에 한 번만 위임한다 */
  $("#main").addEventListener("pointermove", function (e) {
    var w = e.target.closest ? e.target.closest(".chart-wrap") : null;
    if (!w) return;
    if (e.pointerType === "touch" && !w.querySelector(".chart-tip.on")) return; /* 터치는 탭으로 열고 드래그로 이동 */
    showChartTip(w, e.clientX, e.clientY);
  });
  $("#main").addEventListener("pointerdown", function (e) {
    var w = e.target.closest ? e.target.closest(".chart-wrap") : null;
    if (w) { showChartTip(w, e.clientX, e.clientY); return; }
    hideAllChartTips();
  });
  $("#main").addEventListener("pointerout", function (e) {
    var w = e.target.closest ? e.target.closest(".chart-wrap") : null;
    if (w && (!e.relatedTarget || !w.contains(e.relatedTarget))) hideChartTip(w);
  });
  window.addEventListener("hashchange", function () { render(); window.scrollTo(0, 0); });
  // 폭이 바뀌면 차트 뷰박스(글자 크기)를 다시 계산한다 (모바일 ↔ 데스크톱)
  var wasNarrow = window.innerWidth <= 900;
  window.addEventListener("resize", function () {
    var narrow = window.innerWidth <= 900;
    if (narrow !== wasNarrow) { wasNarrow = narrow; if (S) render(); }
  });

  /* Cloudflare Access 뒤에서 동작한다. 이 파일은 lets-admin Worker가 서빙한다.
     기기별 화면 잠금은 제거했다. */
  var btnOut = document.querySelector("#btnOut");
  if (btnOut) btnOut.addEventListener("click", function () { location.href = "/"; });
  var btnRefresh = document.querySelector("#btnRefresh");
  if (btnRefresh) btnRefresh.addEventListener("click", function () {
    var mn = document.querySelector("#main");
    if (mn) mn.innerHTML = '<p class="loading">불러오는 중…</p>';
    loadAll(true).then(render);
  });
  start();
})();


/* ── 기기 작업 — 아이맥·맥미니가 이 서비스에서 한 일 ─────────────────────────────
 * 공용 위젯(lets/js/lets-machine-widget.js)을 붙여 본문 아래에 두 기기의 오늘 작업과
 * 일별 추이를 한 줄로 보여 줍니다. 위젯은 렛츠허브의 공개 집계 파일만 읽습니다. */
(function () {
  /* 위젯이 스스로 .shell(왼쪽 메뉴+본문 2단 그리드) 안에 붙으면, 따라다니는 왼쪽 메뉴가
   * 위젯 위로 겹쳐 보인다. 그래서 자리를 먼저 .shell 바깥(바로 아래)에 만들어 둔다. */
  function renderNodeJobs() { var el = document.getElementById('artNodeJobs'); if (!el) return; fetch('../data/admin/status.json', { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (d) { var nodes = (d.collect && d.collect.nodes) || []; el.innerHTML = '<h2>렛츠아트 기기 작업 (자동 실행)</h2><p>공용 위젯은 mac-worker 큐 작업만 세어 launchd 자동 수집·음성 회차가 0건으로 보였습니다. 아래는 노드 원장·하트비트 실측입니다.</p>' + nodes.map(function (n) { var name = n.id === 'home-imac' ? '아이맥' : n.id === 'office-macmini' ? '맥미니' : n.id; var when = n.finished_at ? new Date(n.finished_at).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' }) : '—'; return '<p><b>' + name + '</b> 오늘 ' + (n.runs_today || 0) + '건 · 마지막 실행 ' + when + '</p>'; }).join(''); }).catch(function () { el.textContent = '기기 작업 실측을 불러오지 못했습니다.'; }); } function ensureHost() {
    if (document.getElementById('letsMachineWork')) return;
    var shell = document.querySelector('.app .shell') || document.querySelector('.shell');
    if (!shell || !shell.parentNode) return;
    var host = document.createElement('section');
    host.id = 'letsMachineWork';
    host.className = 'lets-machine-work';
    host.style.cssText = 'clear:both;position:relative;z-index:2;max-width:1360px;margin:0 auto;padding:34px 32px 100px;box-sizing:border-box';
    var own = document.createElement('section'); own.id = 'artNodeJobs'; own.style.cssText = host.style.cssText; shell.parentNode.insertBefore(own, shell.nextSibling); shell.parentNode.insertBefore(host, own.nextSibling); renderNodeJobs();
    shell.style.paddingBottom = '0';
  }
  function boot() {
    ensureHost();
    if (window.LetsMachineWidget) { window.LetsMachineWidget.mountSection('art'); return; }
    var s = document.createElement('script');
    s.src = 'https://pyw31337.github.io/lets/js/lets-machine-widget.js';
    s.defer = true;
    s.onload = function () { if (window.LetsMachineWidget) window.LetsMachineWidget.mountSection('art'); };
    document.head.appendChild(s);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
