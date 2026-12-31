// 展柜名次来自全量统计；未满月说明只在月度内容旁出现。
const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const vm = require('node:vm');

class Element {
  constructor(tag, cls = '', text = '') { Object.assign(this, {tag, cls, text, children: [], style: {}, dataset: {}}); }
  setAttribute(k, v) { this[k] = v; }
  add(option) { this.children.push(option); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  get firstChild() { return this.children[0]; }
  get textContent() { return this.text + this.children.map(n => n.textContent).join(''); }
  find(cls) { return this.cls === cls ? this : this.children.map(n => n.find(cls)).find(Boolean); }
}

const window = {};
vm.runInNewContext(fs.readFileSync('webapp/static/yb-museum.js', 'utf8'), {
  window, ResizeObserver: class {}, Option: Element,
});
const cutoff = '12 月截至 29 日 17:26:34，未满整月。';
const item = {label: '藏品 0001', values: [3, 2, 2, 4], tags: []};
const cabinet = ['uses', 'people', 'days', 'span'].map((key, i) => ({key, items: [
  {...item, key: String(i+2)}, {...item, key: String(i+2)},
]}));
const halls = {key: 'halls', items: [{label: '镇馆之宝', value: '2'}]};
const wall = {key: 'wall', title: '代表墙', items: [{value: '12 月 · 3 次'}]};
const champions = {...wall, key: 'champions', title: '月度冠军'};
const detail = [{key: 'exhibit', items: [item]},
  {key: 'trend', title: '每月发送次数', items: [{values: Array(12).fill(3)}]}];

function render(key, blocks, partialMonth = cutoff) {
  const root = new Element('section');
  window.YearbookViews[key](root, {blocks}, {
    partialMonth, signal: new AbortController().signal, image() {},
    el: (...args) => new Element(...args),
    stat: (...args) => new Element(...args),
    button: (text, onclick, cls) => Object.assign(new Element('button', cls, text), {onclick}),
  });
  return root.firstChild;
}

test('四个展柜排序保留并列和不可见藏品留下的名次', () => {
  const front = render('A08', [halls, ...cabinet]);
  assert.doesNotMatch(front.textContent, /文化篇|收藏展|点小图|点大图/);
  front.find('yb-museum-tabs').children.forEach((tab, i) => {
    tab.onclick();
    const ranks = front.find('yb-museum-tray').children.map(tile => tile.firstChild.text);
    assert.deepEqual(ranks, [`0${i+2}`, `0${i+2}`]);
  });
});

test('展柜和单件详情使用原尺寸上限，仍允许手动放大', () => {
  for (const view of [render('A08', [halls, ...cabinet]), render('T05', detail)]) {
    assert.equal(view.find('yb-museum-zoom').dataset.zoomBase, 'natural');
  }
});

test('代表墙和冠军共用一次说明，说明紧邻首个非空月度区块', () => {
  for (const monthly of [[wall, champions], [wall], [{...wall, items: []}, champions]]) {
    const front = render('A08', [halls, ...cabinet, ...monthly]);
    const grid = front.find('yb-museum-months');
    assert.equal(front.children[front.children.indexOf(grid)-1].text, cutoff);
    assert.equal(front.textContent.split(cutoff).length, 2);
  }
  assert(!render('A08', [halls, ...cabinet]).textContent.includes(cutoff));
  assert(!render('A08', [halls, ...cabinet, wall], '').textContent.includes(cutoff));
});

test('详情在趋势图外显示共享截止说明，完整月不显示', () => {
  const custom = '8 月截至 1 日 08:00:00，未满整月。';
  const view = render('T05', detail, custom);
  const chart = view.find('yb-museum-trend');
  assert.equal(view.children[view.children.indexOf(chart)-1].text, custom);
  assert.equal(view.textContent.split(custom).length, 2);
  assert(!render('T05', detail, '').textContent.includes('未满整月'));
});
