// ON-04：指令趋势、分月计数就地说明群聊截止；提交日历使用各仓自己的证据。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Node extends EventTarget {
  constructor(tag, cls, text = '') {
    super();
    this.tag = tag;
    this.text = text;
    this.children = [];
    this.dataset = {};
    this.style = {setProperty() {}};
  }
  set textContent(text) { this.text = text; }
  get textContent() { return this.text + this.children.map(n => n.textContent).join(''); }
  get childElementCount() { return this.children.length; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(k, v) { this[k] = v; }
  all(tag) { return this.children.flatMap(n => [...(n.tag === tag ? [n] : []), ...n.all(tag)]); }
  button(label) { return this.all('button').find(n => n.textContent === label); }
}

const window = {};
vm.runInNewContext(fs.readFileSync('webapp/static/yb-bot.js', 'utf8'), {window});
const partial = '12 月截至 29 日 17:26:34，未满整月。';
function render(key, blocks, partialMonth = partial) {
  const root = new Node('main');
  window.YearbookViews[key](root, {key, blocks}, {
    partialMonth, el: (...args) => new Node(...args), stat: (...args) => new Node(...args),
    button: (text, click, cls) => Object.assign(new Node('button', cls, text), {click})
  });
  return root;
}

const growth = render('C03', [
  {key: 'code', title: '程序代码', items: [{label: '新增', value: '7 行'}, {label: '删除', value: '3 行'}]},
  {key: 'scale', title: '规模', items: [{label: '测试', value: '8 行'}]}
]);
const [detail] = growth.all('details');
assert.ok(!detail.open);
assert.doesNotMatch(growth.textContent, /小埃的 2026|展开技术细节/);
assert.match(growth.textContent, /新增7 行删除3 行/);
assert.doesNotMatch(detail.textContent, /新增7 行|删除3 行/);
assert.match(detail.textContent, /测试8 行/);

const work = [
  {key: 'ranks', items: [{tags: ['日常'], label: '日常', values: [1, 1, 1, ...Array(11).fill(null), 2]}]},
  {key: 'months', title: '按月', items: [{label: '12月', values: [2, 3]}]},
  {key: 'days', title: '按日', items: [{label: '2026-12-29', values: [2, 3]}]}
];
const page = render('C02', work);
assert.ok(page.all('details')[0].textContent.includes(partial));
const chart = page.all('section')[1];
assert.match(chart.textContent, /指令与群聊消息/);
assert.ok(chart.textContent.includes(partial));
chart.button('按日').click();
assert.ok(!chart.textContent.includes(partial));
chart.button('按月').click();
assert.ok(chart.textContent.includes(partial));
assert.doesNotMatch(render('C02', work, '').textContent, /未满整月|undefined/);

const calendar = render('C03', [{key: 'calendar', title: 'App · 提交与群聊', note: '仓库截至 12 月 16 日',
  items: [{label: '2026-12-17', values: [null, 7]}]}]);
assert.match(calendar.textContent, /仓库截至 12 月 16 日/);
assert.ok(!calendar.textContent.includes(partial));
assert.match(calendar.button('17')['aria-label'], /提交次数 未覆盖 · 群友发言 7 条/);
assert.equal(calendar.button('17').dataset.tone, 'none');
calendar.button('群友发言').click();
assert.match(calendar.textContent, /颜色越深，群友发言越多。记录不满一天也按实际数量算，斜线表示未覆盖。/);
assert.equal(calendar.button('17').dataset.tone, '4');
