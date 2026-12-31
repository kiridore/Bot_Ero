// E02 留言墙：执行实际视图，使用合成响应，不依赖浏览器或登录材料。
const assert = require('node:assert/strict');
const tick = () => new Promise(resolve => setImmediate(resolve));
class Element {
  constructor(tag, cls = '', text = '') {
    this.tag = tag;
    this.className = cls;
    this.textContent = text;
    this.files = [];
  }
  set innerHTML(_) { assert.fail('留言只能使用纯文本'); }
  set textContent(text) { this.replaceChildren(String(text)); }
  get textContent() { return this.children.map(child => child.textContent ?? child).join(''); }
  append(...nodes) {
    for (const node of nodes) if (node instanceof Element) node.parentNode = this;
    this.children.push(...nodes);
  }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(name, value) { this[name] = value; }
  focus() { this.focused = true; }
  nodes() { return [this, ...this.children.flatMap(child => child instanceof Element ? child.nodes() : [])]; }
  click() { if (!this.disabled) this.onclick({currentTarget: this}); }
}

global.window = {confirm: () => false};
global.FileReader = class {
  readAsDataURL(file) { this.result = 'data:image/png;base64,' + file.encoded; this.onload(); }
};
require('../webapp/static/yb-wall.js');

async function test() {
  const root = new Element('section');
  const control = new AbortController();
  const page = {revision: '1'.repeat(32), mine: null, page: 1, page_size: 12, total: 0,
    sealed: false, signature: '年鉴读者·同名', items: []};
  const calls = [];
  const file = () => root.nodes().find(el => el.type === 'file');
  const consent = () => root.nodes().find(el => el.type === 'checkbox');
  const text = () => root.nodes().find(el => el.tag === 'textarea');
  const button = name => root.nodes().find(el => el.tag === 'button' && el.textContent === name);
  let status = 0, preview;
  const ui = {
    signal: control.signal,
    el: (...args) => new Element(...args),
    button: (name, fn, cls) => Object.assign(new Element('button', cls, name), {onclick: fn}),
    image: (img, url) => { preview = url; },
    async request(path, options) {
      if (!options) {
        assert.match(path, /^\/wall\?page=\d+&page_size=12$/);
        return structuredClone(page);
      }
      assert.equal(path, '/wall/me');
      calls.push(options);
      if (status) throw {status};
      const {method, body} = options;
      page.mine = method === 'DELETE' ? null : {version: 'a'.repeat(32), signature: page.signature,
        text: body.text, image: body.image_base64 ? '/media/image' : '', is_me: true, offline_consent: body.offline_consent};
      page.items = page.mine ? [page.mine] : [];
      page.total = page.items.length;
      return {revision: page.revision, mine: page.mine};
    }
  };
  window.YearbookViews.E02(root, {}, ui);
  await tick();
  assert.match(root.textContent, /年鉴读者·同名/);
  assert.match(root.textContent, /每人一条，所有登录用户可见。封存前可修改或删除。/);
  assert.match(root.textContent, /不勾选也能发表。改了文字或配图.*重新勾选/);
  assert.equal(consent().checked, false);
  for (const [value, valid] of [['  \n', false], ['🌿'.repeat(1001), false], ['🌿'.repeat(1000), true]]) {
    text().value = value;
    text().oninput();
    assert.equal(button('发表留言').disabled, !valid);
  }
  text().value = '  <img onerror=alert(1)>\r\n大家好  ';
  text().oninput();
  consent().checked = true;
  file().files = [{size: 5 * 1024 * 1024 + 1}];
  file().onchange();
  assert.ok(button('发表留言').disabled && !consent().checked);
  file().files = [{size: 3, encoded: 'AQID'}];
  file().onchange();
  consent().checked = true;
  button('发表留言').click();
  button('发表留言').click();
  await tick();
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0], {method: 'PUT', body: {expected: '', revision: page.revision, text: '<img onerror=alert(1)>\n大家好',
    image_action: 'replace', image_base64: 'AQID', offline_consent: true}});
  assert.equal(preview, '/media/image');
  assert.match(root.textContent, /<img onerror=alert\(1\)>/);
  button('修改留言').click();
  assert.ok(consent().checked);
  button('移除配图').click();
  assert.ok(!consent().checked);
  consent().checked = true;
  text().value = '另一条';
  text().oninput();
  assert.ok(!consent().checked);
  status = 409;
  button('保存修改').click();
  await tick();
  assert.equal(calls[1].body.image_action, 'remove');
  assert.equal(calls[1].body.expected, page.mine.version);
  assert.ok(!calls[1].body.offline_consent);
  assert.match(root.textContent, /没有覆盖/);
  assert.equal(calls.length, 2);
  status = 0;
  button('重新读取留言').click();
  await tick();
  button('删除留言').click();
  assert.equal(calls.length, 2);
  window.confirm = () => true;
  button('删除留言').click();
  await tick();
  assert.deepEqual(calls[2], {method: 'DELETE', body: {revision: page.revision, expected: 'a'.repeat(32)}});
  assert.ok(!consent().checked);
  status = 403;
  text().value = '迟来的留言';
  text().oninput();
  button('发表留言').click();
  await tick();
  page.sealed = true;
  button('重新读取留言').click();
  await tick();
  assert.match(root.textContent, /已封存/);
  assert.doesNotMatch(root.textContent, /另行发布/);
  assert.match(root.textContent, /纪念品/);
  assert.ok(!text() && !consent() && !button('删除留言') && !button('修改留言'));
  const late = new Element('section');
  window.YearbookViews.E02(late, {}, ui);
  control.abort();
  await tick();
  assert.doesNotMatch(late.textContent, /已封存/);
}

async function testSummary() {
  require('../webapp/static/yb-keepsakes.js');
  const {resolveObjectURL} = require('node:buffer');
  let enter;
  global.IntersectionObserver = class {
    constructor(callback) { this.callback = callback; }
    observe() { enter = () => this.callback([{isIntersecting: true}]); }
    disconnect() {}
  };
  const fields = [{key: 'messages', label: '发言量'}, {key: 'days', label: '活跃天数'},
    {key: 'characters', label: '字数'}, {key: 'stickers', label: '表情包'}];
  const items = [
    {kind: 'card', chapter: 'B14', label: '个人年度总结图', templates: ['精装年鉴', '纪念票根', '万家灯火'],
      titles: ['目录旧称号'], fields, export_url: '/card', mime: 'image/png'},
    {kind: 'report', chapter: 'B14', label: '个人报告收藏版', mime: 'application/pdf'},
    {kind: 'page', chapter: 'B14', label: '旧单页', mime: 'image/png'},
    {kind: 'poster', label: '词云', mime: 'image/png', export_url: '/words'},
    {kind: 'poster', label: '群聊', mime: 'image/png', export_url: '/group'}
  ];
  for (const key of ['B14', 'T07']) {
    const root = new Element('section');
    const calls = [], saved = [];
    const control = new AbortController();
    const card = key === 'B14' ? items[0] : {...items[0], titles: [], fields: []};
    const image = () => root.nodes().find(el => el.tag === 'img');
    let content = 'PNG-A';
    const ui = {
      signal: control.signal,
      el: (...args) => {
        const el = new Element(...args);
        if (el.tag === 'img') el.decode = async () => {};
        return el;
      },
      button: (name, fn, cls) => Object.assign(new Element('button', cls, name), {onclick: fn}),
      request: async () => ({items: [card, ...items.slice(1)]}),
      file: async url => {
        calls.push(Object.fromEntries(new URL(url, 'https://example.org').searchParams));
        return new Blob([content], {type: 'image/png'});
      },
      save: (blob, name) => saved.push({blob, name})
    };
    for (let n = 1; n <= 13; n++) window.YearbookViews.keepsakes(root, `B${String(n).padStart(2, '0')}`, ui);
    assert.equal(root.nodes().length, 1);
    window.YearbookViews[key](root, {}, ui);
    await tick();
    assert.match(root.textContent, /个人年度总结图/);
    assert.doesNotMatch(root.textContent, /我的 2026 ·|选择版式/);
    assert.equal(root.textContent.includes('14 / 14'), key === 'B14');
    assert.ok(root.nodes().some(el => el.tag === 'fieldset' && el['aria-label'] === '总结图版式'));
    assert.match(root.textContent, /分享后无法远程收回/);
    assert.match(root.textContent, /保存个人报告收藏版 · PDF/);
    if (key === 'T07') {
      assert.match(root.textContent, /纪念海报 · PNG词云群聊/);
      assert.ok(root.nodes().some(el => el.textContent === '词云' && el['aria-label'] === '保存词云 · PNG'));
    }
    assert.doesNotMatch(root.textContent, /旧单页|本页分享图|单页分享图|年度称号|目录旧称号/);
    assert.ok(!root.nodes().some(el => el.tag === 'select'));
    const buttons = name => root.nodes().filter(el => el.tag === 'button' && el.textContent === name);
    const [save] = buttons('保存年度总结图');
    assert.equal(buttons('保存年度总结图').length, 1);
    assert.ok(save.disabled && !calls.length);
    enter();
    await tick();
    const all = card.fields.map(field => field.key).join(',');
    assert.deepEqual(calls, [{template: '精装年鉴', fields: all}]);
    assert.match(image().alt, /精装年鉴/);
    assert.doesNotMatch(image().alt, /目录旧称号/);
    const controls = root.nodes().filter(el => el.type === 'checkbox');
    assert.equal(controls.length, card.fields.length);
    buttons('纪念票根')[0].click();
    await tick();
    assert.deepEqual(calls.at(-1), {template: '纪念票根', fields: all});
    assert.match(image().alt, /纪念票根/);
    for (const input of controls) {
      input.checked = false;
      input.onchange();
      assert.ok(save.disabled);
      assert.deepEqual(calls.at(-1), {template: '纪念票根', fields: controls.filter(c => c.checked).map(c => c.value).join(',')});
    }
    buttons('万家灯火')[0].click();
    await tick();
    assert.match(image().alt, /万家灯火.*不展示统计数字/);
    const original = image(), count = calls.length;
    content = 'PNG-B'; // 佩戴变化，字节数相同也不能静默保存另一张图。
    save.click();
    await tick();
    assert.equal(saved.length, 0);
    assert.equal(resolveObjectURL(original.src), undefined);
    assert.equal(await resolveObjectURL(image().src).text(), content);
    assert.match(root.textContent, /已更新.*核对.*再点/);
    save.click();
    await tick();
    assert.equal(calls.length, count + 2);
    for (const query of calls.slice(-3)) assert.deepEqual(query, {template: '万家灯火', fields: ''});
    assert.equal(saved.length, 1);
    assert.equal(saved[0].name, '我的2026-万家灯火');
    assert.equal(await saved[0].blob.text(), content);
    assert.doesNotMatch(root.textContent, /已更新.*核对.*再点/);
    save.click();
    await Promise.resolve(); // 文件已返回，字节比较还未完成时切版。
    buttons('精装年鉴')[0].click();
    await tick();
    assert.equal(saved.length, 1);
    assert.match(image().alt, /精装年鉴/);
    assert.ok(!save.disabled);
    control.abort();
    assert.ok(!image());
  }
}

test().then(testSummary).then(() => console.log('E02/B14/T07: wall, single summary and report passed'))
  .catch(error => { console.error(error); process.exitCode = 1; });
