"""렛츠아트 디자인시스템 이행 변환 (2026-12-12).

저장소 루트에서 실행하면 변환한다.
순서: 진입 HTML 토큰 링크·캐시버스터 → 생성기 템플릿 → app.css 루트 매핑 →
CSS 리터럴 치환 → 인라인 style 블록 → core.js 캐시버스터.
각 치환은 횟수를 assert로 검증하고, 마지막에 치환 횟수를 출력한다.
"""
import collections
import pathlib
import re

E = pathlib.Path('.')
counts = collections.Counter()

TOKENS_LINK = '<link rel="stylesheet" href="https://pyw31337.github.io/lets/sdk/lds-tokens.css?v=1.0.0">'
BASE_LINK = '<link rel="stylesheet" href="https://pyw31337.github.io/lets/sdk/lds-base.css?v=1.0.0">'


def exact(path, pairs, label):
    s = path.read_text()
    for old, new, want in pairs:
        got = s.count(old)
        assert got == want, f'{path}: {old!r} count {got} != {want}'
        s = s.replace(old, new)
        counts[label] += got
    path.write_text(s)


HTML_PAGES = {
    'index.html': [('assets/app/home.css?v=20261212a', 'assets/app/home.css?v=20261212b')],
    'collection.html': [('assets/app/pages.css"', 'assets/app/pages.css?v=20261212a"')],
    'explore.html': [('assets/app/pages.css"', 'assets/app/pages.css?v=20261212a"')],
    'frame.html': [('assets/app/frame.css"', 'assets/app/frame.css?v=20261212a"')],
    'glossary.html': [('assets/app/pages.css"', 'assets/app/pages.css?v=20261212a"')],
    'settings.html': [('assets/app/pages.css"', 'assets/app/pages.css?v=20261212a"')],
    'taste.html': [('assets/app/taste.css"', 'assets/app/taste.css?v=20261212a"')],
}
for name, bumps in HTML_PAGES.items():
    p = E / name
    s = p.read_text()
    old = '<link rel="stylesheet" href="assets/app/app.css">'
    assert s.count(old) == 1, name
    s = s.replace(old, TOKENS_LINK + '\n  ' + BASE_LINK + '\n  '
                  '<link rel="stylesheet" href="assets/app/app.css?v=20261212a">')
    counts['html token links'] += 1
    for old, new in bumps:
        assert s.count(old) == 1, (name, old)
        s = s.replace(old, new)
        counts['html cachebuster'] += 1
    p.write_text(s)

exact(E / 'scripts/render_pages.py', [
    ('<link rel="stylesheet" href="../assets/app/app.css">'
     '<link rel="stylesheet" href="../assets/app/work.css">',
     TOKENS_LINK + BASE_LINK +
     '<link rel="stylesheet" href="../assets/app/app.css?v=20261212a">'
     '<link rel="stylesheet" href="../assets/app/work.css?v=20261212a">', 1),
], 'generator template')

FS = {'12': 'fs-caption, 12', '12.5': 'fs-caption, 12',
      '13': 'fs-sm, 13', '13.5': 'fs-sm, 13',
      '14': 'fs-body, 15', '15': 'fs-body, 15', '15.5': 'fs-body, 15',
      '16': 'fs-lg, 17', '17': 'fs-lg, 17', '18': 'fs-lg, 17',
      '19': 'fs-h3, 20', '20': 'fs-h3, 20', '21': 'fs-h3, 20',
      '22': 'fs-h2, 24', '24': 'fs-h2, 24', '25': 'fs-h2, 24', '26': 'fs-h2, 24',
      '28': 'fs-h1, 32', '34': 'fs-h1, 32', '36': 'fs-h1, 32'}
SP = {'4': 'sp-1, 4', '5': 'sp-1, 4',
      '6': 'sp-2, 8', '7': 'sp-2, 8', '8': 'sp-2, 8', '9': 'sp-2, 8',
      '10': 'sp-3, 12', '11': 'sp-3, 12', '12': 'sp-3, 12', '13': 'sp-3, 12',
      '14': 'sp-4, 16', '15': 'sp-4, 16', '16': 'sp-4, 16', '17': 'sp-4, 16',
      '18': 'sp-5, 20', '20': 'sp-5, 20',
      '22': 'sp-6, 24', '24': 'sp-6, 24', '26': 'sp-6, 24', '28': 'sp-6, 24',
      '30': 'sp-8, 32', '32': 'sp-8, 32', '34': 'sp-8, 32', '36': 'sp-8, 32',
      '38': 'sp-10, 40', '40': 'sp-10, 40',
      '44': 'sp-12, 48', '46': 'sp-12, 48', '48': 'sp-12, 48', '52': 'sp-12, 48',
      '56': 'sp-16, 64', '60': 'sp-16, 64', '64': 'sp-16, 64',
      '72': 'sp-16, 64', '80': 'sp-16, 64'}
RADIUS = {'4': 'r-sm, 6', '6': 'r-sm, 6',
          '7': 'r-md, 10', '8': 'r-md, 10', '10': 'r-md, 10',
          '12': 'r-lg, 16', '14': 'r-lg, 16', '16': 'r-lg, 16',
          '18': 'r-xl, 24', '20': 'r-xl, 24', '22': 'r-xl, 24', '28': 'r-xl, 24',
          '99': 'r-full, 999', '999': 'r-full, 999'}


def tok(spec):
    name, val = spec.split(', ')
    return f'var(--lds-{name}, {val}px)'


def decl_sub(s, props, mapping, label):
    def repl(m):
        if 'clamp(' in m.group(2) or 'var(' in m.group(2) or 'calc(' in m.group(2):
            return m.group(0)

        def one(mm):
            v = mm.group(1)
            if v in mapping:
                counts[f'{label} {v}'] += 1
                return tok(mapping[v])
            return mm.group(0)
        return m.group(1) + re.sub(r'(?<![0-9.\-])([0-9]+(?:\.[0-9]+)?)px\b', one, m.group(2))
    return re.sub(r'((?:' + props + r')\s*:\s*)([^;}]+)', repl, s)


def literal_rules(s):
    s = decl_sub(s, r'font-size', FS, 'font-size')
    s = decl_sub(s, r'(?:margin|padding)(?:-[a-z]+)?|gap|row-gap|column-gap', SP, 'spacing')
    s = decl_sub(s, r'border-radius', RADIUS, 'radius')
    s, n = re.subn(r'(font-weight\s*:\s*)300\b', r'\g<1>400', s)
    counts['font-weight 300'] += n
    s, n = re.subn(r'(min-height\s*:\s*)44px\b', r'\g<1>var(--lds-hit, 44px)', s)
    counts['min-height 44'] += n
    return s


CLAMPS = [
    ('font-size: clamp(40px, 4.45vw, 66px)', 'font-size: clamp(32px, 4.45vw, 48px)', 1),
    ('font-size: clamp(34px, 4.6vw, 58px)', 'font-size: clamp(32px, 4.6vw, 48px)', 2),
    ('font-size: clamp(32px, 4.2vw, 52px)', 'font-size: clamp(32px, 4.2vw, 48px)', 1),
    ('font-size: clamp(30px, 4vw, 46px)', 'font-size: clamp(32px, 4vw, 48px)', 1),
    ('font-size: clamp(30px, 4.2vw, 46px)', 'font-size: clamp(32px, 4.2vw, 48px)', 1),
    ('font-size: clamp(30px, 3.2vw, 44px)', 'font-size: clamp(32px, 3.2vw, 48px)', 1),
    ('font-size: clamp(30px, 3.2vw, 46px)', 'font-size: clamp(32px, 3.2vw, 48px)', 1),
    ('font-size: clamp(24px, 2.4vw, 30px)', 'font-size: clamp(24px, 2.4vw, 32px)', 1),
    ('font-size: clamp(26px, 3vw, 36px)', 'font-size: clamp(24px, 3vw, 32px)', 1),
    ('font-size: clamp(24px, 3.4vw, 36px)', 'font-size: clamp(24px, 3.4vw, 32px)', 1),
    ('font-size: clamp(22px, 2.6vw, 28px)', 'font-size: clamp(20px, 2.6vw, 24px)', 1),
    ('font-size: clamp(22px, 2.8vw, 30px)', 'font-size: clamp(20px, 2.8vw, 24px)', 1),
    ('font-size: clamp(20px, 2.2vw, 26px)', 'font-size: clamp(20px, 2.2vw, 24px)', 1),
]

p = E / 'assets/app/app.css'
exact(p, [
    ('--lds-canvas-1: #FFFFFF;',
     '--lds-canvas-1: #FFFFFF;\n'
     '  /* 디자인시스템 이행: 액센트 배리에이션(딥 틸)만 토큰으로 덮어쓴다.\n'
     '     종이색·잉크·선 색은 밝은 바탕 전용이라 리터럴로 유지한다\n'
     '     (다크에서 뒤집히는 토큰에 매핑하면 종이 바탕과 충돌). */\n'
     '  --lds-accent: #2F5E5F; --lds-accent-deep: #244A4B;\n'
     '  --lds-accent-soft: #DDEBEA; --lds-focus: #2F5E5F;\n'
     '  /* lets-extras/work.css가 쓰던 미정의 이름 별칭 */\n'
     '  --rule: var(--line); --rule-2: var(--line-2); --serif: var(--font-serif);\n'
     '  --paper-3: var(--card); --ink2: var(--ink-2);', 1),
    ('--font-sans: "Pretendard Variable", Pretendard, -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Noto Sans KR", sans-serif;',
     '--font-sans: var(--lds-font-sans, "Pretendard Variable", Pretendard, sans-serif);', 1),
    ('--font-serif: "Noto Serif KR", "Nanum Myeongjo", "AppleMyungjo", Georgia, serif;',
     '--font-serif: var(--lds-font-serif, "Noto Serif KR", serif);', 1),
    ('--r-xl: 24px; --r-lg: 20px; --r-md: 16px; --r-sm: 10px;',
     '--r-xl: var(--lds-r-xl, 24px); --r-lg: var(--lds-r-xl, 24px);\n'
     '  --r-md: var(--lds-r-lg, 16px); --r-sm: var(--lds-r-md, 10px);', 1),
    ('--maxw: 1312px;', '--maxw: var(--lds-page-max, 1320px);', 1),
    ('--gutter: clamp(16px, 4.4vw, 64px);',
     '--gutter: var(--lds-gutter, clamp(16px, 4vw, 32px));', 1),
    ('--sec-gap: 88px;', '--sec-gap: var(--lds-sec-gap, clamp(40px, 6vw, 72px));', 1),
    ('--sec-gap: 56px;', '--sec-gap: var(--lds-sec-gap, clamp(40px, 6vw, 72px));', 1),
    ('textarea,\nselect {\n  font-size: 16px;\n}',
     'textarea,\nselect {\n  font-size: var(--lds-input-fs, 16px);\n}', 1),
], 'app root mapping')
s = p.read_text()
for old, new, want in CLAMPS:
    if old in s:
        assert s.count(old) == want, old
        s = s.replace(old, new)
        counts['clamp bounds'] += want
p.write_text(literal_rules(s))

for name in ['home.css', 'pages.css', 'frame.css', 'taste.css', 'work.css', 'lets-extras.css']:
    p = E / 'assets/app' / name
    s = p.read_text()
    for old, new, want in CLAMPS:
        if old in s:
            assert s.count(old) == want, (name, old)
            s = s.replace(old, new)
            counts['clamp bounds'] += want
    p.write_text(literal_rules(s))

exact(E / 'assets/app/frame.css', [
    ('font-size: 40px;', 'font-size: var(--lds-fs-display, clamp(32px, 5vw, 48px));', 1),
    ('font-size: max(11px, calc(13px * var(--u)))',
     'font-size: max(12px, calc(13px * var(--u)))', 1),
    ('font-size: max(11px, calc(12px * var(--u)))',
     'font-size: max(12px, calc(12px * var(--u)))', 1),
], 'frame fs floor')
exact(E / 'assets/app/home.css', [
    ('font-size: 40px;', 'font-size: var(--lds-fs-display, clamp(32px, 5vw, 48px));', 1),
    ('.band { margin: 96px 0 0;',
     '.band { margin: var(--lds-sec-gap, clamp(40px, 6vw, 72px)) 0 0;', 1),
], 'home section gap')
exact(E / 'assets/app/taste.css', [
    ('max-width: 1180px;', 'max-width: var(--lds-page-max, 1320px);', 1),
], 'taste container')
exact(E / 'assets/app/work.css', [
    ('.w-more .w-body { grid-column: 1; max-width: 780px; }',
     '.w-more .w-body { grid-column: 1; max-width: var(--lds-page-max-narrow, 880px); }', 1),
], 'work measure')

for name in ['collection.html', 'glossary.html', 'settings.html', '404.html']:
    p = E / name
    s = p.read_text()
    if name == '404.html':
        old = 'font-size:clamp(26px,5vw,34px)'
        assert s.count(old) == 1, name
        s = s.replace(old, 'font-size:clamp(24px,5vw,32px)')
        counts['clamp bounds'] += 1

    def style_repl(m):
        counts['inline style blocks'] += 1
        return m.group(1) + literal_rules(m.group(2)) + m.group(3)
    s2 = re.sub(r'(<style[^>]*>)(.*?)(</style>)', style_repl, s, flags=re.S)
    assert s2 != s, name
    p.write_text(s2)

exact(E / 'assets/app/core.js', [
    ('assets/app/lets-extras.css?v=sso2', 'assets/app/lets-extras.css?v=20261212a', 1),
], 'core cachebuster')

for k in sorted(counts):
    print(k, counts[k])
print('total', sum(counts.values()))
