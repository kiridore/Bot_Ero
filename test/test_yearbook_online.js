// ON-11：执行正式壳、卷首、回放、挑战、纪念品与留言；各统计域以合成视图核对调用边界。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {webcrypto, createHash} = require('node:crypto');
const tick = () => new Promise(resolve => setImmediate(resolve));
const read = file => fs.readFileSync(file, 'utf8');
const api = '/api/yearbook/2026/';
const hex = n => String(n).padStart(32, '0');
const media = api + 'media/' + hex(1), asset = api + 'exports/' + hex(2);
const revision = hex(3);
const report = Array.from({length: 14}, (_, i) => 'B' + String(i + 1).padStart(2, '0'));
const chapters = ['00', '02', 'A01', 'A02', 'A03', 'A04', 'A07', 'A08', 'A10', 'A11',
  ...report, 'C01', 'C02', 'C03', 'C04', 'C05', 'D00', 'E01', 'E02', 'T07'];
const payload = {revision, chapters, notice: '新修订版', cutoff_ms: Date.parse('2026-12-29T17:26:34+08:00')};
const chapter = key => ({key, revision, title: key, blocks: []});
const json = obj => ({ok: true, status: 200, json: async () => obj});
const error = status => ({ok: false, status});
const bytes = Buffer.from('synthetic');
const hash = createHash('sha256').update(bytes).digest('hex');
function binary(headers) {
  return new Response(bytes, {headers: {'Content-Type': 'image/png', 'Content-Length': String(bytes.length),
    'X-Content-SHA256': hash, 'X-Yearbook-Revision': revision, ...headers}});
}

class Element extends EventTarget {
  constructor(tag) {
    super();
    this.tag = tag;
    this.children = [];
    this.dataset = {};
    this.style = {setProperty() {}};
    this.files = [];
    this.isConnected = true;
    this.classList = {add() {}, remove() {}};
    this.scrollTop = this.scrollLeft = 0;
    this.scrollHeight = this.clientHeight = 400;
    this.scrollWidth = this.clientWidth = 320;
  }
  setAttribute(key, value) { this[key] = String(value); }
  set innerHTML(value) { if (value) assert.fail('不应插入未转义 HTML'); }
  set textContent(value) { this.replaceChildren(String(value)); }
  get textContent() { return this.children.map(c => c.textContent ?? c).join(''); }
  get childElementCount() { return this.children.length; }
  get firstChild() { return this.children[0]; }
  querySelector(selector) {
    assert.equal(selector, '[aria-pressed=true]');
    return this.find(e => e['aria-pressed'] === 'true');
  }
  append(...items) { this.children.push(...items); }
  appendChild(item) { this.append(item); }
  replaceChildren(...items) { this.children = items; }
  find(test) {
    if (test(this)) return this;
    for (const node of this.children) {
      const hit = node instanceof Element && node.find(test);
      if (hit) return hit;
    }
  }
  get(label) {
    const hit = this.find(node => node.tag === 'button' && node.textContent === label);
    assert.ok(hit, `找不到 ${label}：${this.textContent.slice(0, 90)}`);
    return hit;
  }
  click() {
    if (this.disabled) return;
    this.onclick?.({currentTarget: this});
    this.dispatchEvent(new Event('click'));
  }
  focus() { Element.focus = this; }
  scrollIntoView() { this.selected = true; }
  close() { this.open = false; }
  showModal() { this.open = true; }
  getContext() { return {drawImage() {}}; }
  getBoundingClientRect() { return {top: 56}; }
  emit(type, data) { this.dispatchEvent(Object.assign(new Event(type), data)); }
}

function browser(home = false, intercept) {
  const html = read(home ? 'webapp/static/timeline.html' : 'webapp/yearbook/online.html');
  const nodes = {}, document = new Element(), window = new Element();
  for (const [, tag, attrs, key] of html.matchAll(/<(\w+)\b([^>]*\bid="(\w+)"[^>]*)>/g)) {
    const node = nodes[key] = new Element(tag);
    node.hidden = attrs.includes('hidden');
    node.href = attrs.match(/href="([^"]+)"/)?.[1];
  }
  const s = {window, document, nodes, main: nodes.ybReader, calls: [], alerts: [], saved: [], login: 0, intercept};
  const location = {hostname: 'localhost', protocol: 'https:', pathname: home ? '/' : '/yearbook/2026', search: '',
    set href(value) { s.login++; }, assign(value) { s.navigation = value; }};
  const storage = new Map();
  const localStorage = {getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, v), removeItem: k => storage.delete(k)};
  const history = {replaceState() {}, pushState({index}) { this.index = index; },
    back() { window.emit('popstate', {state: {index: --this.index}}); }};
  s.history = history;
  const pending = new Set();
  if (!home) window.IntersectionObserver = class {
    constructor(show) { s.show = node => show([{target: node, isIntersecting: true}]); }
    observe(node) { pending.add(node); }
    unobserve(node) { pending.delete(node); }
    disconnect() { pending.clear(); }
  };
  s.pending = pending;
  const matchMedia = () => ({matches: !s.motion});
  window.matchMedia = matchMedia;
  window.alert = text => s.alerts.push(text);
  window.scrollTo = (x, y) => { window.scrollY = y; };
  document.getElementById = key => nodes[key];
  document.createDocumentFragment = () => new Element('fragment');
  document.createElement = tag => {
    const node = new Element(tag);
    if (tag === 'a') node.onclick = () => s.saved.push(node.download);
    return node;
  };
  window.fetch = async (url, options) => {
    if (url === '/api/nav') return json([]);
    if (url.startsWith('/api/timeline?')) return json({events: []});
    assert.ok(url.startsWith(api));
    const path = url.slice(api.length).split('?')[0];
    s.calls.push({path, url, options});
    const res = s.intercept?.(path, options);
    if (res) return res;
    if (path === 'edition') return {...json(payload), headers: new Headers({'X-Yearbook-Entry': '1'})};
    if (path.startsWith('chapters/')) return json(chapter(path.split('/')[1]));
    if (path.startsWith('entries/')) return json(chapter('T05'));
    if (path === 'me') return json({revision, nickname: window.GalleryAuth.token(), pages: report.map(chapter)});
    if (path === 'souvenirs') return json({revision, notice: payload.notice + '\n收藏修订', items: [
      {chapter: 'A01', kind: 'poster', export_url: asset, label: '海报', mime: 'image/png'}]});
    if (path === 'challenges/current') return json({revision, current: null, reviews: [],
      available: ['D00', 'D01', 'D02', 'D03', 'D04', 'D05'].map(kind => ({kind, count: 10}))});
    if (path === 'challenges') return json({...JSON.parse(options.body), game: hex(9), step: 0, category: 'D05',
      prompt: '我的活跃日有几天？', choices: [{key: hex(10), text: '一天'}, {key: hex(11), text: '两天'}]});
    if (path === 'wall') return json({revision, page: 1, page_size: 12, total: 0, items: [], signature: '署名'});
    if (path === 'wall/me') return json({revision, mine: null});
    if (path === 'replays/' + hex(4)) return json({revision, id: hex(4), highlights: [], messages: [
      {ms: 1769288600000, nickname: '同名', is_me: true, id: hex(5), parts: [{kind: 'text', text: '<原话>'}]}]});
    if (path.startsWith('media/') || path.startsWith('exports/')) return binary();
    throw new Error(path);
  };
  const context = vm.createContext({window, document, localStorage, location, history, URL, URLSearchParams,
    crypto: webcrypto, matchMedia, AbortController, DOMException, setTimeout, setInterval() {},
    fetch: (...args) => window.fetch(...args), IntersectionObserver: class {disconnect() {}},
    createImageBitmap: async () => ({width: 32, height: 48, close() {}})});
  for (const [, path] of html.matchAll(/<script src="\/(shared\/auth|static\/(?:timeline|yearbook|yb-reader|yb-cover|yb-language|yb-keepsakes|yb-quiz|yb-wall))\.js/g)) {
    vm.runInContext(read(path.startsWith('shared') ? 'core/web/static/auth.js' : `webapp/${path}.js`), context);
  }
  const auth = window.GalleryAuth;
  auth.renderAuth = () => {};
  auth.save({token: 'one'});
  s.switchTo = token => { auth.save({token}); window.emit('storage'); };
  s.hidden = state => { document.hidden = state; document.emit('visibilitychange'); };
  if (!home) {
    const views = window.YearbookViews;
    const keepsakes = views.keepsakes;
    s.posters = [];
    views.keepsakes = (root, key, ui) => { s.posters.push(key); keepsakes(root, key, ui); };
    for (const key of [...chapters, 'T05']) views[key] ||= (root, data, ui) => {
      s.ui = ui;
      root.append(ui.el('span', '', data.key + (ui.personal?.nickname || '')));
      if (key === 'B01') root.append(ui.button('个人挑战', () => ui.go('D00', 'D05')));
      if (key === 'A02') root.append(ui.button('详情', e => ui.entry(hex(6), e.currentTarget)));
      if (key === 'T05') root.append(ui.button('回放', e => ui.replay(hex(4), e.currentTarget)));
    };
  }
  document.emit('DOMContentLoaded');
  return s;
}

(async () => {
  const unlisted = browser(true, () => ({...json(payload), headers: new Headers()}));
  await tick();
  assert.equal(unlisted.nodes.tlYearbook.hidden, true);
  unlisted.nodes.tlYearbook.click(); await tick();
  assert.equal(unlisted.nodes.tlYearbook.hidden, true);
  assert.notEqual(unlisted.navigation, '/yearbook/2026');
  assert.equal(unlisted.login, 0);

  const home = browser(true);
  await tick();
  assert.equal(home.nodes.tlYearbook.hidden, false);
  assert.deepEqual(home.calls.map(c => c.path), ['edition']);
  assert.equal(read('webapp/timeline/entries.json').includes('yearbook'), false);
  home.nodes.tlYearbook.click(); await tick();
  assert.equal(home.navigation, '/yearbook/2026');
  home.hidden(true);
  assert.equal(home.nodes.tlYearbook.hidden, true);
  home.intercept = () => error(404);
  home.hidden(false); await tick();
  assert.equal(home.nodes.tlYearbook.hidden, true);
  assert.equal(home.login, 0);
  let stale;
  const absent = browser(true, () => new Promise(resolve => { stale = resolve; }));
  assert.equal(absent.nodes.tlYearbook.hidden, true);
  absent.hidden(true); absent.intercept = () => error(503); absent.hidden(false);
  stale(json(payload)); await tick();
  assert.equal(absent.nodes.tlYearbook.hidden, true);
  assert.equal(absent.login, 0);
  assert.match(read('webapp/static/timeline.html'), /<header class="masthead"[^>]*>[^]*id="tlYearbook"[^>]* hidden>[^]*<\/header>\s*<div class="tl-layout">/);
  console.log('OK 报头只取版次、点击复核、停供后无入口且不改导航');

  for (const [end, note] of [['2026-02-14T16:00:01Z', '2 月截至 15 日 00:00:01，未满整月。'],
    ['2026-02-28T15:59:59Z', '']]) {
    const b = browser(false, path => path === 'edition' && json({...payload, cutoff_ms: Date.parse(end)}));
    await tick();
    b.nodes.ybDirectory.click(); await tick();
    b.main.get('我们的 2026').click(); await tick();
    assert.equal(b.ui.partialMonth, note);
  }

  const s = browser(), m = s.main, n = s.nodes;
  const jump = async key => { n.ybDirectory.click(); await tick(); m.get(key).click(); await tick(); };
  await tick();
  assert.deepEqual(s.calls.map(c => c.path), ['edition', 'chapters/00']);
  assert.ok(s.calls[1].url.endsWith(`?revision=${revision}`));
  m.get('开始阅读').click(); await tick();
  assert.deepEqual(s.calls.map(c => c.path), ['edition', 'chapters/00', 'chapters/02']);
  assert.equal(m.children[0].dataset.chapter, '02');
  assert.doesNotMatch(m.textContent, /序章|扉页/);
  s.history.back(); await tick();
  assert.equal(m.children[0].dataset.chapter, '00');
  m.get('开始阅读').click(); await tick();
  assert.equal(n.ybNotice.textContent, payload.notice);
  m.get('我们的 2026').click(); await tick();
  assert.deepEqual(m.children.slice(0, 4).map(e => e.dataset.chapter), ['A01', 'A02', 'A03', 'A04']);
  assert.ok(!s.calls.some(c => c.path === 'me'));
  assert.equal(s.ui.stat('strong', '', '12,345 条').textContent, '12,345 条');
  assert.equal(s.pending.size, 0);
  const source = m.get('详情'); s.window.scrollY = 287;
  source.click(); await tick();
  const link = n.ybDetail.get('回放'), outerUI = s.ui;
  n.ybDetail.scrollTop = 72; outerUI.entry(hex(7), link); await tick();
  n.ybClose.click(); assert.equal(n.ybDetail.scrollTop, 72); assert.equal(Element.focus, link);
  link.click(); await tick();
  assert.ok(n.thread.textContent.includes('<原话>'));
  s.ui.zoom(media, link); assert.ok(!n.viewer.open); // 上一层已关闭，迟到的操作无效。
  outerUI.zoom(media, link); await tick();
  assert.ok(n.viewer.open && n.replay.open && n.ybEntry.open);
  assert.ok(parseFloat(n.picture.children[0].style.width) > 32, '普通回放保持适配窗口');
  s.history.back(); assert.ok(!n.viewer.open && n.replay.open);
  const exhibit = new Element('button');
  exhibit.dataset.zoomBase = 'natural';
  outerUI.zoom(media, exhibit); await tick();
  const photoCanvas = n.picture.children[0];
  assert.equal(photoCanvas.style.width, '32px');
  n.zoomIn.click(); assert.equal(photoCanvas.style.width, '48px');
  n.zoomReset.click(); assert.equal(photoCanvas.style.width, '32px');
  n.closeViewer.click();
  n.closeReplay.click(); assert.equal(Element.focus, link);
  s.history.back(); assert.equal(Element.focus, source);
  assert.equal(m.get('详情'), source); assert.equal(s.window.scrollY, 287);
  const thumb = 'media/' + hex(12);
  const previews = () => s.calls.filter(c => c.path === thumb).length;
  s.intercept = path => {
    if (path === 'chapters/A07') return json({...chapter('A07'), blocks: [
      {key: 'month-12', title: '12 月', items: [{key: 'peak', label: '书签', value: '六次', entry: hex(8)}]},
      {key: 'rounds', title: '那些接上来的声音', items: [{label: '文字连续复读', value: '9 轮'}]},
      {key: 'scenes', title: '复读现场', items: [
        {tags: ['文字', '连续复读'], label: '晨光', value: '3 人 · 3 条', clip: hex(4)},
        {tags: ['图片', '集体复读'], image: media, thumb: api + thumb, value: '4 人 · 5 条'}]}]});
    if (path === 'entries/' + hex(8)) return json({...chapter('T04'), blocks: [
      {key: 'trend', items: [{values: Array(12).fill(6)}]}]});
  };
  m.get('继续 · 文化篇 →').click(); await tick();
  const partial = '12 月截至 29 日 17:26:34，未满整月。';
  assert.equal(m.textContent.split(partial).length, 2, '只有月榜时也要标一次截止时间');
  // 独立挂载数据页，不替换上面的导航替身。
  const group = {matchMedia: s.window.matchMedia}, clock = new Element('section');
  vm.runInNewContext(read('webapp/static/yb-group.js'), {window: group, document: s.document});
  const overview = new Element('section'), monthly = new Element('section');
  const block = (key, items = [], note = '') => ({key: 'members-' + key, items, note, title: key});
  group.YearbookViews.A01(overview, {...chapter('A01'), blocks: [
    block('volume', [{values: [40, 3, 2]}], '指令也算在内。'),
    block('reading', [{values: [120]}], '按每条读 3 秒估算。'),
    block('books', [{values: [1, 9, 4100]}], '按每页 500 字、每册 300 页估算。'), block('mix')
  ]}, s.ui);
  assert.match(overview.textContent, /40\s*条消息.*指令也算在内.*2 分.*3 秒.*500 字.*300 页/);
  assert.doesNotMatch(overview.textContent, /折合约|01　volume/);
  const months = ['2026-01', '2026-02'].map((label, i) => ({
    label, values: [20, 20, i + 1, 20 / (i+1), null, 1],
    tags: ['peak0', 'peak1', i ? 'peak2' : 'peak3']
  }));
  group.YearbookViews.A02(monthly, {...chapter('A02'), blocks: [
    block('summary', [{values: [40, 2, 2]}]), block('months', months),
    block('days', months.map(m => ({label: m.label + '-01', values: [20, 1, 0]}))),
    block('people'), block('clips'), block('intervals')
  ]}, s.ui);
  const peak = () => monthly.find(e => e.className === 'yb-group-giant').textContent;
  assert.match(monthly.textContent, /1 月、2 月并列/);
  assert.match(peak(), /20\s*条/);
  assert.match(monthly.textContent, /统计期合计 40 条/);
  for (const [metric, expected] of [['日均消息', '20条/日'], ['发言人数', '2人'], ['人均消息', '20条/人']]) {
    monthly.get(metric).click();
    assert.equal(peak().replace(/\s/g, ''), expected);
  }
  monthly.get('环比').click();
  assert.match(monthly.textContent, /没有足够的记录来算环比/);
  assert.doesNotMatch(monthly.textContent, /点月份|点一下|NaN|Infinity/);
  const rhythm = (scope, hours) => [
    {key: scope + '-hours', items: [{values: [...hours, 99, ...Array(15).fill(0)]}]},
    {key: scope + '-week', items: []},
    {key: scope + '-quiet', items: [{values: [0, null, null]}]},
    {key: scope + '-open', items: [{values: Array(24).fill(1)}, {values: [17]}]}
  ];
  group.YearbookViews.A03(clock, {...chapter('A03'), blocks: [
    ...rhythm('members', Array(8).fill(0)), ...rhythm('everyone', [3, 0, 0, 0, 0, 0, 2, 5])
  ]}, s.ui);
  const morning = () => clock.find(e => e.tag === 'section' && e.textContent.startsWith('从深夜'));
  assert.doesNotMatch(clock.textContent, /点一格/);
  assert.match(morning().textContent, /00:00–08:00，共 0 条消息/);
  clock.get('含小埃').click();
  assert.match(morning().textContent, /00:00–08:00，共 10 条消息/);
  assert.doesNotMatch(morning().textContent, /第一条|开场/);
  const bars = morning().find(e => e.className === 'yb-group-plot').children;
  assert.equal(bars.length, 8);
  assert.equal(bars[7]['aria-pressed'], 'true');
  assert.match(morning().textContent, /07:00–07:59\s+5 条/);
  bars[0].click();
  assert.match(morning().textContent, /00:00–00:59\s+3 条/);

  const cloud = new Element('section');
  s.window.YearbookViews.A07(cloud, {...chapter('A07'), blocks: [
    {key: 'words', title: '原始写法', items: []},
    {key: 'month-12', title: '12 月', items: [{key: 'relative', label: '书签', value: '2 倍', entry: hex(8)}]}
  ]}, {...s.ui, partialMonth: partial});
  assert.doesNotMatch(cloud.textContent, /我们的 2026|群聊文化/);
  assert.equal(cloud.textContent.split(partial).length, 2, '词云与月榜不重复标截止时间');
  const method = cloud.find(e => e.tag === 'details' && e.textContent.includes('代表词怎么选？'));
  assert.ok(method && !method.open);
  assert.match(method.textContent, /至少两人.*至少五次.*平滑对数优势比/);
  assert.match(m.textContent, /那些接上来的声音文字连续复读9 轮/);
  const scenes = m.find(e => e.tag === 'details' && e.textContent.includes('复读现场'));
  assert.ok(scenes && !scenes.open);
  assert.equal(scenes.children[0].tag, 'summary');
  assert.equal(scenes.textContent, '复读现场 · 2 条');
  assert.equal(scenes.childElementCount, 1);
  assert.equal(previews(), 0);
  const toggle = async open => { scenes.open = open; scenes.emit('toggle'); await tick(); };
  await toggle(true);
  assert.match(scenes.textContent, /晨光/);
  assert.equal(previews(), 1);
  const photo = scenes.find(e => e.tag === 'button' && e.find(child => child.tag === 'img'));
  photo.click(); await tick(); assert.ok(n.viewer.open);
  n.closeViewer.click(); assert.equal(Element.focus, photo);
  const replay = scenes.get('重温现场');
  replay.click(); await tick(); assert.match(n.thread.textContent, /<原话>/);
  n.closeReplay.click(); assert.equal(Element.focus, replay);
  await toggle(false); await toggle(true);
  assert.equal(scenes.childElementCount, 2);
  assert.equal(scenes.get('重温现场'), replay);
  assert.equal(previews(), 1);
  const empty = new Element('section');
  s.window.YearbookViews.A07(empty, {...chapter('A07'), blocks: [{key: 'scenes', items: []}]}, s.ui);
  assert.ok(!empty.find(e => e.tag === 'details'));
  m.get('书签六次').click(); await tick();
  assert.ok(n.ybDetail.textContent.includes(partial), '直接进入词条也应注明未满月');
  n.ybClose.click(); s.intercept = null;
  m.get('继续 · 群友篇 →').click(); await tick(); assert.match(m.textContent, /A10A11/);
  await jump('我的 2026');
  assert.deepEqual(m.children.slice(0, 14).map(s => s.dataset.chapter), report);
  {
    const personal = {}, math = Object.create(Math);
    math.random = () => 0;
    vm.runInNewContext(read('webapp/static/yb-personal.js'), {window: personal, Math: math,
      document: {createElementNS: (_, tag) => new Element(tag)}});
    const summary = new Element('section');
    personal.YearbookViews.B02(summary, {...chapter('B02'), title: '这一年的大家',
      lead: '群体视角 · 大家发了 42 条消息。'}, s.ui);
    assert.equal(summary.find(e => e.tag === 'h2').textContent, '群体视角 · 大家发了 42 条消息。');
    assert.doesNotMatch(summary.textContent, /这一年的大家|我的 2026/);
    const moment = (month, i, label = '凌晨的片刻') => ({key: String(month).padStart(2, '0'),
      label, clip: hex(i), value: `时刻${i}`});
    const render = items => {
      const root = new Element('section');
      let replay;
      const title = items[0]?.clip ? '回到聊天现场' : '发言最多的一天';
      personal.YearbookViews.B10(root, {...chapter('B10'), blocks: [{key: 'moments', title, items}]},
        {...s.ui, replay: clip => { replay = clip; }});
      assert.doesNotMatch(root.textContent, /回到聊天现场/);
      const batch = () => root.find(e => e.className === 'yb-personal-items').children.map(row => {
        const id = Number(row.textContent.match(/时刻(\d+)/)[1]);
        row.get('重温现场').click();
        assert.equal(replay, hex(id));
        return id;
      });
      return {root, batch};
    };
    const year = Array.from({length: 12}, (_, i) => moment(i + 1, i + 1));
    const full = render(year);
    assert.deepEqual(full.batch(), [1, 3, 5, 8, 10]);
    math.random = () => .999;
    assert.deepEqual(render(year).batch(), [2, 4, 7, 9, 12]);
    for (let i = 0; i < 3; i++) {
      const before = full.batch();
      full.root.get('换一批').click();
      const after = full.batch();
      assert.equal(new Set([...before, ...after]).size, 10);
      assert.deepEqual(after, [...after].sort((a, b) => a - b));
    }
    const skewed = render([moment(1, 1), moment(2, 2, '一张图片'), moment(2, 3),
      moment(2, 4), moment(3, 5), moment(4, 6), moment(12, 7)]);
    assert.deepEqual(skewed.batch(), [1, 2, 5, 6, 7]);
    skewed.root.get('换一批').click();
    assert.deepEqual(skewed.batch(), [1, 3, 4, 5, 7]);
    const singleMonth = render(Array.from({length: 6}, (_, i) => moment(1, i)));
    const first = singleMonth.batch();
    singleMonth.root.get('换一批').click();
    assert.equal(singleMonth.batch().filter(id => first.includes(id)).length, 4);
    for (const n of [1, 5]) {
      const few = render(year.slice(0, n));
      assert.equal(few.batch().length, n);
      assert.doesNotMatch(few.root.textContent, /换一批/);
    }
    const stats = render([{label: '12 月 1 日', value: '2 条'}]);
    assert.match(stats.root.textContent, /发言最多的一天12 月 1 日2 条/);
    assert.doesNotMatch(stats.root.textContent, /换一批|重温现场/);
    console.log('OK B10 全年分月抽取、同月优先不同主题、按时间回放、换批最少重复、少样本不空换');
  }
  m.get('个人挑战').click(); await tick();
  assert.equal(m.get('个人挑战')['aria-pressed'], 'true');
  assert.ok(!s.calls.some(c => c.path === 'challenges'));
  m.get('开始挑战').click(); await tick(); assert.match(m.textContent, /我的活跃日/);
  assert.equal(JSON.parse(s.calls.at(-1).options.body).kind, 'D05');
  n.ybBack.click(); await tick(); assert.match(m.textContent, /B01one/);
  await jump('小埃的 2026'); assert.match(m.textContent, /C01C02C03C04C05/);
  assert.deepEqual(s.posters, ['A01', 'A07', 'A08', 'C01', 'C03']);
  await jump('年度回忆挑战'); assert.equal(m.get('综合挑战')['aria-pressed'], 'true');
  await jump('写在最后'); m.get('去留言墙').click(); await tick();
  const input = m.find(e => e.tag === 'textarea');
  input.value = '新年好'; input.oninput(); m.get('发表留言').click(); await tick();
  const write = s.calls.find(c => c.path === 'wall/me');
  assert.equal(write.options.method, 'PUT'); assert.equal(write.options.headers['Content-Type'], 'application/json');
  assert.equal(JSON.parse(write.options.body).offline_consent, false);
  assert.equal(JSON.parse(write.options.body).revision, revision);
  for (const {options} of s.calls) {
    assert.equal(options.headers.Authorization, 'Bearer one'); assert.equal(options.redirect, 'error');
    assert.equal(options.cache, 'no-store'); assert.equal(options.credentials, 'same-origin');
    assert.equal(options.mode, 'same-origin');
  }
  console.log('OK 翻开直达目录、减动和返回封面、五主题连续阅读、三层返回、预选个人挑战、署名留言');

  const books = [
    {chapter: 'T07', kind: 'collection', label: '群体收藏版 · 精装 PDF', mime: 'application/pdf', export_url: api + 'exports/' + hex(20)},
    {chapter: 'T07', kind: 'collection', label: '群体收藏版 · 互动 HTML', mime: 'text/html', export_url: api + 'exports/' + hex(21)}
  ];
  for (const [notice, items] of [['群体收藏版已发布', books], ['群体收藏版已暂停下载', []],
    ['群体收藏修订版已发布，请重新下载', books], ['', []]]) {
    s.intercept = path => path === 'souvenirs' && json({revision, notice, items});
    n.ybDirectory.click(); await tick();
    n.ybSouvenirs.click(); await tick();
    assert.equal(n.ybNotice.textContent, notice);
    assert.equal(n.ybNotice.hidden, !notice);
    if (notice) assert.ok(!m.textContent.includes(notice), '正文不重复顶部通知');
    if (items.length) {
      for (const item of books) m.get('保存' + item.label);
    } else {
      assert.doesNotMatch(m.textContent, /保存群体收藏版/);
      if (notice) assert.doesNotMatch(m.textContent, /另行发布/);
      else assert.match(m.textContent, /封存、核对后另行发布/);
    }
  }
  s.intercept = null;
  n.ybDirectory.click(); await tick();
  n.ybSouvenirs.click(); await tick();
  assert.equal(n.ybNotice.textContent, payload.notice + '\n收藏修订');
  m.get('保存海报 · PNG').click();
  for (let i = 0; i < 100 && !s.saved.length; i++) await new Promise(resolve => setTimeout(resolve, 10));
  assert.equal(s.calls.at(-1).path, 'edition'); assert.deepEqual(s.saved, ['2026-海报.png']);
  await jump('小埃的 2026');
  assert.equal((await s.ui.file('/exports/' + hex(2) + '?title=test')).size, bytes.length);
  for (const path of ['https://elsewhere.invalid/x', '//elsewhere.invalid', media, asset + '/../x']) {
    await assert.rejects(s.ui.file(path), {status: 422});
  }
  for (const headers of [{'Content-Length': '1'}, {'X-Content-SHA256': 'a'.repeat(64)},
    {'Content-Type': 'application/json'}, {'Content-Type': 'text/html; charset=utf-8'}]) {
    s.intercept = path => path.startsWith('exports/') && binary(headers);
    assert.equal(await s.ui.download(asset, '测试'), false);
  }
  assert.equal(s.saved.length, 1);
  let finish;
  s.intercept = path => path.startsWith('exports/') && new Promise(done => { finish = done; });
  const pending = s.ui.download(asset, '过期文件');
  await jump('小埃的 2026'); finish(binary());
  assert.equal(await pending, false); assert.equal(s.saved.length, 1);
  s.intercept = path => path === 'edition' && json({...payload, revision: hex(7)});
  await assert.rejects(s.ui.file(asset));
  assert.equal(m.textContent, ''); assert.match(n.ybStatus.textContent, /更新/);
  assert.equal(s.login, 0);
  console.log('OK 下载校验同源、长度、类型、摘要、保存前重验版次，异常不落盘');

  s.intercept = null; n.ybRetry.click(); await tick(); await jump('我的 2026');
  s.hidden(true); assert.equal(m.textContent, '');
  s.hidden(false); await tick(); assert.match(m.textContent, /B01one/);
  let release;
  s.intercept = path => path === 'me' && new Promise(done => { release = done; });
  s.hidden(true); s.hidden(false); await tick();
  const old = s.calls.at(-1);
  s.switchTo('two'); await tick(); assert.ok(old.options.signal.aborted);
  release(error(401)); await tick(); assert.equal(s.login, 0);
  assert.ok(m.get('开始阅读'));
  s.intercept = null; await jump('我的 2026'); assert.match(m.textContent, /B01two/);
  const img = new Element('img');
  for (const code of [404, 503, 401]) {
    s.intercept = path => path.startsWith('media/') && error(code);
    const ui = s.ui;
    await Promise.all([ui.image(img, media), ui.image(new Element('img'), media)]);
    assert.equal(m.textContent, ''); assert.equal(s.login, code === 401 ? 1 : 0);
    if (code !== 401) { n.ybRetry.click(); await tick(); await jump('我的 2026'); }
  }
  console.log('OK 恢复重取本人、换号隔离迟到 401、媒体 404/503 清屏不注销、并发 401 只跳一次');

  const motion = browser(false);
  await tick();
  motion.motion = true;
  const frames = [];
  motion.window.getComputedStyle = () => ({getPropertyValue: () => '450ms'});
  vm.runInNewContext(read('core/web/static/motion.js'), {
    window: motion.window, document: motion.document, requestAnimationFrame: f => frames.push(f)
  });
  const plain = new Element('span');
  motion.window.Motion.animateNumber(plain, 125, {from: 0});
  frames.shift()(0); assert.equal(plain.textContent, '0');
  frames.shift()(450); assert.equal(plain.textContent, '125');
  assert.equal(plain.dataset.value, '125');
  motion.nodes.ybDirectory.click(); await tick();
  motion.nodes.ybReader.get('我们的 2026').click(); await tick();
  const stats = motion.ui.stat('strong', '', '12 月 29 日 08:00 · 12,345 条 · 17.50% · 0 次');
  const [n1, n2] = motion.pending;
  assert.equal(motion.pending.size, 2);
  assert.equal(n1.dataset.tick, '0');
  assert.equal(frames.length, 0); // 还没滚到该项。
  motion.show(n1);
  frames.shift()(0); assert.equal(n1.dataset.tick, '0');
  frames.shift()(200); assert.match(n1.dataset.tick, /^\d{1,2},\d{3}$/);
  assert.ok(Number(n1.dataset.tick.replace(',', '')) < 12345);
  frames.shift()(1000); assert.equal(n1.dataset.tick, undefined);
  motion.show(n2);
  frames.shift()(0); assert.equal(n2.dataset.tick, '0.00');
  frames.shift()(1000); assert.equal(n2.dataset.tick, undefined);
  assert.equal(stats.textContent, '12 月 29 日 08:00 · 12,345 条 · 17.50% · 0 次');
  motion.ui.stat('p', '', '中位数 2 小时 18 分 5 秒');
  assert.equal(motion.pending.size, 3);
  motion.hidden(true);
  assert.equal(motion.pending.size, 0);
  console.log('OK 统计数字按可见性从零变化，保留千分位、百分比、小数精度与读屏原文，离页停止观察');
})().catch(error => { console.error(error); process.exitCode = 1; });
