// people-link.js — retired ID 를 canonical ID 로 연결하고, 확인할 수 없으면 평문으로 둔다.
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const source = fs.readFileSync(path.join(__dirname, '..', 'assets', 'app', 'people-link.js'), 'utf8');
const pattern = '^(?:wd-Q[1-9]\\d*|p-[0-9a-f]{12}|elite-[0-9a-f]{12}|dart-[0-9a-f]{10}|na-[A-Z0-9]+|hr-[A-Z0-9]+|exec-[a-z0-9-]+|med-[a-z0-9_-]+|med_[0-9]+)$';

function element(id, name) {
  const text = { nodeType: 3, textContent: name };
  const el = {
    id: '', dataset: {}, childNodes: [text], attrs: { 'data-artist-id': id },
    _text: name,
    get textContent() { return this._text; },
    set textContent(v) { this._text = v; this.childNodes = []; },
    getAttribute(k) { return this.attrs[k] || null; },
    closest() { return null; },
    replaceChild(a, t) { this.link = a; this.childNodes = [a]; },
    appendChild(a) { this.link = a; this.childNodes.push(a); },
  };
  return el;
}

async function run(failure) {
  const redirected = {
    'p-000000000001': 'p-000000000002',
    'p-000000000002': 'wd-Q494036',
    'wd-Q99': 'wd-Q100',
    'p-000000000003': 'p-000000000004',
    'p-000000000004': 'p-000000000003',
  };
  const map = {
    artists: {
      a: { status: 'linked', people_id: 'p-000000000001' },
      b: { status: 'linked', people_id: 'med_123' },
      c: { status: 'linked', people_id: 'p-000000000003' },
      d: { status: 'linked', people_id: 'bad id' },
      e: { status: 'ambiguous' },
    },
    names: { legacy: 'Q99' }, urn: {}, artist_names: {}, ambiguous: [],
  };
  const els = ['a', 'b', 'c', 'd', 'e'].map((id) => element(id, '작가 ' + id));
  const document = {
    currentScript: null, body: {},
    createElement(tag) { return { tag, attrs: {}, setAttribute() {}, insertAdjacentText() {}, textContent: '' }; },
    head: { appendChild() {} },
    querySelectorAll() { return els; },
    getElementById() { return null; },
  };
  const requests = [];
  async function fetch(url) {
    requests.push(url);
    const json = (data) => ({ ok: true, json: async () => data });
    if (url.includes('people_qid_map.json')) return json(map);
    if (url.includes('data/search/exact/00.json')) return json({});
    if (url.includes('ledger/index.json')) {
      if (failure === 'index') return { ok: false };
      return json({ kinds: { person: { id_pattern: pattern, redirects: 'data/profile-aliases/{shard}.json' } } });
    }
    const m = url.match(/data\/profile-aliases\/([0-9a-f]{2})\.json/);
    if (m) {
      if (failure === 'shard') return { ok: false };
      const out = {};
      for (const [k, v] of Object.entries(redirected)) {
        const n = Array.from(k).reduce((a, c) => a + c.codePointAt(0), 0);
        if ((n % 64).toString(16).padStart(2, '0') === m[1]) out[k] = v;
      }
      return json(out);
    }
    throw new Error('unexpected url ' + url);
  }
  const window = {};
  const context = {
    window, document, fetch, URL, URLSearchParams, console, setTimeout, clearTimeout,
    location: { pathname: '/art/', href: 'https://example.com/art/', search: '' },
    MutationObserver: class { observe() {} },
  };
  vm.runInNewContext(source, context, { filename: 'people-link.js' });
  await window.LetsPeopleLink.ready;
  for (const el of els.slice(0, 4)) assert(!el.link, '리다이렉트 확인 전에는 링크를 만들지 않는다');
  await new Promise((r) => setTimeout(r, 150));
  return { els, api: window.LetsPeopleLink, requests };
}

(async () => {
  const { els, api } = await run();
  assert(els[0].link.href.endsWith('/people/person.html?id=wd-Q494036'));
  assert(els[1].link.href.endsWith('/people/person.html?id=med_123'));
  assert(!els[2].link, '순환 리다이렉트는 평문');
  assert(!els[3].link, '잘못된 ID 는 평문');
  assert(els[4].link.href.includes('/people/people.html?q='));
  let legacy = null;
  for (let i = 0; i < 20 && !legacy; i++) {
    legacy = api.resolve('legacy');
    if (!legacy) await new Promise((r) => setTimeout(r, 20));
  }
  assert(legacy && legacy.href.endsWith('/people/person.html?id=wd-Q100'));
  for (const el of els) {
    if (el.link) assert(!el.link.href.includes('p-000000000001'));
  }
  for (const failure of ['index', 'shard']) {
    const failed = await run(failure);
    for (const i of [0, 1, 2, 3]) assert(!failed.els[i].link, failure + ': 확인 실패 시 평문');
  }
  console.log('people redirect tests ok');
})().catch((e) => { console.error(e); process.exit(1); });
