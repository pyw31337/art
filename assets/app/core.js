/* Let's Art v2 — 공통 런타임 (데이터 로딩, 헤더/푸터, 유틸) */
(function () {
  "use strict";

  const BASE = (() => {
    const s = document.currentScript && document.currentScript.src;
    return s ? s.replace(/assets\/app\/core\.js.*$/, "") : "./";
  })();

  // ------------------------------------------------------------ 렛츠 통합 로그인
  //  작품 상세 페이지까지 같은 SDK를 쓰도록 core.js 가 직접 붙인다.
  (function mountLets() {
    // 화면별 추가 스타일은 항상 붙인다 (공통 CSS 는 SDK 가 스스로 넣는다)
    if (!document.querySelector('link[data-lets-extras]')) {
      const l = document.createElement("link");
      l.rel = "stylesheet"; l.href = BASE + "assets/app/lets-extras.css?v=20261212a"; l.setAttribute("data-lets-extras", "");
      document.head.appendChild(l);
    }
    /* 알림 발송자가 없어 전 페이지 빈 벨을 끈다 — SDK 로드 전 html 속성 */ document.documentElement.setAttribute("data-lets-nobell", ""); if (window.LetsAuth || document.querySelector('script[data-lets-auth]')) return;
    const s = document.createElement("script");
    s.src = "https://pyw31337.github.io/lets-sdk/sdk/lets-auth.js?v=20261224a"; s.setAttribute("data-lets-auth", ""); s.defer = true;
    s.onload = function () {
      ["lets-cloud.js", "lets-account-panel.js"].forEach(function (f) {
        const c = document.createElement("script");
        c.src = BASE + "assets/app/" + f; c.defer = true;
        document.head.appendChild(c);
      });
    };
    document.head.appendChild(s);
  })();

  // ------------------------------------------------------------ 아이콘
  const P = {
    play: '<path d="M7 4.5v15l13-7.5z" fill="currentColor" stroke="none"/>',
    pause: '<path d="M7 4h4v16H7zM13 4h4v16h-4z" fill="currentColor" stroke="none"/>',
    prev: '<path d="M18 5 8 12l10 7zM6 5v14"/>',
    next: '<path d="m6 5 10 7-10 7zM18 5v14"/>',
    frame: '<rect x="3" y="4" width="18" height="14" rx="1.5"/><path d="M8 21h8M12 18v3"/>',
    headphones: '<path d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="3" y="14" width="5" height="7" rx="1.5"/><rect x="16" y="14" width="5" height="7" rx="1.5"/>',
    museum: '<path d="m3 9 9-5 9 5M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 21h18"/>',
    theme: '<path d="M12 3l2.4 5.6L20 9.3l-4.3 3.9 1.2 5.8L12 16.1 7.1 19l1.2-5.8L4 9.3l5.6-.7z"/>',
    artist: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    home: '<path d="m3 11 9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    close: '<path d="M6 6l12 12M18 6 6 18"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    expand: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    shrink: '<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    fit: '<rect x="3" y="4" width="18" height="16" rx="1.5"/><rect x="7" y="7" width="10" height="10"/>',
    cinema: '<rect x="2" y="5" width="20" height="14" rx="1.5"/><path d="M2 9h20M2 15h20"/>',
    back: '<path d="m15 18-6-6 6-6"/>',
    arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    shuffle: '<path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5"/>',
    heart: '<path d="M12 20s-7-4.4-9-9.2C1.7 7.5 4 4.5 7.2 4.5c2 0 3.5 1.1 4.8 2.8 1.3-1.7 2.8-2.8 4.8-2.8 3.2 0 5.5 3 4.2 6.3C19 15.6 12 20 12 20z"/>',
    music: '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
    download: '<path d="M12 3v12M7 10l5 5 5-5M4 21h16"/>',
    upload: '<path d="M12 21V9M7 14l5-5 5 5M4 3h16"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    // ── Lucide 원본 (lucide-static 0.468.0, ISC) — 키: 화면에서 쓰는 이름
    "timeline": '<path d="M12 13v8" /> <path d="M12 3v3" /> <path d="M4 6a1 1 0 0 0-1 1v5a1 1 0 0 0 1 1h13a2 2 0 0 0 1.152-.365l3.424-2.317a1 1 0 0 0 0-1.635l-3.424-2.318A2 2 0 0 0 17 6z" />',
    "book": '<path d="M12 7v14" /> <path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z" />',
    "image": '<path d="M18 22H4a2 2 0 0 1-2-2V6" /> <path d="m22 13-1.296-1.296a2.41 2.41 0 0 0-3.408 0L11 18" /> <circle cx="12" cy="8" r="2" /> <rect width="16" height="16" x="6" y="2" rx="2" />',
    "map": '<path d="M14.106 5.553a2 2 0 0 0 1.788 0l3.659-1.83A1 1 0 0 1 21 4.619v12.764a1 1 0 0 1-.553.894l-4.553 2.277a2 2 0 0 1-1.788 0l-4.212-2.106a2 2 0 0 0-1.788 0l-3.659 1.83A1 1 0 0 1 3 19.381V6.618a1 1 0 0 1 .553-.894l4.553-2.277a2 2 0 0 1 1.788 0z" /> <path d="M15 5.764v15" /> <path d="M9 3.236v15" />',
    "palette": '<circle cx="13.5" cy="6.5" r=".5" fill="currentColor" /> <circle cx="17.5" cy="10.5" r=".5" fill="currentColor" /> <circle cx="8.5" cy="7.5" r=".5" fill="currentColor" /> <circle cx="6.5" cy="12.5" r=".5" fill="currentColor" /> <path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z" />',
    "brush": '<path d="m14.622 17.897-10.68-2.913" /> <path d="M18.376 2.622a1 1 0 1 1 3.002 3.002L17.36 9.643a.5.5 0 0 0 0 .707l.944.944a2.41 2.41 0 0 1 0 3.408l-.944.944a.5.5 0 0 1-.707 0L8.354 7.348a.5.5 0 0 1 0-.707l.944-.944a2.41 2.41 0 0 1 3.408 0l.944.944a.5.5 0 0 0 .707 0z" /> <path d="M9 8c-1.804 2.71-3.97 3.46-6.583 3.948a.507.507 0 0 0-.302.819l7.32 8.883a1 1 0 0 0 1.185.204C12.735 20.405 16 16.792 16 15" />',
    "hourglass": '<path d="M5 22h14" /> <path d="M5 2h14" /> <path d="M17 22v-4.172a2 2 0 0 0-.586-1.414L12 12l-4.414 4.414A2 2 0 0 0 7 17.828V22" /> <path d="M7 2v4.172a2 2 0 0 0 .586 1.414L12 12l4.414-4.414A2 2 0 0 0 17 6.172V2" />',
    "pin": '<path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0" /> <circle cx="12" cy="10" r="3" />',
    "flag": '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z" /> <line x1="4" x2="4" y1="22" y2="15" />',
    "briefcase": '<path d="M16 20V4a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16" /> <rect width="20" height="14" x="2" y="6" rx="2" />',
    "shapes": '<path d="M8.3 10a.7.7 0 0 1-.626-1.079L11.4 3a.7.7 0 0 1 1.198-.043L16.3 8.9a.7.7 0 0 1-.572 1.1Z" /> <rect x="3" y="14" width="7" height="7" rx="1" /> <circle cx="17.5" cy="17.5" r="3.5" />',
    "cap": '<path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z" /> <path d="M22 10v6" /> <path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5" />',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" /> <circle cx="9" cy="7" r="4" /> <path d="M22 21v-2a4 4 0 0 0-3-3.87" /> <path d="M16 3.13a4 4 0 0 1 0 7.75" />',
    "star": '<path d="M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z" />',
    "globe": '<circle cx="12" cy="12" r="10" /> <path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20" /> <path d="M2 12h20" />',
    "sparkles": '<path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z" /> <path d="M20 3v4" /> <path d="M22 5h-4" /> <path d="M4 17v2" /> <path d="M5 18H3" />',
    "quote": '<path d="M16 3a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2 1 1 0 0 1 1 1v1a2 2 0 0 1-2 2 1 1 0 0 0-1 1v2a1 1 0 0 0 1 1 6 6 0 0 0 6-6V5a2 2 0 0 0-2-2z" /> <path d="M5 3a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2 1 1 0 0 1 1 1v1a2 2 0 0 1-2 2 1 1 0 0 0-1 1v2a1 1 0 0 0 1 1 6 6 0 0 0 6-6V5a2 2 0 0 0-2-2z" />',
    "scroll": '<path d="M15 12h-5" /> <path d="M15 8h-5" /> <path d="M19 17V5a2 2 0 0 0-2-2H4" /> <path d="M8 21h12a2 2 0 0 0 2-2v-1a1 1 0 0 0-1-1H11a1 1 0 0 0-1 1v1a2 2 0 1 1-4 0V5a2 2 0 1 0-4 0v2a1 1 0 0 0 1 1h3" />',
    "compass": '<path d="m16.24 7.76-1.804 5.411a2 2 0 0 1-1.265 1.265L7.76 16.24l1.804-5.411a2 2 0 0 1 1.265-1.265z" /> <circle cx="12" cy="12" r="10" />',
    "footprints": '<path d="M4 16v-2.38C4 11.5 2.97 10.5 3 8c.03-2.72 1.49-6 4.5-6C9.37 2 10 3.8 10 5.5c0 3.11-2 5.66-2 8.68V16a2 2 0 1 1-4 0Z" /> <path d="M20 20v-2.38c0-2.12 1.03-3.12 1-5.62-.03-2.72-1.49-6-4.5-6C14.63 6 14 7.8 14 9.5c0 3.11 2 5.66 2 8.68V20a2 2 0 1 0 4 0Z" /> <path d="M16 17h4" /> <path d="M4 13h4" />',
    "pegman": '<circle cx="12" cy="5" r="1" /> <path d="m9 20 3-6 3 6" /> <path d="m6 8 6 2 6-2" /> <path d="M12 10v4" />',
    "calendar": '<rect width="18" height="18" x="3" y="4" rx="2" /> <path d="M16 2v4" /> <path d="M3 10h18" /> <path d="M8 2v4" /> <path d="M17 14h-6" /> <path d="M13 18H7" /> <path d="M7 14h.01" /> <path d="M17 18h.01" />',
    "layers": '<path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z" /> <path d="M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12" /> <path d="M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17" />',
    "lightbulb": '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5" /> <path d="M9 18h6" /> <path d="M10 22h4" />',
    "link": '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" /> <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" />',
    "clock": '<circle cx="12" cy="12" r="10" /> <polyline points="12 6 12 12 16 14" />',
    "landmark": '<line x1="3" x2="21" y1="22" y2="22" /> <line x1="6" x2="6" y1="18" y2="11" /> <line x1="10" x2="10" y1="18" y2="11" /> <line x1="14" x2="14" y1="18" y2="11" /> <line x1="18" x2="18" y1="18" y2="11" /> <polygon points="12 2 20 7 4 7" />',
    "library": '<path d="m16 6 4 14" /> <path d="M12 6v14" /> <path d="M8 8v12" /> <path d="M4 4v16" />',
    "feather": '<path d="M12.67 19a2 2 0 0 0 1.416-.588l6.154-6.172a6 6 0 0 0-8.49-8.49L5.586 9.914A2 2 0 0 0 5 11.328V18a1 1 0 0 0 1 1z" /> <path d="M16 8 2 22" /> <path d="M17.5 15H9" />',
    "frame2": '<line x1="22" x2="2" y1="6" y2="6" /> <line x1="22" x2="2" y1="18" y2="18" /> <line x1="6" x2="6" y1="2" y2="22" /> <line x1="18" x2="18" y1="2" y2="22" />',
    "eye": '<path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0" /> <circle cx="12" cy="12" r="3" />',
    "sun": '<circle cx="12" cy="12" r="4" /> <path d="M12 2v2" /> <path d="M12 20v2" /> <path d="m4.93 4.93 1.41 1.41" /> <path d="m17.66 17.66 1.41 1.41" /> <path d="M2 12h2" /> <path d="M20 12h2" /> <path d="m6.34 17.66-1.41 1.41" /> <path d="m19.07 4.93-1.41 1.41" />',
    "mountain": '<path d="m8 3 4 8 5-5 5 15H2L8 3z" />',
    "church": '<path d="M10 9h4" /> <path d="M12 7v5" /> <path d="M14 22v-4a2 2 0 0 0-4 0v4" /> <path d="M18 22V5.618a1 1 0 0 0-.553-.894l-4.553-2.277a2 2 0 0 0-1.788 0L6.553 4.724A1 1 0 0 0 6 5.618V22" /> <path d="m18 7 3.447 1.724a1 1 0 0 1 .553.894V20a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9.618a1 1 0 0 1 .553-.894L6 7" />',
    "crown": '<path d="M11.562 3.266a.5.5 0 0 1 .876 0L15.39 8.87a1 1 0 0 0 1.516.294L21.183 5.5a.5.5 0 0 1 .798.519l-2.834 10.246a1 1 0 0 1-.956.734H5.81a1 1 0 0 1-.957-.734L2.02 6.02a.5.5 0 0 1 .798-.519l4.276 3.664a1 1 0 0 0 1.516-.294z" /> <path d="M5 21h14" />',
    "drama": '<path d="M10 11h.01" /> <path d="M14 6h.01" /> <path d="M18 6h.01" /> <path d="M6.5 13.1h.01" /> <path d="M22 5c0 9-4 12-6 12s-6-3-6-12c0-2 2-3 6-3s6 1 6 3" /> <path d="M17.4 9.9c-.8.8-2 .8-2.8 0" /> <path d="M10.1 7.1C9 7.2 7.7 7.7 6 8.6c-3.5 2-4.7 3.9-3.7 5.6 4.5 7.8 9.5 8.4 11.2 7.4.9-.5 1.9-2.1 1.9-4.7" /> <path d="M9.1 16.5c.3-1.1 1.4-1.7 2.4-1.4" />',
    "flower": '<path d="M12 5a3 3 0 1 1 3 3m-3-3a3 3 0 1 0-3 3m3-3v1M9 8a3 3 0 1 0 3 3M9 8h1m5 0a3 3 0 1 1-3 3m3-3h-1m-2 3v-1" /> <circle cx="12" cy="8" r="2" /> <path d="M12 10v12" /> <path d="M12 22c4.2 0 7-1.667 7-5-4.2 0-7 1.667-7 5Z" /> <path d="M12 22c-4.2 0-7-1.667-7-5 4.2 0 7 1.667 7 5Z" />',
    "ship": '<path d="M12 10.189V14" /> <path d="M12 2v3" /> <path d="M19 13V7a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2v6" /> <path d="M19.38 20A11.6 11.6 0 0 0 21 14l-8.188-3.639a2 2 0 0 0-1.624 0L3 14a11.6 11.6 0 0 0 2.81 7.76" /> <path d="M2 21c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1s1.2 1 2.5 1c2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1" />',
    "building": '<path d="M6 22V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18Z" /> <path d="M6 12H4a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h2" /> <path d="M18 9h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-2" /> <path d="M10 6h4" /> <path d="M10 10h4" /> <path d="M10 14h4" /> <path d="M10 18h4" />',
    "swords": '<polyline points="14.5 17.5 3 6 3 3 6 3 17.5 14.5" /> <line x1="13" x2="19" y1="19" y2="13" /> <line x1="16" x2="20" y1="16" y2="20" /> <line x1="19" x2="21" y1="21" y2="19" /> <polyline points="14.5 6.5 18 3 21 3 21 6 17.5 9.5" /> <line x1="5" x2="9" y1="14" y2="18" /> <line x1="7" x2="4" y1="17" y2="20" /> <line x1="3" x2="5" y1="19" y2="21" />',
    "cat": '<path d="M12 5c.67 0 1.35.09 2 .26 1.78-2 5.03-2.84 6.42-2.26 1.4.58-.42 7-.42 7 .57 1.07 1 2.24 1 3.44C21 17.9 16.97 21 12 21s-9-3-9-7.56c0-1.25.5-2.4 1-3.44 0 0-1.89-6.42-.5-7 1.39-.58 4.72.23 6.5 2.23A9.04 9.04 0 0 1 12 5Z" /> <path d="M8 14v.5" /> <path d="M16 14v.5" /> <path d="M11.25 16.25h1.5L12 17l-.75-.75Z" />',
    "baby": '<path d="M9 12h.01" /> <path d="M15 12h.01" /> <path d="M10 16c.5.3 1.2.5 2 .5s1.5-.2 2-.5" /> <path d="M19 6.3a9 9 0 0 1 1.8 3.9 2 2 0 0 1 0 3.6 9 9 0 0 1-17.6 0 2 2 0 0 1 0-3.6A9 9 0 0 1 12 3c2 0 3.5 1.1 3.5 2.5s-.9 2.5-2 2.5c-.8 0-1.5-.4-1.5-1" />',
    "heart-hand": '<path d="M11 14h2a2 2 0 1 0 0-4h-3c-.6 0-1.1.2-1.4.6L3 16" /> <path d="m7 20 1.6-1.4c.3-.4.8-.6 1.4-.6h4c1.1 0 2.1-.4 2.8-1.2l4.6-4.4a2 2 0 0 0-2.75-2.91l-4.2 3.9" /> <path d="m2 15 6 6" /> <path d="M19.5 8.5c.7-.7 1.5-1.6 1.5-2.7A2.73 2.73 0 0 0 16 4a2.78 2.78 0 0 0-5 1.8c0 1.2.8 2 1.5 2.8L16 12Z" />',
    "search-check": '<path d="M14 2v4a2 2 0 0 0 2 2h4" /> <path d="M4.268 21a2 2 0 0 0 1.727 1H18a2 2 0 0 0 2-2V7l-5-5H6a2 2 0 0 0-2 2v3" /> <path d="m9 18-1.5-1.5" /> <circle cx="5" cy="14" r="3" />',
    "info2": '<path d="M3.85 8.62a4 4 0 0 1 4.78-4.77 4 4 0 0 1 6.74 0 4 4 0 0 1 4.78 4.78 4 4 0 0 1 0 6.74 4 4 0 0 1-4.77 4.78 4 4 0 0 1-6.75 0 4 4 0 0 1-4.78-4.77 4 4 0 0 1 0-6.76Z" /> <line x1="12" x2="12" y1="16" y2="12" /> <line x1="12" x2="12.01" y1="8" y2="8" />',
    "wand": '<path d="m21.64 3.64-1.28-1.28a1.21 1.21 0 0 0-1.72 0L2.36 18.64a1.21 1.21 0 0 0 0 1.72l1.28 1.28a1.2 1.2 0 0 0 1.72 0L21.64 5.36a1.2 1.2 0 0 0 0-1.72" /> <path d="m14 7 3 3" /> <path d="M5 6v4" /> <path d="M19 14v4" /> <path d="M10 2v2" /> <path d="M7 8H3" /> <path d="M21 16h-4" /> <path d="M11 3H9" />',
  };
  function icon(name, cls) {
    return `<svg class="icon ${cls || ""}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[name] || ""}</svg>`;
  }

  // ------------------------------------------------------------ 유틸
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const qs = (k, url) => new URL(url || location.href).searchParams.get(k);
  const fmt = (n) => (n == null ? "-" : Number(n).toLocaleString("ko-KR"));
  const store = {
    get(k, d) { try { const v = localStorage.getItem("la2:" + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem("la2:" + k, JSON.stringify(v)); } catch (e) { /* 저장 불가 환경 무시 */ } },
  };

  // zlib.crc32 호환 (작품 상세 샤드 계산용)
  const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
  function crc32(str) { const b = new TextEncoder().encode(str); let c = 0xffffffff; for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }

  // ------------------------------------------------------------ 데이터
  // 12초 제한 — 응답이 없으면 끝나지 않는 로딩 대신 오류 안내로 넘어간다.
  function fetchT(url, opts, ms) {
    const ac = typeof AbortController === "function" ? new AbortController() : null;
    const t = ac ? setTimeout(() => ac.abort(), ms || 12000) : 0;
    return fetch(url, Object.assign({}, opts || {}, ac ? { signal: ac.signal } : {})).finally(() => clearTimeout(t));
  }
  /* 데이터 오류 안내(1단계 공통 패턴): 이유 + 다시 시도 + 마지막으로 확인된 자료 날짜 */
  function errorBox(title) {
    let last = "";
    try { const v = localStorage.getItem("art.lastData"); const d = v ? new Date(v) : null; if (d && !isNaN(d)) last = window.LdsDate ? window.LdsDate.dateOnly(d) : `${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, "0")}.${String(d.getDate()).padStart(2, "0")}`; } catch (e) { /* ignore */ }
    const offline = typeof navigator !== "undefined" && navigator.onLine === false;
    return `<div class="la-error" role="alert"><b>${esc(title)}</b><p>${offline ? "인터넷 연결이 끊겨 있습니다. 연결을 확인한 뒤 다시 시도해 주세요." : "일시적인 네트워크 문제일 수 있습니다. 잠시 후 다시 시도해 주세요."}${last ? ` <span class="la-info" tabindex="0" role="button" aria-label="마지막으로 확인된 자료 날짜" data-tip="마지막으로 확인된 소장품 자료는 ${last} 기준입니다.">${icon("info")}</span>` : ""}</p><button type="button" class="la-error__retry" onclick="location.reload()">다시 시도</button></div>`;
  }
  let manifestP = null;
  const cache = new Map();
  function manifest() {
    if (!manifestP) {
      manifestP = fetchT(BASE + "data/v2/manifest.json", { cache: "no-cache" })
        .then((r) => r.json())
        .then((m) => { try { if (m && m.built_at) localStorage.setItem("art.lastData", m.built_at); } catch (e) { /* ignore */ } return m; })
        .catch(() => ({ build: "dev", shards: 128 }));
    }
    return manifestP;
  }
  async function get(path) {
    if (cache.has(path)) return cache.get(path);
    const p = manifest().then((m) => fetchT(`${BASE}data/v2/${path}?v=${m.build}`)).then((r) => {
      if (!r.ok) throw new Error(path + " " + r.status);
      return r.json();
    });
    cache.set(path, p);
    p.catch(() => cache.delete(path));
    return p;
  }
  // 전체 필터용 facets(작가 5,153명 포함 gzip 약 680KB)는 탐색 화면에서만 받는다.
  // 홈·액자·배경화면·설정은 기본 묶음(facets-core, gzip 약 45KB)만 먼저 받고,
  // 작가 목록(facets-artists, gzip 약 540KB)은 작가 섹션·작가 탭에 들어갈 때 따로 받는다.
  const facets = () => get("facets.json");
  const facetsCore = () => get("facets-core.json");
  const facetsArtists = () => get("facets-artists.json").then((d) => (d && d.artists) || []);
  const facetsArtistsTop = () => get("facets-artists-top.json").then((d) => (d && d.artists) || []);
  const stats = () => get("stats.json");
  // 배경화면 목록 항목은 반복 필드를 덜어 낸 경량 형식(i·t·a·th·r·wp·wt·wo)이다.
  // 화면 코드가 기대하는 im(2400px Pexels CDN)·m·y·q·g 를 여기서 한 번만 채운다.
  function hydrateWpItems(items) {
    for (const x of items || []) {
      if (!x) continue;
      if (x.wp === undefined) x.wp = 1;
      if (x.y === undefined) x.y = "";
      if (x.m === undefined) x.m = "Pexels";
      if (x.q === undefined) x.q = 0;
      if (x.g === undefined) x.g = "photo";
      if (!x.im && x.th) x.im = String(x.th).replace(/([?&])w=\d+/, "$1w=2400");
    }
    return items;
  }
  async function list(ref, opts) {
    const [type, id] = String(ref || "special:highlights").split(":");
    // id가 빈 참조("theme:" 등)는 조용히 하이라이트로 바꾸지 않는다.
    // 불러오기가 실패하면 호출한 쪽이 이유와 다시 시도를 보여줘야 한다.
    if (!id) throw new Error("빈 목록 참조: " + ref);
    if (type === "my") return myList(id);                       // 내 재생목록 (이 브라우저 설정)
    if (type === "special" && id === "favorites") return favList(); // 즐겨찾기
    if (type === "search") return searchList(decodeURIComponent(String(ref).slice(7))); // 검색 결과 재생목록 ('search:우산')
    if (type === "work") return workList(id);                    // 한 점짜리 재생목록 ('work:<작품ID>' — 사진 상세 주소가 액자모드로 넘어올 때)
    const idx = await get(`lists/${type}/${id}.json`);
    if (idx && idx.sharded) {
      // 배경화면 테마는 페이지 샤드(lists/wp/<id>/<n>.json)로 나뉘어 있다 — 수만 장이어도 한 번에 받지 않는다.
      hydrateWpItems(idx.items);
      if (opts && opts.full === false) return idx;   // wallpapers.html: 0쪽(인덱스)만 받고 스크롤할 때 샤드를 이어 받는다
      const pages = idx.pages || 1;
      if (pages <= 1) return idx;
      const base = idx.shard_base || ("wp/" + id);
      const all = (idx.items || []).slice();
      for (let p = 1; p < pages; p += 6) {           // 액자·컬렉션: 나머지 쪽을 합쳐 예전과 같은 전체 목록으로
        const batch = [];
        for (let q = p; q < Math.min(pages, p + 6); q++) batch.push(get(`lists/${base}/${q}.json`).then((d) => d.items || []));
        for (const part of await Promise.all(batch)) all.push(...hydrateWpItems(part));
      }
      return Object.assign({}, idx, { items: all });
    }
    return idx;
  }
  // 배경화면 테마의 page 쪽(0 = 인덱스.items). LA.list(ref, {full:false}) 로 받은 인덱스를 넘긴다.
  async function listShard(idx, page) {
    if (!idx) return [];
    if (!page) return idx.items || [];
    const base = idx.shard_base || ("wp/" + idx.id);
    const d = await get(`lists/${base}/${page}.json`);
    return hydrateWpItems(d.items || []);
  }
  // 사진 상세 주소(w/<작품ID>.html)는 액자모드로 바로 넘어온다. 그때 쓸 한 점짜리 재생목록.
  // 목록 파일을 38,000개 더 만들지 않고, 이미 받아 둔 작품 상세(샤드)에서 그 자리에서 만든다.
  async function workList(id) {
    const d = await work(id);
    if (!d) throw new Error("작품을 찾지 못했습니다: " + id);
    const item = { i: d.id, t: d.title || "", a: d.artist || "", y: d.year || "",
      th: d.thumb || d.img || "", im: d.img || "", m: d.museum_name || d.source_label || "" };
    if (Array.isArray(d.f)) item.f = d.f;
    return { type: "work", id: d.id, title: d.title || "", count: 1, items: [item] };
  }

  // ------------------------------------------------------------ 개인 설정 (localStorage, 파일로 내보내기/가져오기)
  // 구조: { version, playlists:[{id,name,sources:[ref…],shuffle}], favorites:[{i,t,a,y,th,im,m}], music:{…} }
  // 액자 화면 설정(보기 방식·간격 등)은 store "frame" 에 따로 있고 내보내기 파일에 함께 담긴다.
    // 배경음악 카드 커버: 저장소에 없는 assets/featured 대신 R2 에 있는 대표작 썸네일 (예전 경로는 404)
  const R2_FEATURED = "https://pub-685f237e5a544431bee558c5b29f3291.r2.dev/featured/thumbs/";
  // 배경음악 16곡: GitHub Pages 배포에서 빼고 R2(전용 오디오 버킷 letsart-audio)에서 불러온다 (2026-12-13 이전)
  const R2_BGM = "https://pub-4d8f51dec05a4fc08fe0790c76bb296b.r2.dev/bgm/v1/";
  const BUILTIN_MUSIC = [
    {
      id: "gymnopedie",
      title: "에릭 사티 · 짐노페디 1번 (Gymnopédie No.1)",
      composer: "에릭 사티 (Erik Satie, 1866~1925)",
      period: "근대 프랑스 아방가르드",
      story: "고대 스파르타의 나체 제전 짐노페디아에서 영감을 얻어 작곡된 신비롭고 고요한 피아노 명곡. 장식적 기교를 배제하고 담담하고 투명한 선율로 명화의 여백과 내면을 깊이 있게 음미하게 해줍니다.",
      src: R2_BGM + "bgm_gymnopedie.mp3",
      cover: R2_FEATURED + "art_starry_night.webp",
      mediaType: "lp"
    },
    {
      id: "clair_de_lune",
      title: "클로드 드뷔시 · 달빛 (Clair de Lune)",
      composer: "클로드 드뷔시 (Claude Debussy, 1862~1918)",
      period: "프랑스 인상주의 음악",
      story: "폴 베를렌의 시 '달빛'에서 영감을 받아 작곡된 베르가마스크 모음곡 3악장. 물결 위에 부서지는 은빛 달빛처럼 영롱한 인상주의 화풍과 완벽한 공명을 이루는 불후의 피아노 서정시입니다.",
      src: R2_BGM + "bgm_clair_de_lune.mp3",
      cover: R2_FEATURED + "art_mona_lisa.webp",
      mediaType: "cd"
    },
    {
      id: "bach_air",
      title: "J.S. 바흐 · G선상의 아리아 (Air on the G String)",
      composer: "요한 제바스티안 바흐 (J.S. Bach, 1685~1750)",
      period: "바로크 시대",
      story: "관현악 모음곡 3번 D장조 BWV 1068의 2악장 아리아. 바이올리니스트 아우구스트 빌헬미가 가장 낮은 G선 하나만으로 연주하도록 편곡하여 장엄하면서도 애절한 영혼의 울림을 전합니다.",
      src: R2_BGM + "bgm_bach_air.mp3",
      cover: R2_FEATURED + "paint_sargent_001.webp",
      mediaType: "lp"
    },
    {
      id: "chopin_nocturne",
      title: "쇼팽 · 녹턴 Op.9 No.2 (Nocturne in E-flat)",
      composer: "프레데리크 쇼팽 (Frédéric Chopin, 1810~1849)",
      period: "낭만주의 음악",
      story: "피아노의 시인 쇼팽이 20세 무렵 작곡한 가장 사랑받는 야상곡. 밤의 우아함과 낭만적 서정, 부드럽게 흐르는 멜로디가 갤러리 감상의 몰입도를 극대화합니다.",
      src: R2_BGM + "bgm_chopin_nocturne.mp3",
      cover: R2_FEATURED + "art_klimt_the_kiss.webp",
      mediaType: "cd"
    },
    {
      id: "bossa_antigua",
      title: "폴 데스몬드 · 보사 안티구아 (Bossa Antigua)",
      composer: "폴 데스몬드 & 짐 홀 (Paul Desmond & Jim Hall)",
      period: "쿨 재즈 / 보사노바",
      story: "라틴의 따뜻한 보사노바 리듬과 서정적인 알토 색소폰 멜로디가 어우러져 현대 미술과 갤러리 라운지의 여유로운 분위기를 자아내는 감각적인 곡입니다.",
      src: R2_BGM + "bgm_bossa_antigua.mp3",
      cover: R2_FEATURED + "art_picasso_demoiselles.webp",
      mediaType: "lp"
    },
    {
      id: "backbay_lounge",
      title: "백베이 라운지 (Back Bay Lounge)",
      composer: "앰비언트 컬렉티브 (Ambient Collective)",
      period: "모던 앰비언트 / 칠아웃",
      story: "미술관의 깊은 공간감과 고요한 발걸음을 연상시키는 절제된 어쿠스틱 사운드로, 온전히 작품의 조형적 디테일에 집중할 수 있도록 돕습니다.",
      src: R2_BGM + "bgm_backbay_lounge.mp3",
      cover: R2_FEATURED + "sculpt_rodin_thinker.webp",
      mediaType: "cd"
    },    {
      id: "goldberg_aria",
      title: "J.S. 바흐 · 골드베르크 변주곡 아리아 (Goldberg Variations, Aria)",
      composer: "요한 제바스티안 바흐 · 연주 키미코 이시자카",
      period: "바로크 시대",
      story: "잠 못 드는 백작을 위해 쓰였다는 전설이 있는 변주곡의 첫 곡. 한 음 한 음 또박또박 놓이는 아리아가 고요한 정물화와 실내화에 잘 어울립니다.",
      src: R2_BGM + "bgm_goldberg_aria.mp3",
      cover: R2_FEATURED + "print_durer_melencolia.webp",
      mediaType: "lp",
      license: "CC0",
      source: "https://commons.wikimedia.org/wiki/File:Kimiko_Ishizaka_-_01_-_Aria.ogg"
    },
    {
      id: "gnossienne1",
      title: "에릭 사티 · 그노시엔 1번 (Gnossienne No.1)",
      composer: "에릭 사티 (Erik Satie, 1866~1925)",
      period: "근대 프랑스",
      story: "마디줄도 박자표도 없이 흘러가는 신비로운 선율. 꿈결 같은 상징주의 그림이나 초현실주의 작품 앞에서 시간을 느슨하게 만들어 줍니다.",
      src: R2_BGM + "bgm_gnossienne1.mp3",
      cover: R2_FEATURED + "art_dali_persistence_of_memory.webp",
      mediaType: "cd",
      license: "Public domain",
      source: "https://commons.wikimedia.org/wiki/File:Satie_-_Gnossienne_1.ogg"
    },
    {
      id: "traumerei",
      title: "슈만 · 트로이메라이 (Träumerei, 어린이 정경 7번)",
      composer: "로베르트 슈만 (Robert Schumann, 1810~1856)",
      period: "낭만주의 음악",
      story: "'꿈'이라는 뜻의 짧은 소품. 어린 시절을 돌아보는 따뜻한 선율이 가족과 일상을 그린 그림에 다정한 온기를 더합니다.",
      src: R2_BGM + "bgm_traumerei.mp3",
      cover: R2_FEATURED + "art_seurat_grande_jatte.webp",
      mediaType: "lp",
      license: "Public domain",
      source: "https://commons.wikimedia.org/wiki/File:Robert_Schumann_-_scenes_from_childhood,_op._15_-_vii._dreaming.ogg"
    },
    {
      id: "moonlight",
      title: "베토벤 · 월광 소나타 1악장 (Moonlight Sonata, I)",
      composer: "루트비히 판 베토벤 (L. v. Beethoven, 1770~1827)",
      period: "고전·낭만주의",
      story: "잔잔히 반복되는 셋잇단음 위로 떠오르는 어두운 선율. 밤 풍경, 달빛, 고독한 인물화와 함께 깊은 몰입을 선사합니다.",
      src: R2_BGM + "bgm_moonlight.mp3",
      cover: R2_FEATURED + "art_munch_scream.webp",
      mediaType: "cd",
      license: "Public domain",
      source: "https://commons.wikimedia.org/wiki/File:Ludwig_van_Beethoven_-_sonata_no._14_in_c_sharp_minor_%27moonlight%27,_op._27_no._2_-_i._adagio_sostenuto.ogg"
    },
    {
      id: "gymnopedie3",
      title: "에릭 사티 · 짐노페디 3번 (Gymnopédie No.3)",
      composer: "에릭 사티 (Erik Satie, 1866~1925)",
      period: "근대 프랑스",
      story: "1번보다 더 낮고 느리게 가라앉는 세 번째 짐노페디. 여백이 많은 동양화나 미니멀한 현대 작품과 잘 어울립니다.",
      src: R2_BGM + "bgm_gymnopedie3.mp3",
      cover: R2_FEATURED + "asian_jeongseon_inwang.webp",
      mediaType: "lp",
      license: "CC0",
      source: "https://commons.wikimedia.org/wiki/File:Gymnop%C3%A9die_no.3.ogg"
    },
    {
      id: "bach_cello",
      title: "J.S. 바흐 · 무반주 첼로 모음곡 1번 전주곡 (Cello Suite No.1, Prélude)",
      composer: "요한 제바스티안 바흐 (J.S. Bach, 1685~1750)",
      period: "바로크 시대",
      story: "첼로 한 대가 그려 내는 끝없이 이어지는 아르페지오. 조각과 건축 사진처럼 형태와 구조가 돋보이는 작품에 차분한 리듬을 줍니다.",
      src: R2_BGM + "bgm_bach_cello.mp3",
      cover: R2_FEATURED + "sculpt_giacometti_walking_man.webp",
      mediaType: "cd",
      license: "CC0",
      source: "https://commons.wikimedia.org/wiki/File:Bach_Cello_Suite_1_Prelude_(BWV_1007)_Played_by_Chris.ogg"
    },
    {
      id: "grieg_morning",
      title: "그리그 · 아침의 기분 (Peer Gynt, Morning Mood)",
      composer: "에드바르 그리그 · 연주 Musopen 심포니",
      period: "낭만주의 음악",
      story: "플루트가 해 뜨는 장면을 그리는 관현악 소품. 아침 햇살이 비치는 풍경화와 하루를 여는 시간에 어울립니다.",
      src: R2_BGM + "bgm_grieg_morning.mp3",
      cover: R2_FEATURED + "photo_ansel_adams_tetons.webp",
      mediaType: "lp",
      license: "Public domain",
      source: "https://commons.wikimedia.org/wiki/File:Musopen_-_Morning.ogg"
    },
    {
      id: "liszt_consolation",
      title: "리스트 · 위안 3번 (Consolation No.3)",
      composer: "프란츠 리스트 (Franz Liszt, 1811~1886)",
      period: "낭만주의 음악",
      story: "화려한 기교 대신 노래하듯 흐르는 위로의 선율. 인상주의 풍경과 물가의 그림 앞에서 마음을 편안하게 풀어 줍니다.",
      src: R2_BGM + "bgm_liszt_consolation.mp3",
      cover: R2_FEATURED + "art_botticelli_venus.webp",
      mediaType: "cd",
      license: "Public domain",
      source: "https://commons.wikimedia.org/wiki/File:Franz_Liszt_-_Consolation_3.ogg"
    },
    {
      id: "vivaldi_winter",
      title: "비발디 · 사계 중 '겨울' 2악장 (Winter, Largo)",
      composer: "안토니오 비발디 · 연주 The Modena Chamber Orchestra",
      period: "바로크 시대",
      story: "창밖엔 눈비가 내리고 난롯가에 앉은 평화로운 장면을 그린 라르고. 겨울 풍경화와 실내 정경에 포근함을 더합니다.",
      src: R2_BGM + "bgm_vivaldi_winter.mp3",
      cover: R2_FEATURED + "art_velazquez_meninas.webp",
      mediaType: "lp",
      license: "Public Domain Mark",
      source: "https://commons.wikimedia.org/wiki/File:The_Modena_Chamber_Orchestra_-_Vivaldi%27s_Winter,_RV_297_-_II._Largo.ogg"
    },
    {
      id: "chopin_op72",
      title: "쇼팽 · 녹턴 E단조 Op.72-1 (Nocturne in E minor)",
      composer: "프레데리크 쇼팽 (Frédéric Chopin, 1810~1849)",
      period: "낭만주의 음악",
      story: "쇼팽이 10대에 쓴 야상곡. 낮게 출렁이는 왼손 위로 흐르는 애틋한 선율이 초상화와 밤의 그림에 잘 어울립니다.",
      src: R2_BGM + "bgm_chopin_op72.mp3",
      cover: R2_FEATURED + "art_klimt_the_kiss.webp",
      mediaType: "cd",
      license: "CC0",
      source: "https://commons.wikimedia.org/wiki/File:Chopin_Nocturne_in_Em,_Op._posth._72.ogg"
    },
  ];
  // 예전에 저장된 설정에는 새로 들어온 곡 id 가 없다 → 처음 보는 곡은 자동으로 재생목록에 넣는다 (사용자가 뺀 곡은 그대로)
  const MUSIC_KNOWN_KEY = "la.musicKnown";
  function mergeNewMusic(m) {
    try {
      const all = BUILTIN_MUSIC.map((x) => x.id);
      const known = JSON.parse(localStorage.getItem(MUSIC_KNOWN_KEY) || "null") || ["gymnopedie", "clair_de_lune", "bach_air", "chopin_nocturne", "bossa_antigua", "backbay_lounge"];
      const fresh = all.filter((id) => !known.includes(id));
      if (fresh.length && m && Array.isArray(m.builtin)) m.builtin = m.builtin.concat(fresh.filter((id) => !m.builtin.includes(id)));
      localStorage.setItem(MUSIC_KNOWN_KEY, JSON.stringify(all));
    } catch (e) { /* 저장소 불가 */ }
    return m;
  }
  const DEFAULT_PREFS = () => ({
    version: 1, playlists: [], favorites: [],
    music: { enabled: false, volume: 0.35, duck: true, shuffle: true, builtin: BUILTIN_MUSIC.map((m) => m.id), urls: [] },
  });
  const prefs = {
    get() {
      const p = Object.assign(DEFAULT_PREFS(), store.get("prefs", {}));
      p.music = Object.assign(DEFAULT_PREFS().music, p.music || {});
      const n0 = (p.music.builtin || []).length;
      mergeNewMusic(p.music);
      if (p.music.builtin.length !== n0 && store.get("prefs", null)) store.set("prefs", p);
      return p;
    },
    set(p) { store.set("prefs", p); window.dispatchEvent(new CustomEvent("la:prefs")); },
    update(fn) { const p = prefs.get(); fn(p); prefs.set(p); return p; },
    isFav(id) { return prefs.get().favorites.some((f) => f.i === id); },
    toggleFav(entry) {
      let on = false;
      prefs.update((p) => {
        const k = p.favorites.findIndex((f) => f.i === entry.i);
        if (k >= 0) p.favorites.splice(k, 1); else { p.favorites.unshift(entry); on = true; }
      });
      return on;
    },
    /** 설정 파일 (JSON) — 다른 기기·브라우저에서 가져오기로 이어서 쓴다 */
    exportData() {
      return { app: "letsart", kind: "settings", version: 1, exported_at: new Date().toISOString(),
               prefs: prefs.get(), frame: store.get("frame", {}),
               note: "내 기기에서 고른 음악 파일(로컬 파일)은 용량 때문에 포함되지 않습니다. 인터넷 주소로 추가한 음악은 포함됩니다." };
    },
    importData(data, mode = "replace") {
      if (!data || data.app !== "letsart" || data.kind !== "settings" || !data.prefs) throw new Error("렛츠아트 설정 파일이 아닙니다.");
      const cur = prefs.get();
      const inc = Object.assign(DEFAULT_PREFS(), data.prefs);
      if (mode === "merge") {
        const byId = new Map(cur.playlists.map((x) => [x.id, x]));
        inc.playlists.forEach((x) => byId.set(x.id, x));
        cur.playlists = [...byId.values()];
        const favIds = new Set(cur.favorites.map((f) => f.i));
        cur.favorites = cur.favorites.concat(inc.favorites.filter((f) => !favIds.has(f.i)));
        cur.music = Object.assign(cur.music, inc.music, { urls: [...new Map([...cur.music.urls, ...(inc.music.urls || [])].map((u) => [u.src, u])).values()] });
        prefs.set(cur);
      } else prefs.set(inc);
      if (data.frame && typeof data.frame === "object") store.set("frame", Object.assign(store.get("frame", {}), data.frame));
    },
  };

  function shuffleArr(a) { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; }
  async function myList(id) {
    const pl = prefs.get().playlists.find((x) => x.id === id);
    if (!pl) throw new Error("재생목록이 없습니다");
    const parts = await Promise.all(pl.sources.map((r) => list(r).catch(() => null)));
    const seen = new Set();
    let items = [];
    parts.forEach((p) => (p ? p.items : []).forEach((x) => { if (!seen.has(x.i)) { seen.add(x.i); items.push(x); } }));
    if (pl.shuffle !== false) shuffleArr(items);
    items = items.slice(0, 3000);
    return { type: "my", id, title: pl.name, count: items.length, items };
  }
  function favList() {
    const items = prefs.get().favorites.slice();
    return Promise.resolve({ type: "special", id: "favorites", title: "즐겨찾기", count: items.length, items });
  }

  // 내 기기 음악 파일 (IndexedDB, 이 브라우저에만 저장)
  const localMusic = (() => {
    const open = () => new Promise((res, rej) => {
      const r = indexedDB.open("letsart", 1);
      r.onupgradeneeded = () => r.result.createObjectStore("music", { keyPath: "id" });
      r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
    });
    const tx = async (mode, fn) => { const db = await open(); return new Promise((res, rej) => { const t = db.transaction("music", mode); const out = fn(t.objectStore("music")); t.oncomplete = () => res(out && out.result !== undefined ? out.result : out); t.onerror = () => rej(t.error); }); };
    return {
      async add(file) { const id = "local_" + Date.now() + "_" + Math.random().toString(36).slice(2, 7); await tx("readwrite", (s) => s.put({ id, title: file.name.replace(/\.[^.]+$/, ""), type: file.type, blob: file })); return id; },
      async list() { try { const r = await tx("readonly", (s) => s.getAll()); return (r || []).map(({ id, title }) => ({ id, title })); } catch (e) { return []; } },
      async url(id) { const r = await tx("readonly", (s) => s.get(id)); return r ? URL.createObjectURL(r.blob) : null; },
      async remove(id) { await tx("readwrite", (s) => s.delete(id)); },
    };
  })();

  /** 액자 배경음악 재생목록: [{title, src}] */
  async function musicQueue() {
    const m = prefs.get().music;
    const q = BUILTIN_MUSIC.filter((x) => (m.builtin || []).includes(x.id)).map((x) => ({ title: x.title, src: musicSrc(x) }));
    (m.urls || []).forEach((u) => q.push({ title: u.title || u.src, src: u.src }));
    for (const l of await localMusic.list()) { if (!(m.disabledLocal || []).includes(l.id)) q.push({ title: l.title, local: l.id }); }
    return m.shuffle ? shuffleArr(q) : q;
  }
  async function work(id) {
    const m = await manifest();
    const n = crc32(id) % (m.shards || 128);
    const shard = await get(`works/${String(n).padStart(3, "0")}.json`);
    return shard[id] || null;
  }
  const OFFLINE_MAX = 120;
  /** 오프라인 저장용: 작품들의 상세 데이터 파일(샤드) 주소 */
  async function workDataUrls(ids) {
    const m = await manifest();
    const set = new Set(ids.map((id) => `${BASE}data/v2/works/${String(crc32(id) % (m.shards || 128)).padStart(3, "0")}.json?v=${m.build}`));
    return [...set];
  }
  /** 재생목록을 이 기기에 저장 (서비스 워커가 있는 https 에서만). onProgress({done,total,failed}) */
  async function saveOffline(ref, items, onProgress) {
    const reg = "serviceWorker" in navigator ? await navigator.serviceWorker.getRegistration() : null;
    const sw = reg && (reg.active || reg.waiting || reg.installing);
    if (!sw) throw new Error("이 브라우저(또는 주소)에서는 오프라인 저장을 쓸 수 없어요.");
    // 다른 사이트 이미지는 브라우저가 실제보다 크게 계산해(작품당 수 MB) 저장 공간 한도에 빨리 닿는다 → 120점, 큰 이미지만
    if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});
    const m = await manifest();
    const pick = items.slice(0, OFFLINE_MAX);
    const [type, id] = String(ref).split(":");
    const data = [`${BASE}data/v2/facets-core.json?v=${m.build}`];  // 액자 설정 화면이 쓰는 기본 목록(작가 목록 제외)
    if (id && type !== "my" && !(type === "special" && id === "favorites")) data.push(`${BASE}data/v2/lists/${type}/${id}.json?v=${m.build}`);
    const urls = [...data, ...(await workDataUrls(pick.map((x) => x.i))), ...pick.map((x) => x.im).filter(Boolean)];
    const key = ref + ":" + Date.now();
    return new Promise((resolve) => {
      const onMsg = (ev) => {
        const d = ev.data || {};
        if (d.type !== "offline-progress" || d.key !== key) return;
        onProgress && onProgress(d);
        if (d.done >= d.total) { navigator.serviceWorker.removeEventListener("message", onMsg); store.set("offline", { ref, count: pick.length, at: Date.now() }); resolve(d); }
      };
      navigator.serviceWorker.addEventListener("message", onMsg);
      sw.postMessage({ type: "offline-save", key, urls });
    });
  }

  // ------------------------------------------------------------ 검색 (다국어/별칭/공백 무관 정규화)
  const SEARCH_ALIASES = {
    "다빈치": ["da vinci", "leonardo", "레오나르도", "다빈치"],
    "다 빈치": ["da vinci", "leonardo", "레오나르도", "다빈치"],
    "davinci": ["da vinci", "leonardo", "레오나르도", "다빈치"],
    "vinci": ["da vinci", "leonardo", "레오나르도", "다빈치"],
    "고흐": ["van gogh", "gogh", "빈센트", "반 고흐"],
    "반고흐": ["van gogh", "gogh", "빈센트", "반 고흐"],
    "반 고흐": ["van gogh", "gogh", "빈센트", "반 고흐"],
    "vangogh": ["van gogh", "gogh", "빈센트", "반 고흐", "고흐"],
    "gogh": ["van gogh", "gogh", "빈센트", "반 고흐", "고흐"],
    "모네": ["monet", "클로드", "모네"],
    "monet": ["monet", "클로드", "모네"],
    "르누아르": ["renoir", "오귀스트", "르누아르"],
    "renoir": ["renoir", "오귀스트", "르누아르"],
    "피카소": ["picasso", "파블로", "피카소"],
    "picasso": ["picasso", "파블로", "피카소"],
    "마네": ["manet", "에두아르", "마네"],
    "manet": ["manet", "에두아르", "마네"],
    "세잔": ["cezanne", "폴", "세잔"],
    "cezanne": ["cezanne", "폴", "세잔"],
    "클림트": ["klimt", "구스타프", "클림트"],
    "klimt": ["klimt", "구스타프", "클림트"],
    "샤갈": ["chagall", "마르크", "샤갈"],
    "chagall": ["chagall", "마르크", "샤갈"],
    "렘브란트": ["rembrandt", "렘브란트"],
    "rembrandt": ["rembrandt", "렘브란트"],
    "베르메르": ["vermeer", "요하네스", "베르메르", "페르메이르"],
    "페르메이르": ["vermeer", "요하네스", "베르메르", "페르메이르"],
    "vermeer": ["vermeer", "요하네스", "베르메르", "페르메이르"],
    "뭉크": ["munch", "에드바르", "뭉크"],
    "munch": ["munch", "에드바르", "뭉크"],
    "밀레": ["millet", "장프랑수아", "밀레"],
    "millet": ["millet", "밀레"],
    "쿠르베": ["courbet", "귀스타브", "쿠르베"],
    "courbet": ["courbet", "귀스타브", "쿠르베"],
    "사전트": ["sargent", "존싱어", "사전트"],
    "sargent": ["sargent", "사전트"],
    "드가": ["degas", "에드가", "드가"],
    "degas": ["degas", "드가"],
    "로댕": ["rodin", "오귀스트", "로댕"],
    "rodin": ["rodin", "로댕"],
    "라파엘로": ["raphael", "raffaello", "산치오", "라파엘로"],
    "raphael": ["raphael", "raffaello", "라파엘로"],
    "미켈란젤로": ["michelangelo", "미켈란젤로"],
    "michelangelo": ["michelangelo", "미켈란젤로"],
    "보티첼리": ["botticelli", "산드로", "보티첼리"],
    "botticelli": ["botticelli", "보티첼리"],
    "카라바조": ["caravaggio", "카라바조"],
    "caravaggio": ["caravaggio", "카라바조"],
    "고야": ["goya", "프란시스코", "고야"],
    "goya": ["goya", "고야"],
    "루벤스": ["rubens", "페테르", "루벤스"],
    "rubens": ["rubens", "루벤스"],
    "터너": ["turner", "윌리엄", "터너"],
    "turner": ["turner", "터너"],
    "칸딘스키": ["kandinsky", "바실리", "칸딘스키"],
    "kandinsky": ["kandinsky", "칸딘스키"],
    "몬드리안": ["mondrian", "피에트", "몬드리안"],
    "mondrian": ["mondrian", "몬드리안"],
    "마티스": ["matisse", "앙리", "마티스"],
    "matisse": ["matisse", "마티스"]
  };

  // 검색 인덱스 v2 (data/v2/search/<paintings|photos>.json) → 검색용 행으로 한 번만 풀어 둔다.
  // 새 인덱스가 아직 없는 빌드(예전 데이터)에서는 search.json 하나를 그대로 쓴다.
  const searchCache = new Map();
  function unpackSearch(idx) {
    if (!idx || idx.v !== 2) {
      return (idx && idx.rows ? idx.rows : []).map((r) => ({
        hay: (r[1] + " " + r[2] + " " + r[3] + " " + r[4] + " " + r[6]).toLowerCase(),
        hayClean: (r[1] + r[2] + r[3] + r[4] + r[6]).toLowerCase().replace(/\s+/g, ""),
        hit: { i: r[0], t: r[1], a: r[3], th: r[5], m: r[6] },
      }));
    }
    return idx.rows.map((r) => {
      const [a, aEn] = idx.artists[r[3]] || ["", ""];
      const m = idx.museums[r[4]] || "";
      let rest = r[6] || "";
      if (rest.includes("*")) { const seg = rest.split("/"); rest = rest.replace("*", seg[seg.length - 2] || ""); }
      const text = [r[1], r[2], a, aEn, m];
      const th = (idx.prefixes[r[5]] || "") + rest;
      const hit = { i: r[0], t: r[1], a, th, m };
      // 확장 열 (v2 뒤): 7 주제어 번호 · 8 장르 · 9 큰 이미지(썸네일과의 차이) · 10 가로/세로 비 · 11 연도
      if (r.length > 7) {
        const im = imgFromDiff(th, r[9]);
        if (im) hit.im = im;
        if (r[10]) hit.r = r[10];
        if (r[11]) hit.y = r[11];
        const g = GENRE_KEYS[r[8]];
        if (g && g !== "painting") hit.g = g;
        if (g === "photo") hit.q = 2;
      }
      return {
        hay: text.join(" ").toLowerCase(),
        hayClean: text.join("").toLowerCase().replace(/\s+/g, ""),
        kw: r[7] ? r[7].split(" ").map(Number) : [],
        hit,
      };
    });
  }
  // 빌드(unified.GENRES)와 같은 순서
  const GENRE_KEYS = ["painting", "modern", "print", "sculpture", "photo_art", "object", "photo", "contemporary"];
  const GENRE_NAMES = { painting: "명화", modern: "근현대 미술", print: "판화·드로잉", sculpture: "조각", photo_art: "작가 사진", object: "공예·오브제", photo: "풍경·주제 사진", contemporary: "현대미술·설치" };
  /** 'p.s.mid' → 썸네일 앞 p글자 + mid + 뒤 s글자, '=' → 썸네일 그대로, '!url' → 주소 그대로 */
  function imgFromDiff(th, d) {
    if (!d) return "";
    if (d === "=") return th;
    if (d[0] === "!") return d.slice(1);
    const a = d.indexOf("."), b = d.indexOf(".", a + 1);
    if (a < 0 || b < 0) return "";
    const p = +d.slice(0, a), sfx = +d.slice(a + 1, b);
    return th.slice(0, p) + d.slice(b + 1) + (sfx ? th.slice(th.length - sfx) : "");
  }
  // 통합 검색 어휘 (data/v2/search/vocab.json): '우산' ↔ umbrella·parasol 처럼 한/영 동의어를 개념 하나로
  let vocabP = null;
  function vocab() {
    if (!vocabP) vocabP = get("search/vocab.json").catch(() => ({ parts: ["paintings", "photos"], concepts: [] }));
    return vocabP;
  }
  const normQ = (x) => String(x || "").trim().toLowerCase();
  /** 검색어와 맞는 개념들: 동의어와 같거나, 검색어가 동의어를 품거나, 동의어가 검색어로 시작(두 글자 이상) */
  async function matchConcepts(q) {
    const v = await vocab();
    const k = normQ(q), kc = k.replace(/\s+/g, "");
    if (!kc) return [];
    const out = [];
    (v.concepts || []).forEach((c, idx) => {
      const words = [...(c.ko || []), ...(c.en || [])].map(normQ);
      let score = 0;
      for (const w of words) {
        const wc = w.replace(/\s+/g, "");
        if (wc === kc) { score = Math.max(score, 3); break; }
        if (kc.length >= 2 && wc.length >= 2 && (wc.startsWith(kc) || (kc.includes(wc) && wc.length >= Math.min(3, kc.length)))) score = Math.max(score, wc.startsWith(kc) ? 2 : 1);
      }
      if (score && c.n) out.push({ id: c.id, idx, name: (c.ko || [])[0] || c.id, ko: c.ko, en: c.en, count: c.n, score, ref: "topic:" + c.id });
    });
    return out.sort((a, b) => b.score - a.score || b.count - a.count).slice(0, 6);
  }
  /** 검색어에 맞는 주제 묶음 (검색 화면 상단 '주제' 칩 · 액자 재생 버튼용) */
  async function searchTopics(q) { return matchConcepts(q); }
  /** 검색 결과 전체를 액자 재생목록으로: 맞는 주제 목록(명화·사진·오브제 전부) + 제목·작가 검색 결과 */
  async function searchList(q) {
    const topics = (await matchConcepts(q)).filter((c) => c.score >= 2);
    const seen = new Set();
    const items = [];
    for (const c of topics.slice(0, 2)) {
      try {
        const l = await get(`lists/topic/${c.id}.json`);
        for (const it of l.items || []) if (!seen.has(it.i)) { seen.add(it.i); items.push(it); }
      } catch (e) { /* 주제 목록이 없으면 건너뜀 */ }
    }
    for (const h of await search(q, 600)) if (h.im && !seen.has(h.i)) { seen.add(h.i); items.push(h); }
    return { type: "search", id: q, title: `‘${q}’ 검색`, count: items.length, items,
             meta: { desc: topics.length ? `${topics.map((c) => c.name).join(" · ")} 주제의 명화·사진·오브제` : "제목·작가·소장처 검색 결과", topics } };
  }
  function searchIndex(part) {
    if (!searchCache.has(part)) {
      const p = get(`search/${part}.json`).then(unpackSearch).catch((e) => {
        if (part !== "paintings") throw e;
        return get("search.json").then(unpackSearch); // 예전 빌드 호환
      });
      searchCache.set(part, p);
      p.catch(() => searchCache.delete(part));
    }
    return searchCache.get(part);
  }
  /** 검색창에 들어가면 미리 받아 두기 (첫 검색 지연 줄이기) */
  function warmSearch() { searchIndex("paintings").catch(() => {}); vocab(); }

  /** opts.photos: 풍경 사진까지 찾기 (사진 인덱스는 이때만 받는다) */
  async function search(q, limit = 120, opts = {}) {
    const rawQ = (q || "").trim().toLowerCase();
    if (!rawQ) return [];
    const qClean = rawQ.replace(/\s+/g, "");
    
    // 별칭 확장 쿼리 집합 구성
    const queries = new Set([rawQ, qClean]);
    for (const [key, aliases] of Object.entries(SEARCH_ALIASES)) {
      const keyClean = key.replace(/\s+/g, "");
      if (rawQ.includes(key.toLowerCase()) || qClean.includes(keyClean)) {
        aliases.forEach((a) => {
          queries.add(a.toLowerCase());
          queries.add(a.toLowerCase().replace(/\s+/g, ""));
        });
      }
    }
    // 주제어(개념) 동의어도 함께: '우산' → umbrella · parasol · 양산
    const concepts = await matchConcepts(rawQ);
    const strong = concepts.filter((c) => c.score >= 2);
    const kwSet = new Set(strong.map((c) => c.idx));
    for (const c of strong) for (const w of [...(c.ko || []), ...(c.en || [])]) { const x = normQ(w); if (x.length >= 2) queries.add(x); }
    const queryList = [...queries].filter(Boolean);

    const out = [];
    const seen = new Set();
    const scan = (rows) => {
      for (const r of rows) {
        if (out.length >= limit) return;
        if (seen.has(r.hit.i)) continue;
        let ok = kwSet.size && r.kw && r.kw.some((k) => kwSet.has(k));
        if (!ok) for (const qItem of queryList) { if (r.hay.includes(qItem) || r.hayClean.includes(qItem)) { ok = true; break; } }
        if (ok) { out.push(r.hit); seen.add(r.hit.i); }
      }
    };
    // 명화 → 조각·사진·공예 → 풍경·주제 사진 순서로 (opts.photos === false 이면 풍경 사진 인덱스는 받지 않는다)
    // 인덱스가 10개 파트·총 24MB라, 첫 검색은 전부 받기까지 오래 걸린다.
    // 그래서 opts.onBatch(partial, done)가 있으면 파트마다 지금까지 모인 결과를
    // 바로 넘겨 화면이 부분 결과부터 그릴 수 있게 한다 (순서는 그대로, 전체를 한 번에
    // 기다리지 않는다). 호출 쪽이 onBatch를 안 쓰면 기존 동작과 같다.
    const v = await vocab();
    const parts = (v.parts && v.parts.length ? v.parts : ["paintings", "photos"]).filter((p) => !(p === "photos" && opts.photos === false));
    for (let pi = 0; pi < parts.length; pi++) {
      if (out.length >= limit) break;
      scan(await searchIndex(parts[pi]).catch(() => []));
      if (opts.onBatch) opts.onBatch(out.slice(), out.length >= limit || pi === parts.length - 1);
    }
    return out;
  }

  // ------------------------------------------------------------ 링크
  function frameUrl(o = {}) {
    const u = new URLSearchParams();
    if (o.list) u.set("list", o.list);
    if (o.start) u.set("start", o.start);
    if (o.docent) u.set("docent", "1");
    if (o.mode) u.set("mode", o.mode);
    if (o.music) u.set("music", o.music);
    if (o.orient) u.set("orient", o.orient);
    if (o.go) u.set("go", "1");
    return BASE + "frame.html" + (u.toString() ? "?" + u : "");
  }
  // 작품마다 정적 상세 페이지가 있다 (w/<작품ID>.html)
  const workUrl = (id, from) => BASE + "w/" + encodeURIComponent(id) + ".html" + (from ? "?from=" + encodeURIComponent(from) : "");
  const collectionUrl = (type, id) => `${BASE}collection.html?type=${type}&id=${encodeURIComponent(id)}`;

  // ------------------------------------------------------------ 이미지
  // 저장소 안 썸네일(assets/thumbs/…)은 페이지 깊이(w/ 상세 등)와 상관없이 BASE 기준으로
  const resolveSrc = (src) => (src && /^assets\//.test(src) ? BASE + src : src || "");
  const DPR = () => Math.min(2, Math.max(1, window.devicePixelRatio || 1));
  const WM_BUCKETS = [250, 330, 500, 960, 1280, 1920, 2560, 3840]; // 액자(대형·4K)용 고해상도 포함   // 위키미디어 표준 썸네일 폭 (그 밖의 폭은 거절·지연될 수 있음)
  const AIC_BUCKETS = [200, 400, 600, 843];
  /**
   * 화면에 보일 크기(css px)에 맞춰 원천 이미지 주소의 해상도를 고른다 (2배 화면 기준).
   * cssW: 보일 폭, opt.h: 보일 높이, opt.r: 그림 비율(가로/세로) — 파노라마처럼 납작한 그림이 cover 로 잘릴 때 필요한 폭까지 계산
   */
  function sized(src, cssW, opt) {
    src = resolveSrc(src);
    if (!src || !cssW) return src;
    opt = opt || {};
    let need = cssW;
    if (opt.h && opt.r) need = Math.max(cssW, opt.h * opt.r);
    need = Math.round(need * DPR());
    let m;
    if ((m = src.match(/^(https:\/\/upload\.wikimedia\.org\/wikipedia\/commons\/thumb\/.+\/)(\d+)px-([^/]+)$/))) {
      const b = WM_BUCKETS.find((x) => x >= need) || 3840;
      return +m[2] === b ? src : `${m[1]}${b}px-${m[3]}`;
    }
    if ((m = src.match(/^(https:\/\/www\.artic\.edu\/iiif\/2\/[^/]+\/full\/)(\d+),(\/0\/default\.jpg)$/))) {
      const b = AIC_BUCKETS.find((x) => x >= need) || 843;
      return `${m[1]}${b},${m[3]}`;
    }
    if (/^https:\/\/images\.unsplash\.com\//.test(src)) {
      const u = new URL(src); u.searchParams.set("w", String(Math.min(3840, Math.ceil(need / 100) * 100))); u.searchParams.set("q", need > 1600 ? "85" : "80"); return u.toString();
    }
    if (/^https:\/\/images\.pexels\.com\//.test(src)) {
      const u = new URL(src); u.searchParams.set("w", String(Math.min(2400, Math.max(400, Math.ceil(need / 100) * 100)))); return u.toString();
    }
    if (/^https:\/\/images-assets\.nasa\.gov\/.+~(small|thumb|medium)\.jpg$/.test(src) && need > 1600) return src.replace(/~(small|thumb|medium)\.jpg$/, "~orig.jpg");     if (/^https:\/\/images-assets\.nasa\.gov\/.+~(small|thumb)\.jpg$/.test(src) && need > 600) return src.replace(/~(small|thumb)\.jpg$/, "~medium.jpg");
    if (/\.r2\.dev\/thumbnails\/\d+\.webp$/.test(src) && need > 320) return src.replace("/thumbnails/", "/uhd/");
    if (/\.r2\.dev\/featured\/thumbs\//.test(src) && need > 560) return src.replace("/featured/thumbs/", "/featured/");
    if (/^https:\/\/images\.metmuseum\.org\/CRDImages\/.+\/web-large\//.test(src) && need > 900) return src.replace("/web-large/", "/original/");
    return src;
  }
  /**
   * <img> 태그. 썸네일은 모두 여기로 — 해상도 맞춤(sized) · 주인공 초점(LA.focus) · 깨진 이미지 대체.
   * opts: { w: 보일 폭(css px), h, r, fb: [대체 이미지 주소…], f: 초점 배열, eager, tall }
   */
  function img(src, alt, cls, extra, opts) {
    opts = opts || {};
    const orig = resolveSrc(src);
    const best = opts.w ? sized(orig, opts.w, opts) : orig;
    const fb = [best !== orig ? orig : "", ...(opts.fb || []).map(resolveSrc)].filter((u, i, a) => u && u !== best && a.indexOf(u) === i);
    extra = extra || "";
    const f = Array.isArray(opts.f) && !/data-f=/.test(extra) ? ` data-f="${opts.f.join(",")}"` : "";
    const onload = /onload=/.test(extra) ? "" : ' onload="LA.focus(this)"';
    const lazy = /loading=/.test(extra) ? "" : opts.eager ? 'loading="eager" fetchpriority="high"' : 'loading="lazy"';
    /* LDS §32-10 흐림에서 선명하게 — 콘텐츠 이미지에 공용 blur-up 훅(data-lds-blur)을 단다 */
    return `<img src="${esc(best)}" alt="${esc(alt || "")}" class="${cls || ""}" ${lazy} decoding="async" referrerpolicy="no-referrer" data-lds-blur${fb.length ? ` data-fb="${esc(fb.join("|"))}"` : ""}${f}${opts.tall ? ` data-tall="${opts.tall}"` : ""} onerror="LA.imgFail(this)"${onload} ${extra}>`;
  }
  /** 이미지가 안 열리면 대체 주소를 차례로 → 모두 실패하면 빈칸 대신 종이 톤 자리표시 */
  function imgFail(el) {
    const fb = (el.dataset.fb || "").split("|").filter(Boolean);
    if (fb.length) { el.dataset.fb = fb.slice(1).join("|"); delete el.dataset.focused; el.src = fb[0]; return; }
    // 스미스소니언(ids.si.edu)은 같은 주소로도 가끔 이미지 대신 차단 안내 페이지를 돌려준다.
    // 크기(max)를 바꾼 주소는 다른 응답이라 한 번 더 시도해 본다 (R2 미러가 아직 없는 작품용).
    if (!el.dataset.rx && /^https:\/\/ids\.si\.edu\//.test(el.src || "")) {
      const alt = el.src.replace(/([?&]max=)\d+/, "$1=300");
      if (alt !== el.src) { el.dataset.rx = "1"; delete el.dataset.focused; el.src = alt; return; }
    }
    el.onerror = null;
    el.classList.add("img-miss");
    const box = el.parentElement;
    if (box) box.classList.add("ph-miss");
  }

  // ------------------------------------------------------------ 레이아웃
  // 메뉴: 홈 · 미술관 · 작가 · 테마 · 시대 · 도슨트 · 내 액자 (모바일은 하단 탭바 5칸 + 가운데 액자 버튼)
  /* 홈은 상단 로고(렛츠아트)가 맡는다 — LDS v4 머리말 규칙. 메뉴는 2~4자 명사. */
  const NAV = [
    ["museum", "미술관", "explore.html?tab=museum"],
    ["artist", "작가", "explore.html?tab=artist"],
    ["theme", "테마", "explore.html?tab=theme"],
    ["era", "시대", "explore.html?tab=era"],
    ["docent", "도슨트", "explore.html?tab=docent"],
  ];
  const TABBAR = [["home", "홈", "index.html", "home"], ["explore", "탐색", "explore.html?tab=museum", "search"], ["frame", "액자", null, null], ["mood", "무드", "index.html#moods", "music"], ["settings", "내 액자", "settings.html", "heart"]];
  function header(active, opts = {}) {
    const h = document.createElement("header");
    h.className = "la-header" + (opts.overlay ? " is-overlay" : "");
    h.innerHTML = `
      <a class="la-logo" href="${BASE}index.html" aria-label="Let's Art 홈"><img class="brand-sym" src="${BASE}assets/icons/favicon-64.png" alt="" width="22" height="22" decoding="async"><span>Let's Art</span></a>
      <nav class="la-nav" aria-label="주요 메뉴">${NAV.map(([k, label, href]) => `<a href="${href.startsWith("#") ? "#" : BASE + href}" ${href.startsWith("#") ? 'data-lauth="panel" title="내 활동·알림·설정"' : (k === active ? 'aria-current="page"' : "")}>${label}</a>`).join("")}</nav>
      <div class="spacer"></div>
      <form class="la-search" role="search" action="${BASE}explore.html">
        <input type="hidden" name="tab" value="search">
        ${icon("search")}<label class="sr-only" for="la-q">작품·작가 검색</label>
        <input id="la-q" name="q" type="search" placeholder="작품, 작가, 미술관" value="${esc(qs("q") || "")}">
      </form>
      <a class="m-search" href="${BASE}explore.html?tab=search" aria-label="검색">${icon("search")}</a>
      <a class="fbtn" href="${frameUrl({ list: opts.list })}"><i class="tri" aria-hidden="true"></i>액자모드</a>`;
    document.body.prepend(h);
    h.querySelector("#la-q").addEventListener("focus", warmSearch, { once: true }); // 검색창을 누르면 인덱스를 미리 받기
    const sf = h.querySelector(".la-search");
    if (sf) sf.addEventListener("submit", (e) => {
      const qi = sf.querySelector("#la-q");
      if (qi && !qi.value.trim()) { e.preventDefault(); whenMotion((m) => m.shake && m.shake(qi)); qi.focus(); }
    });
    /* LDS §32-7 당기면 늘어나기 — 주요 스크롤 화면은 맨 위에서 당겨 새로고침. 내용은 documentElement(고정 모달 기준 유지) */
    bindPull(document.documentElement, { content: document.documentElement, onRefresh: () => location.reload() });
    const onScroll = () => h.classList.toggle("is-scrolled", scrollY > (opts.overlay ? 60 : 4));
    addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    /* 이 화면은 머리말에 자체 검색(.la-search)과 하단 '내 액자' 탭이 있다.
       통합 계정 바가 검색·마이페이지를 또 그리면 같은 입구가 둘이 된다(2026-12-13). */
    document.documentElement.setAttribute("data-lets-nosearch", "");
    const tb = document.createElement("nav");
    tb.className = "la-tabbar";
    tb.setAttribute("aria-label", "하단 메뉴");
    const tabActive = active === "home" || active === "settings" || active === "taste" ? active : active ? "explore" : "";
    tb.innerHTML = TABBAR.map(([k, label, href, ic]) => k === "frame"
      ? `<a class="frame-tab" href="${frameUrl({ list: opts.list })}" aria-label="액자모드 시작"><i class="fr"><i class="tri"></i></i><span>액자</span></a>`
      : `<a href="${BASE}${href}" ${k === tabActive ? 'aria-current="page"' : ""}>${icon(ic)}<span>${label}</span></a>`).join("");
    document.body.appendChild(tb);
    // 계정 버튼은 통합 로그인 SDK 가 머리말에 붙인다 (머리말이 새로 그려질 때마다 다시)
    if (window.LetsAuth) setTimeout(() => window.LetsAuth.mount(h), 0);
    return h;
  }

  // 렛츠 패밀리: 관제 대시보드가 이 사이트의 data/observability/latest.json 을 읽어 상태를 표시한다
  const FAMILY = {
    showcase: "https://pyw31337.github.io/all/",
    people: "https://pyw31337.github.io/people/",
  };
  async function footer() {
    const f = document.createElement("footer");
    f.className = "la-footer";
    f.innerHTML = `<div class="wrap">
      <div class="ft">
        <div class="ft-brand">
          <a class="logo" href="${BASE}index.html">렛츠아트</a>
          <p class="ft-desc">세계 미술관의 공개 소장품과 사진을 거실 액자로 감상하는 멀티 윈도우 갤러리.</p>
          <p class="stats" id="ftStats"></p>
        </div>
        <div><h5>둘러보기</h5><ul><li><a href="${BASE}explore.html?tab=museum">미술관</a></li><li><a href="${BASE}explore.html?tab=artist">작가</a></li><li><a href="${BASE}explore.html?tab=theme">테마</a></li><li><a href="${BASE}explore.html?tab=era">시대</a></li><li><a href="${BASE}explore.html?tab=docent">도슨트</a></li><li><a href="${BASE}wallpapers.html">배경화면</a></li></ul></div>
        <div><h5>액자 · 감상</h5><ul><li><a href="${frameUrl()}">액자모드 시작</a></li><li><a href="${frameUrl({ list: "special:highlights", go: 1 })}">오늘의 추천 재생</a></li><li><a href="${BASE}settings.html">내 액자 · 음악</a></li><li><a href="${frameUrl({ list: "special:favorites" })}">즐겨찾기 재생</a></li><li><a href="${BASE}taste.html">내 취향</a></li></ul></div>
        <div><h5>컬렉션 · 안내</h5><ul><li><a href="${BASE}collection.html?type=theme&id=g-sculpture">조각 명작</a></li><li><a href="${BASE}collection.html?type=theme&id=korean">한국 미술</a></li><li><a href="${BASE}collection.html?type=era&id=impression">인상주의</a></li><li><a href="${BASE}glossary.html">미술 용어 사전</a></li><li><a href="${BASE}status.html">수집 · 운영 현황</a></li></ul></div>
      </div>
      <div class="legal"><span class="legal-src">출처 · 이용안내 <span class="la-info" tabindex="0" role="button" aria-label="이미지 출처 안내" data-tip="이미지 출처: 메트로폴리탄 미술관(CC0) · 클리블랜드 미술관(CC0) · 시카고 미술관(Public Domain) · 스미소니언 · 유로피아나 · e뮤지엄 · 위키미디어 공용 외. 작품별 출처와 이용조건은 상세 화면에 표시합니다.">${icon("info")}</span></span><span>© 렛츠아트 · Let's Art</span></div>
    </div>`;
    document.body.appendChild(f);
    stats().then((st) => {
      const el = f.querySelector("#ftStats");
      if (el && st) {
        el.innerHTML = `<span>작품 <b data-roll="${fmt(st.works)}">0</b></span><span>사진 <b data-roll="${fmt(st.photos)}">0</b></span><span>미술관 <b data-roll="${fmt(st.museums)}">0</b></span><span>작가 <b data-roll="${fmt(st.artists)}">0</b></span>`;
        rollNumbers(el);
      }
    }).catch(() => {});
  }


  /* (i) 정보 마크(.la-info): hover/focus-visible 외에 클릭·터치 토글도 지원. 바깥 클릭·Esc로 닫는다. */
  (function () {
    function closeAll(except) {
      var icons = document.querySelectorAll(".la-info.tip-open");
      for (var i = 0; i < icons.length; i++) { if (icons[i] !== except) icons[i].classList.remove("tip-open"); }
    }
    document.addEventListener("click", function (e) {
      var t = e.target && e.target.closest ? e.target.closest(".la-info[data-tip]") : null;
      if (t) { var wasOpen = t.classList.contains("tip-open"); closeAll(); if (!wasOpen) { t.classList.add("tip-open"); clampInfoTip(t); } return; }
      closeAll();
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { closeAll(); if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); }
    });
  })();

  function registerSW() {
    if ("serviceWorker" in navigator && location.protocol === "https:") {
      navigator.serviceWorker.register(BASE + "sw.js").catch(() => {});
    }
  }

  // ------------------------------------------------------------ 히어로 초점 맞추기
  // 넓은 히어로에 그림을 꽉 채울 때: 가로 그림은 정확히 가운데, 히어로보다 훨씬 세로로 긴 그림(인물화 등)은
  // ------------------------------------------------------------ 초점 크롭 (주인공 중심)
  // item.f = [cx, cy, x0, y0, x1, y1, k] (0~1, scripts/enrich/focal_points.py 가 이미지에서 실측)
  //   (cx, cy) 초점 · (x0..y1) 잘리면 안 되는 상자 · k: 0 중앙 · 1 얼굴 · 2 돌출 영역 · 3 수동 보정 · 4 머리 자리 추정
  // 초점 정보가 아직 없는 작품은 '안전 기본값'(세로 그림은 위쪽 머리 자리 보호, 나머지는 중앙)을 쓴다.
  function focalOf(item, ratio) {
    const f = item && item.f;
    if (Array.isArray(f) && f.length >= 6) return { cx: f[0], cy: f[1], x0: f[2], y0: f[3], x1: f[4], y1: f[5], k: f[6] == null ? 2 : f[6] };
    if (ratio && ratio < 0.85) return { cx: 0.5, cy: 0.3, x0: 0.25, y0: 0.06, x1: 0.75, y1: 0.42, k: -1 };
    return { cx: 0.5, cy: 0.5, x0: 0.5, y0: 0.5, x1: 0.5, y1: 0.5, k: 0 };
  }
  const parseF = (str) => (str ? String(str).split(",").map(Number) : null);
  /** 그림 위 초점 정보를 img 태그 속성으로 (LA.focus 가 읽는다) */
  const fattr = (item) => (item && Array.isArray(item.f) ? `data-f="${item.f.join(",")}"` : "");

  /**
   * 화면(W×H)에 그림(iw×ih)을 놓는 위치·배율을 계산한다.
   *  mode "cover"    : 화면을 가장자리까지 꽉 채우고(cover), 초점이 화면 안(얼굴은 위쪽 40% 지점)에 오도록 자른다.
   *  mode "cinematic": cover 와 같은 배율(항상 화면을 채움) + 초점을 고정점으로 천천히 확대.
   *                    보호 상자(얼굴)가 화면에 안 맞아도 배율을 낮춰 검은 띠를 만들지 않는다.
   *                    얼굴을 우선 영역에 두고, 상자가 더 크면 상자 가장자리만 자른다.
   *  mode "fixed"    : 배율은 cover 고정(object-fit: cover 썸네일), 위치만 초점 기준.
   * 반환: { s, w, h, left, top, covers, fx, fy, zmax } — fx/fy 는 img 안에서 초점의 px 위치(Ken Burns 기준점),
   *        zmax 는 보호 상자를 벗어나지 않고 더 확대할 수 있는 최대 배율.
   */
  function cropLayout(iw, ih, W, H, fc, mode, opt) {
    opt = opt || {};
    const hard = fc.k === 1 || fc.k === 3 || fc.k === 4 || fc.k === -1; // 얼굴·머리 자리·수동: 가능한 한 자르지 않는 상자
    const sc = Math.max(W / iw, H / ih); // 항상 cover — 배율을 낮추면 필라박스·레터박스(검은 띠)가 생긴다
    const s = sc;
    const w = iw * s, h = ih * s;
    const ax = opt.ax != null ? opt.ax : 0.5;
    const ay = opt.ay != null ? opt.ay : (fc.k === 1 || fc.k === 4 || fc.k === -1 ? 0.4 : fc.k === 3 ? 0.42 : 0.5); // 얼굴은 화면 위쪽 40% 지점(머리 위 여백)
    function place(len, view, c, b0, b1, a) {
      if (len <= view + 0.5) return (view - len) / 2;
      let p = view * a - c * len;                        // 초점을 기준점(a)에
      if ((b1 - b0) * len <= view) {                      // 보호 상자가 들어가면 반드시 전부 안에
        if (p + b0 * len < 0) p = -b0 * len;
        if (p + b1 * len > view) p = view - b1 * len;
      }
      // 상자가 화면보다 크면 초점을 기준점에 둔 채 상자 가장자리만 자른다 (배율을 낮춰 빈칸을 만들지 않음)
      return Math.min(0, Math.max(view - len, p));        // 그림 밖 빈칸 금지
    }
    const left = place(w, W, fc.cx, fc.x0, fc.x1, ax);
    const top = place(h, H, fc.cy, fc.y0, fc.y1, ay);
    const fx = fc.cx * w, fy = fc.cy * h;
    // Ken Burns: 초점을 고정점으로 z 배 확대할 때 보호 상자가 화면 밖으로 나가지 않는 최대 z
    let zmax = 1.14;
    if (hard) {
      const ex = [[fc.x0 * w, 0, W], [fc.x1 * w, 0, W]], ey = [[fc.y0 * h, 0, H], [fc.y1 * h, 0, H]];
      const lim = (o, fpos, e) => { // 화면 좌표 o + fpos + (e - fpos) * z 가 [0, view] 안
        const d = e[0] - fpos, base = o + fpos;
        if (Math.abs(d) < 1e-6) return Infinity;
        return d > 0 ? (e[2] - base) / d : (base - e[1]) / -d;
      };
      ex.forEach((e) => { zmax = Math.min(zmax, lim(left, fx, e)); });
      ey.forEach((e) => { zmax = Math.min(zmax, lim(top, fy, e)); });
      zmax = Math.max(1, zmax);
    }
    return { s, w, h, left, top, covers: w >= W - 1 && h >= H - 1, fx, fy, zmax };
  }

  // 썸네일·히어로 <img object-fit:cover> 를 초점 중심으로 맞춘다 (onload="LA.focus(this)")
  //  - data-f 가 있으면 실측 초점으로 정확한 object-position 계산 (박스가 넓든 좁든)
  //  - 없으면 안전 기본값. 아주 세로로 긴 그림이 넓은 히어로에 오면 흐린 배경 + 그림 전체(기존 동작)
  function focus(el) {
    if (!el || !el.naturalWidth || el.dataset.focused) return;
    el.dataset.focused = "1";
    const box = el.parentElement || el;
    const W = el.clientWidth || box.clientWidth || 16, H = el.clientHeight || box.clientHeight || 9;
    const iw = el.naturalWidth, ih = el.naturalHeight, r = iw / ih, boxR = W / H;
    const f = parseF(el.dataset.f);
    const fc = focalOf(f ? { f } : null, r);
    // 얼굴(1)·수동 보정(3) 초점이 있으면 그 상자를 중심으로 자른다 (전신 초상도 얼굴이 카드에 크게 보이게)
    const faceKnown = f && (fc.k === 1 || fc.k === 3);
    if (r < boxR * 0.5 && el.dataset.tall !== "crop" && !faceKnown) {
      // 아주 세로로 긴 그림(전신 인물화 등): 자르면 얼굴이 빠진다 → 흐린 확대 배경 + 그림 전체를 오른쪽에 세워서
      const bg = el.cloneNode();
      bg.removeAttribute("onload");
      bg.dataset.focused = "1";
      bg.className = (el.className || "") + " focus-bg";
      bg.style.objectPosition = `${(fc.cx * 100).toFixed(1)}% ${(fc.cy * 100).toFixed(1)}%`;
      el.parentElement.insertBefore(bg, el);
      el.classList.add("focus-tall");
      return;
    }
    const ax = el.dataset.ax ? Number(el.dataset.ax) : undefined;
    // object-fit: cover 는 항상 꽉 채우므로(배율 고정) 위치만 초점 기준으로 % 환산
    const L = cropLayout(iw, ih, W, H, fc, "fixed", { ax });
    const px = L.w - W > 1 ? (-L.left / (L.w - W)) * 100 : 50, py = L.h - H > 1 ? (-L.top / (L.h - H)) * 100 : 50;
    el.style.objectPosition = `${px.toFixed(1)}% ${py.toFixed(1)}%`;
    // 확대 애니메이션(Ken Burns)이 있는 곳은 초점을 고정점으로 → 주인공 쪽으로 다가간다
    el.style.transformOrigin = `${(((L.left + L.fx) / W) * 100).toFixed(1)}% ${(((L.top + L.fy) / H) * 100).toFixed(1)}%`;
  }

  // ------------------------------------------------------------ 공통 히어로 배경
  /** 히어로에 큰 그림을 건다. cands: [{i,t,a,im,r,f}] — 앞에서부터, 안 열리거나 흐려 보일 만큼 작으면 다음 그림으로 넘어간다.
   *  그림이 하나도 없으면 오늘의 명작에서 고른다: 히어로가 검은 빈칸으로 남지 않게 한다. */
  function heroImage(el, cands) {
    if (!el) return;
    const xs = (cands || []).filter((x) => x && x.im);
    if (!xs.length) return heroBackdrop(el);
    const credit = document.createElement("a");
    credit.className = "hero-credit";
    let best = null;                                    // 충분히 큰 그림이 없을 때 되돌아갈, 그중 가장 큰 것
    const put = (k, last) => {
      const x = xs[k];
      if (!x) { if (best && !last) put(best.k, true); else if (!best) heroBackdrop(el); return; }
      const im = new Image();
      im.referrerPolicy = "no-referrer"; im.decoding = "async"; im.alt = "";
      im.className = "bgimg";
      im.dataset.tall = "crop";                         // 히어로는 늘 꽉 채운다 (양옆이 빈 띠로 남지 않게)
      // 얼굴(1)·사람이 고친(3) 초점만 믿는다. 자동 추정(2)은 넓은 히어로에서 다리만 남기도 해서 조금 위쪽을 기본으로 쓴다
      im.setAttribute("data-f", (Array.isArray(x.f) && (x.f[6] === 1 || x.f[6] === 3) ? x.f : [0.5, 0.4, 0.5, 0.4, 0.5, 0.4, 0]).join(","));
      im.onerror = () => put(k + 1, last);
      im.onload = () => {
        if (!last && im.naturalWidth < Math.min(1400, el.clientWidth)) {
          if (!best || im.naturalWidth > best.w) best = { k, w: im.naturalWidth };
          put(k + 1); return;
        }
        im.onload = im.onerror = null;
        el.insertBefore(im, el.firstChild);
        focus(im);
        requestAnimationFrame(() => im.classList.add("on"));
        credit.href = workUrl(x.i); credit.textContent = [x.t, x.a].filter(Boolean).join(" · ");
        el.appendChild(credit);
      };
      im.src = sized(x.im, el.clientWidth, { h: el.clientHeight, r: x.r });
    };
    put(0);
  }
  /** 오늘의 명작 중 비율을 아는 가로 그림 (세로 인물화는 넓은 히어로에서 얼굴이 잘린다) */
  async function heroBackdrop(el) {
    try {
      const l = await list("special:highlights");
      const pool = l.items.filter((x) => x.im && x.r >= 1.25 && !/artic\.edu/.test(x.im));
      const from = Math.floor(Math.random() * pool.length);
      const xs = pool.slice(from).concat(pool.slice(0, from)).slice(0, 6);
      if (xs.length) heroImage(el, xs);
    } catch (e) { /* 배경 없이도 동작 */ }
  }

  // ------------------------------------------------------------ 큐레이션 (사람이 고른 묶음 — 숫자는 모두 실제 데이터에서 읽는다)
  // 무드 = 테마 목록 + 어울리는 음악. 시간대에 맞는 무드를 '지금의 무드'로 보여 준다 (날씨 데이터는 없어서 쓰지 않는다)
  const MOODS = [
    { id: "morning", time: "아침", from: 5, to: 11, name: "꽃 피는 아침", list: "theme:flowers", music: "bach_air", desc: "꽃과 정원, 맑은 빛의 그림", start: "met_436528", cover: "https://images.metmuseum.org/CRDImages/ep/web-large/DP346474.jpg" },
    { id: "afternoon", time: "오후", from: 11, to: 17, name: "느긋한 들판", list: "theme:landscape", music: "bossa_antigua", desc: "바람이 지나가는 풍경화", start: "met_436535", cover: "https://images.metmuseum.org/CRDImages/ep/web-large/DP-42549-001.jpg" },
    { id: "evening", time: "저녁", from: 17, to: 21, name: "물가의 저녁", list: "theme:sea", music: "chopin_nocturne", desc: "바다와 강, 물에 비친 빛", start: "met_436005", cover: "https://images.metmuseum.org/CRDImages/ep/web-large/DT1973.jpg" },
    { id: "night", time: "밤", from: 21, to: 5, name: "잠들기 전 별빛", list: "theme:night", music: "clair_de_lune", desc: "밤과 별, 고요한 화면", start: "art_starry_night", cover: R2_FEATURED.replace("/thumbs/", "/") + "art_starry_night.webp" },
  ];
  function moodNow(d) {
    const h = (d || new Date()).getHours();
    return MOODS.find((m) => (m.from < m.to ? h >= m.from && h < m.to : h >= m.from || h < m.to)) || MOODS[0];
  }
  // 배경음악 곡의 실제 주소 — R2 같은 절대주소는 그대로, 저장소 안 상대경로는 BASE 를 붙인다
  const musicSrc = (t) => (t && /^https?:/i.test(t.src || "") ? t.src : BASE + ((t && t.src) || ""));
  const musicById = (id) => BUILTIN_MUSIC.find((m) => m.id === id);
  const musicShort = (id) => { const m = musicById(id); return m ? m.title.replace(/\s*\(.*\)\s*$/, "") : ""; };
// 사조·시대 카테고리 (순서대로). 작가별 분류는 빌드 때 전체 작가를 대상으로
  // scripts/lib/movement.py 가 정해 data/v2/artist_movements.json (작가 id → 카테고리 id)
  // 으로 내보낸다. 모든 작가가 정확히 한 카테고리에 들어가므로 합계가 전체 작가 수와 같다.
  const MOVEMENTS = [
    { id: "medieval", name: "고대·중세" },
    { id: "renaissance", name: "르네상스" },
    { id: "baroque", name: "바로크" },
    { id: "joseon", name: "조선" },
    { id: "asia-traditional", name: "아시아 전통" },
    { id: "rococo", name: "로코코·신고전" },
    { id: "romantic", name: "낭만·사실" },
    { id: "impression", name: "인상주의" },
    { id: "post", name: "후기 인상주의" },
    { id: "fin", name: "세기말" },
    { id: "late19", name: "19세기 후반" },
    { id: "korean-modern", name: "한국 근현대" },
    { id: "asia-modern", name: "아시아 근현대" },
    { id: "modern", name: "20세기·현대" },
    { id: "unknown", name: "시대 미상" },
  ];
  // 테마 탭의 그룹 (순서대로). 데이터에 facets.theme_groups [{id,name,desc}] 가 있으면 그 이름·설명·순서가 먼저.
  const THEME_GROUP_DEFAULTS = [
    { id: "season", name: "계절" },
    { id: "weather", name: "날씨" },
    { id: "holiday", name: "기념일 · 명절" },
    { id: "mood", name: "분위기" },
    { id: "subject", name: "소재" },
    { id: "object", name: "오브제" },
    { id: "daily", name: "일상" },
    { id: "culture", name: "문화권" },
    { id: "genre", name: "장르" },
    { id: "modern", name: "현대미술" },
    { id: "photo", name: "풍경", desc: "명화와 따로 모은 세계의 풍경·도시·밤하늘 사진", photo: true },
    { id: "wallpaper", name: "배경화면", desc: "", photo: true, wallpaper: true },
  ];
  function themeGroups(f) {
    const given = (f && f.theme_groups) || [];
    const out = [], seen = new Set();
    const add = (g) => { if (!g || !g.id || seen.has(g.id)) return; seen.add(g.id); const d = THEME_GROUP_DEFAULTS.find((x) => x.id === g.id) || {}; out.push(Object.assign({}, d, g, { photo: g.photo != null ? g.photo : d.photo || /photo/.test(g.id), wallpaper: g.wallpaper != null ? g.wallpaper : !!d.wallpaper })); };
    given.forEach(add);
    THEME_GROUP_DEFAULTS.forEach(add);
    ((f && f.themes) || []).forEach((t) => add({ id: t.group, name: t.group_name || t.group }));
    return out;
  }
  const THEME_GROUPS = { season: "계절", subject: "소재", culture: "문화와 분위기", mood: "문화와 분위기", photo: "풍경 · 사진", wallpaper: "배경화면" };
  /** 오늘 어울리는 테마: ① 명절·기념일 기간 → ② 지금 날씨(Open-Meteo, 키 불필요; 위치는 opts.lat/lon, 없으면 서울) → ③ 계절.
   *  반환 { theme, label, reason: "holiday"|"weather"|"season" } — 30분 동안 이 브라우저에 기억 */
  async function todayTheme(opts = {}) {
    const key = "la-today-theme";
    try { const c = JSON.parse(sessionStorage.getItem(key) || "null"); if (c && Date.now() - c.at < 30 * 60 * 1000 && !opts.lat) return c.v; } catch (e) { /* 무시 */ }
    let v = null;
    try {
      const cal = await get("calendar.json");
      const today = new Date().toLocaleDateString("sv-SE"); // YYYY-MM-DD (현지)
      const h = (cal.holidays || []).find((x) => x.from <= today && today <= x.to);
      if (h) v = { theme: h.theme, label: h.label, reason: "holiday" };
      if (!v && cal.open_meteo) {
        const p = cal.default_place || { lat: 37.5665, lon: 126.978, name: "서울" };
        const url = cal.open_meteo.replace("{lat}", opts.lat ?? p.lat).replace("{lon}", opts.lon ?? p.lon);
        const r = await fetch(url).then((x) => x.json());
        const code = r && r.current ? r.current.weather_code : null;
        const w = (cal.weather || []).find((x) => x.codes.includes(code));
        if (w) v = { theme: w.theme, label: w.label, reason: "weather", place: opts.lat ? "" : p.name };
      }
    } catch (e) { /* 날씨를 못 받으면 계절로 */ }
    if (!v) v = { theme: seasonNow(), label: "", reason: "season" };
    try { sessionStorage.setItem(key, JSON.stringify({ at: Date.now(), v })); } catch (e) { /* 무시 */ }
    return v;
  }
  /** CC BY·BY-SA 이미지의 표시 의무(라이선스 + 저작자) → { text, url } · CC0/퍼블릭 도메인은 null */
  function ccCredit(d) {
    if (!d) return null;
    if (Array.isArray(d.credit_links) && d.credit_links.length) { // Unsplash: Photo by <사진가> on Unsplash
      const a1 = d.credit_links[0];
      return { text: `Photo by ${a1.t} on Unsplash`, url: "", lic: "", links: d.credit_links };
    }
    let lic = String(d.license || (d.kind === "photo" ? d.rights : "") || "");
    lic = lic.replace(/^KOGL Type (\d)$/i, "공공누리 제$1유형");
    if (!/^(CC BY|공공누리)/i.test(lic)) return null;
    let text = d.kind === "photo" && d.credit ? String(d.credit) : `이미지 ${lic}${d.credit ? " · " + d.credit : ""}`;
    if (!text.includes(lic)) text += " · " + lic;
    return { text, url: d.license_url || "", lic };
  }
  function seasonNow(d) { const m = (d || new Date()).getMonth() + 1; return m === 12 ? "christmas" : m <= 2 ? "winter" : m <= 5 ? "spring" : m <= 8 ? "summer" : "autumn"; }
  const fmtDur = (sec) => { sec = Math.max(0, Math.round(sec || 0)); return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`; };
  // 날짜로 정해지는 '오늘의' 선택 (같은 날에는 누구에게나 같은 작품)
  const dayPick = (arr, salt) => (arr && arr.length ? arr[crc32(new Date().toLocaleDateString("ko-KR") + (salt || "")) % arr.length] : null);

  /* ------------------------------------------------------------ LDS v5.9 §32 마이크로인터랙션
     애니메이션 CSS/JS 는 서비스에 복제하지 않고 공용 SDK(window.LDSMotion)만 부른다.
     lets-auth.js 가 sdk/lds-common.css(§32 CSS)+sdk/lds-motion.js 를 비동기로 싣므로
     로드 전 호출은 whenMotion 이 50ms 간격으로 잠깐 재시도해 이어서 실행한다. */
  const motion = () => window.LDSMotion || window.LdsMotion || null;
  const motionWaiters = [];
  let motionTimer = 0;
  function whenMotion(fn) {
    if (typeof fn !== "function") return;
    const m = motion();
    if (m) { try { fn(m); } catch (e) { /* SDK 오류는 화면 동작을 막지 않는다 */ } return; }
    motionWaiters.push(fn);
    if (motionTimer) return;
    let tries = 0;
    motionTimer = setInterval(() => {
      const mm = motion();
      if (mm || ++tries > 100) {
        clearInterval(motionTimer); motionTimer = 0;
        if (!mm) return;
        motionWaiters.splice(0).forEach((f) => { try { f(mm); } catch (e) { /* noop */ } });
      }
    }, 50);
  }
  /* 32-2 그 자리에서 펼치기 — 카드·버튼의 자리에서 상세 시트·패널이 이어서 펼쳐진다 */
  function motionOpen(src, fn, target) {
    const m = motion();
    if (m && m.expandInPlace && src && src.getBoundingClientRect && !m.reducedMotion) {
      try { return m.expandInPlace(src, fn, { target }); } catch (e) { /* 실패 시 바로 연다 */ }
    }
    return Promise.resolve().then(fn);
  }
  /* 32-5 숫자 굴리기 — data-roll="1,234" 자리의 숫자를 0 에서 목표 값까지 굴린다 */
  function rollNumbers(root) {
    root = root || document;
    const els = root.querySelectorAll ? root.querySelectorAll("[data-roll]") : [root];
    [].forEach.call(els, (el) => {
      if (!el || el.__ldsRolled) return;
      const raw = el.getAttribute("data-roll");
      if (raw == null || raw === "") return;
      el.__ldsRolled = true;
      const tgt = String(raw).trim();
      const n = Number(tgt.replace(/,/g, ""));
      const apply = (m) => {
        if (!m || m.reducedMotion || !m.rollNumber) { el.textContent = tgt; return; }
        el.textContent = "0";
        if (isFinite(n) && /^[0-9,.]+$/.test(tgt)) {
          const dec = (tgt.split(".")[1] || "").length;
          m.rollNumber(el, n, { group: tgt.indexOf(",") >= 0, decimals: dec });
        } else m.rollNumber(el, tgt);
      };
      if (motion()) apply(motion());
      else {
        whenMotion(apply);
        setTimeout(() => { if (!motion()) el.textContent = tgt; }, 1500); /* SDK 미로드 시 최종값 보장 */
      }
    });
  }
  /* 32-6 뼈대 먼저 보이기 — 공용 .lds-skeleton 그룹 마크업 */
  const skel = (rows = 3) => `<div class="lds-skeleton-group" aria-busy="true" aria-label="불러오는 중">`
    + `<span class="lds-skeleton lds-skeleton--title" aria-hidden="true"></span>`
    + Array.from({ length: rows }, () => `<span class="lds-skeleton lds-skeleton--text" aria-hidden="true"></span>`).join("")
    + `</div>`;
  /* 32-7 당기면 늘어나기 — SDK 로드 전이면 로드 후 이어서 바인딩 */
  function bindPull(el, opts) {
    if (!el) return;
    whenMotion((m) => {
      if (!m.bindPull || el.__ldsPullBound) return;
      const o = Object.assign({ threshold: 64 }, opts || {});
      if (!o.content) o.content = document.documentElement;
      m.bindPull(el, o);
    });
  }
  /* 32-1 하트 터뜨리기 — 통합 로그인 좋아요 버튼(.la-like/[data-lets-like])은
     lets-auth 가 캡처 단계에서 전파를 멈추므로 캡처 단계에서 먼저 터뜨린다. */
  document.addEventListener("click", (e) => {
    const btn = e.target && e.target.closest ? e.target.closest("[data-lets-like], [data-lets-save]") : null;
    if (!btn || btn.getAttribute("aria-pressed") === "true") return;
    if (window.LetsAuth && !window.LetsAuth.token) return;
    whenMotion((m) => { if (m.heartBurst) m.heartBurst(btn, { size: 60 }); });
  }, true);


  // ------------------------------------------------------------ 모바일 1줄 필터 + 백드롭 바텀시트 선택기
  let _sheetBg = null, _sheetActiveTrigger = null, _sheetKeyFn = null, _sheetBack = null;
  function closeFilterSheet() {
    if (!_sheetBg) return;
    _sheetBg.classList.remove("is-open");
    document.documentElement.classList.remove("la-sheet-open");
    if (_sheetActiveTrigger) {
      _sheetActiveTrigger.setAttribute("aria-expanded", "false");
      _sheetActiveTrigger = null;
    }
    if (_sheetKeyFn) { document.removeEventListener("keydown", _sheetKeyFn); _sheetKeyFn = null; }
    if (_sheetBack && _sheetBack.isConnected) _sheetBack.focus({ preventScroll: true });   // 닫으면 눌렀던 버튼으로 돌아간다
    _sheetBack = null;
    const bg = _sheetBg;
    setTimeout(() => { if (!bg.classList.contains("is-open")) bg.hidden = true; }, 220);
  }
  function openFilterSheet(opts) {
    const { title = "선택", options = [], value = "", grid = false, onSelect, trigger } = opts || {};
    if (!_sheetBg) {
      _sheetBg = document.createElement("div");
      _sheetBg.className = "m-sheet-backdrop";
      _sheetBg.setAttribute("role", "dialog");
      _sheetBg.setAttribute("aria-modal", "true");
      _sheetBg.hidden = true;
      _sheetBg.innerHTML = `<div class="m-sheet" role="document">
        <div class="m-sheet-handle" aria-hidden="true"></div>
        <div class="m-sheet-hd"><h3 class="m-sheet-title"></h3><button type="button" class="m-sheet-close" aria-label="닫기"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6L6 18M6 6l12 12"/></svg></button></div>
        <div class="m-sheet-body"><div class="m-sheet-opts"></div></div>
      </div>`;
      _sheetBg.addEventListener("click", (e) => {
        if (e.target === _sheetBg || e.target.closest(".m-sheet-close")) closeFilterSheet();
      });
      document.body.appendChild(_sheetBg);
    }
    _sheetBg.querySelector(".m-sheet-title").textContent = title;
    _sheetBg.setAttribute("aria-label", title);
    const boxEl = _sheetBg.querySelector(".m-sheet-opts");
    boxEl.className = "m-sheet-opts" + (grid === "initials" ? " is-grid-ini" : grid ? " is-grid" : "");
    const norm = options.map((o) => typeof o === "string" ? { value: o, label: o } : o);
    boxEl.innerHTML = norm.map((o, idx) => {
      const sel = String(o.value) === String(value);
      const isWide = grid === "initials" && idx === 0;
      return `<button type="button" class="m-sheet-opt${isWide ? " is-wide" : ""}" data-idx="${idx}" aria-pressed="${sel}"><span>${esc(o.label)}</span>${o.sub ? `<small>${esc(o.sub)}</small>` : ""}${sel && grid !== "initials" ? '<svg class="m-sheet-chk" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 13l4 4L19 7"/></svg>' : ""}</button>`;
    }).join("");
    boxEl.onclick = (e) => {
      const b = e.target.closest(".m-sheet-opt");
      if (!b) return;
      const chosen = norm[+b.dataset.idx];
      closeFilterSheet();
      if (chosen && typeof onSelect === "function") onSelect(chosen);
    };
    if (_sheetActiveTrigger && _sheetActiveTrigger !== trigger) _sheetActiveTrigger.setAttribute("aria-expanded", "false");
    _sheetActiveTrigger = trigger || null;
    if (_sheetActiveTrigger) _sheetActiveTrigger.setAttribute("aria-expanded", "true");
    _sheetBg.hidden = false;
    document.documentElement.classList.add("la-sheet-open");
    requestAnimationFrame(() => _sheetBg.classList.add("is-open"));
    _sheetBack = trigger || document.activeElement;
    const cur = boxEl.querySelector('[aria-pressed="true"]') || boxEl.querySelector(".m-sheet-opt");
    if (cur) cur.focus({ preventScroll: true });   // 키보드·화면낭독기가 시트 안에서 시작하게
    if (_sheetKeyFn) document.removeEventListener("keydown", _sheetKeyFn);
    _sheetKeyFn = (e) => {
      if (e.key === "Escape") return closeFilterSheet();
      if (e.key !== "Tab") return;
      const f = [..._sheetBg.querySelectorAll("button")];   // 시트가 열려 있는 동안 뒤 화면으로 넘어가지 않게
      const edge = e.shiftKey ? f[0] : f[f.length - 1];
      if (document.activeElement === edge) { e.preventDefault(); (e.shiftKey ? f[f.length - 1] : f[0]).focus(); }
    };
    document.addEventListener("keydown", _sheetKeyFn);
  }
  function makeMobileFilter(cfg) {
    let curVal = cfg.value != null ? String(cfg.value) : "";
    let opts = (cfg.options || []).map((o) => typeof o === "string" ? { value: o, label: o } : o);
    const defaultVal = cfg.defaultValue != null ? String(cfg.defaultValue) : "";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "m-filter-btn" + (cfg.className ? " " + cfg.className : "");
    if (cfg.id) btn.id = cfg.id;
    btn.setAttribute("aria-haspopup", "dialog");
    btn.setAttribute("aria-expanded", "false");
    btn.setAttribute("aria-label", cfg.title || cfg.defaultLabel || "필터");
    btn.innerHTML = `<span class="m-f-val"></span><svg class="m-f-chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>`;
    const valEl = btn.querySelector(".m-f-val");
    const sync = (customLabel) => {
      const hit = opts.find((o) => String(o.value) === curVal);
      const isDefault = curVal === defaultVal;
      valEl.textContent = customLabel || (isDefault ? (cfg.defaultLabel || (hit ? hit.label : "")) : (hit ? (hit.short || hit.label) : curVal));
      btn.classList.toggle("is-active", !isDefault);
    };
    sync();
    btn.addEventListener("click", () => {
      openFilterSheet({
        title: cfg.title || cfg.defaultLabel || "선택",
        options: opts,
        value: curVal,
        grid: cfg.grid || false,
        trigger: btn,
        onSelect: (chosen) => {
          curVal = String(chosen.value);
          sync();
          if (typeof cfg.onChange === "function") cfg.onChange(curVal, chosen);
        }
      });
    });
    return {
      el: btn,
      setValue(v, customLabel) { curVal = v != null ? String(v) : ""; sync(customLabel); },
      setOptions(next) { opts = (next || []).map((o) => typeof o === "string" ? { value: o, label: o } : o); sync(); }
    };
  }

  window.LA = { errorBox, BASE, heroImage, heroBackdrop, sized, imgFail, resolveSrc, focus, focalOf, cropLayout, fattr, icon, esc, qs, fmt, store, manifest, get, facets, facetsCore, facetsArtists, facetsArtistsTop, stats, list, listShard, work, search, warmSearch, saveOffline, OFFLINE_MAX, frameUrl, workUrl, collectionUrl, img, header, footer, registerSW,
                searchTopics, searchList, matchConcepts, todayTheme, GENRE_NAMES, ccCredit,
                prefs, localMusic, musicQueue, BUILTIN_MUSIC,
                MOODS, moodNow, musicById, musicShort, musicSrc, MOVEMENTS, THEME_GROUPS, themeGroups, seasonNow, fmtDur, dayPick, crc32,
                motion, whenMotion, motionOpen, rollNumbers, bindPull, skel, openFilterSheet, closeFilterSheet, makeMobileFilter };
})();

/* ==========================================================================
   art — 320px P1/P2 수정 준비 (JS FRAGMENT — 전체 파일이 아님)
   ⚠ 원본 core.js 전체가 아닙니다. 아래 함수는 현재 main 대조
   (2026-12-11 18:19 KST, main 7a20c90c12a0)를 근거로 만든 것입니다.
   PR 적용 시 원본의 (i) 툴팁 열림 처리 부분(core.js L871-886 IIFE)에
   아래 함수를 삽입하고, 툴팁을 열 때 호출하세요.
   기존 동작(hover·focus-visible·클릭/터치 토글 .tip-open, 바깥 클릭·Esc 닫기)은
   그대로 유지합니다. 설명 문구는 인라인에 두지 않고 (i) 뒤에 숨기는 규칙 유지.

   ※ 재대조 — 구판 전면 교체 사유: 툴팁은 별도 요소가 아니라
   .la-info::after이다(app.css L459-460). ::after는 JS에서 직접 재지·
   이동할 수 없어, 구판의 clampInfoTip(trigger, tip) — tip 요소의
   getBoundingClientRect·style.transform을 쓰는 방식 — 은 동작하지 않는다.
   대신 JS는 ::after의 실측 폭(getComputedStyle(trigger, '::after').width)으로
   필요한 이동량 dx를 계산해 트리거에 CSS 변수 --tip-dx로 심고,
   위/아래 뒤집기는 .tip-below 클래스로 토글한다. 실제 위치는
   app.css fragment의 ::after 규칙이 var(--tip-dx)를 읽어 적용한다.
   ========================================================================== */

/* A-P1-2 [P1] 푸터 (i) 툴팁 좌측 잘림 — 뷰포트 기준 위치 클램프 + 위/아래 뒤집기
   근거: 마커 중심 x≈24px, 툴팁 폭 최대 250px 중앙 정렬 → 왼쪽 약 100px 잘림
   (app.css L459-460, core.js L861 .legal 행 맨 왼쪽 마커).
   수정 후 계산(320px): 툴팁 폭 250px, 여유 8px → 허용 중심 범위 133~187px.
   마커 중심 24px이면 dx = +109px으로 툴팁 left를 8px에 맞춥니다.
   위쪽 공간이 부족하면 아래로 뒤집습니다 (.tip-below, app.css fragment 참조). */
function clampInfoTip(trigger) {
  if (!trigger) return;
  // ::after는 요소가 아니라 의사 요소라 getComputedStyle로 실측합니다.
  // visibility:hidden 상태에서도 레이아웃 박스는 있어 폭을 잴 수 있습니다.
  var cs = window.getComputedStyle(trigger, '::after');
  var tipW = parseFloat(cs.width) || 0;
  if (!tipW) return;
  var r = trigger.getBoundingClientRect();
  var margin = 8;
  var vw = window.innerWidth || document.documentElement.clientWidth;
  // 툴팁은 left:50% + translateX(-50%) 기준이므로, 중심을 이동시켜 클램프합니다.
  var center = r.left + r.width / 2;
  var half = tipW / 2;
  var minCenter = margin + half;
  var maxCenter = vw - margin - half;
  var clampedCenter = Math.max(minCenter, Math.min(maxCenter, center));
  var dx = clampedCenter - center;
  trigger.style.setProperty('--tip-dx', dx + 'px');
  // 위쪽 공간이 부족하면 아래로 뒤집습니다.
  var tipH = parseFloat(cs.height) || 0;
  if (r.top < tipH + 12) trigger.classList.add('tip-below');
  else trigger.classList.remove('tip-below');
}

/* 연결 방법 (적용 방식 — 웹 편집기 말미 추가):
   - 클릭 토글: 원본 (i) IIFE의 토글 행을
     if (!wasOpen) { t.classList.add("tip-open"); clampInfoTip(t); }
     로 교체했다. 이 함수는 파일 말미 전역에 두었으므로, IIFE 안에서
     호출 시점에 전역 스코프에서 찾을 수 있다.
   - hover/focus-visible으로 열리는 경우도 같은 클램프가 필요하므로, 아래
     리스너를 파일 말미에 둔다 (원본 IIFE 안과 동일하게 동작한다):
       mouseover / focusin 시 .la-info[data-tip]에 clampInfoTip(t) 호출.
   - 푸터 .legal 마커는 app.css fragment의 왼쪽 정렬 안전망이 우선하므로,
     JS 클램프가 없어도 좌측 잘림은 막힌다. */
document.addEventListener('mouseover', function (e) {
  var t = e.target && e.target.closest ? e.target.closest('.la-info[data-tip]') : null;
  if (t) clampInfoTip(t);
});
document.addEventListener('focusin', function (e) {
  var t = e.target && e.target.closest ? e.target.closest('.la-info[data-tip]') : null;
  if (t) clampInfoTip(t);
});

/* 렛츠피플 인물 링크 — 작가 등 인물 이름을 상세/검색으로 연결 (없으면 무링크) */
(function mountPeopleLink() {
  if (document.querySelector('script[data-people-link]')) return;
  var core = document.querySelector('script[src*="assets/app/core.js"]');
  var s = document.createElement('script');
  s.src = core ? core.src.replace(/core\.js.*$/, 'people-link.js?v=20261231c')
               : 'assets/app/people-link.js?v=20261231c';
  s.defer = true;
  s.setAttribute('data-people-link', '');
  document.head.appendChild(s);
})();
