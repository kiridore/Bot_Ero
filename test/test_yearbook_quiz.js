// D00 交互：请求只传当步键，网络中断不重放写操作，离开时不保存记录。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const script = fs.readFileSync('webapp/static/yb-quiz.js', 'utf8');
const tick = () => new Promise(resolve => setImmediate(resolve));

class Element {
  constructor(tag, cls = '', text = '') { Object.assign(this, {tag, cls, text, style: {}, children: [], isConnected: true}); }
  setAttribute(k, v) { this[k] = v; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  set textContent(t) { this.text = t; this.children = []; }
  get textContent() { return this.text + this.children.map(n => n.textContent).join(''); }
  getBoundingClientRect() { return {top: 25}; }
  focus() {}
  scrollIntoView() {}
  click() { if (!this.disabled) this.onclick({currentTarget: this}); }
  all() { return [this, ...this.children.flatMap(n => n.all())]; }
  button(text) {
    const b = this.all().find(n => n.tag === 'button' && n.textContent === text);
    assert(b, text + ': ' + this.textContent);
    return b;
  }
}

function setup(choice, count = 20) {
  const root = new Element('section'), controller = new AbortController();
  const calls = [], saved = [], window = {confirm: () => false};
  const state = {root, controller, calls, saved, window, reviews: [], current: null};
  vm.runInNewContext(script, {window, atob, Blob});
  const available = Array.from({length: 6}, (_, i) => ({kind: `D0${i}`, count: i === 5 ? count : 20}));
  const ui = {
    choice, signal: controller.signal,
    el: (...args) => new Element(...args), stat: (...args) => new Element(...args),
    button: (label, onclick, cls) => Object.assign(new Element('button', cls, label), {onclick}),
    save: (...args) => saved.push(args), replay: key => { state.clip = key; },
    async request(path, options = {}) {
      calls.push({path, ...options});
      if (state.error) throw state.error;
      if (path === '/edition') return {};
      if (path === '/challenges/current') {
        if (options.method === 'DELETE') { state.current = null; state.reviews = []; return {}; }
        return {available, current: state.current, reviews: [...state.reviews]};
      }
      if (path === '/challenges') {
        return state.current = {...options.body, prompt: '<b>不是HTML</b>', category: 'D03', game: 'a', step: 0,
          choices: [{key: 'k', text: '四月'}, {key: 'b', text: '五月'}]};
      }
      assert.equal(path, '/challenges/answer');
      assert.deepEqual({...options.body}, {game: 'a', step: state.current.step, choice: 'k'});
      const review = {category: 'D03', prompt: '猜月份', answer: '五月', chosen: '四月', correct: false,
                      trend: Array(12).fill(23), reveal: '这是解答', clip: ['c', '', '', 'later', 'd'][state.current.step]};
      state.reviews.push(review);
      const step = state.current.step + 1;
      state.current = step < state.current.size ? {...state.current, step} : null;
      return {review, current: state.current, title: '时光拾贝人', score_png_base64: 'YWJj',
              review_clips: state.current ? [] : ['c', 'later', '', 'later', 'd']};
    }
  };
  window.YearbookViews.D00(root, {key: 'D00'}, ui);
  return state;
}

(async () => {
  const none = setup('D05', 0);
  await tick();
  assert.match(none.root.textContent, /不答题也能看个人报告。你的记录还不够出题/);
  assert.doesNotMatch(none.root.textContent, /开始挑战/);
  const {root, calls, saved} = none;
  root.button('综合挑战').click();
  assert.match(root.textContent, /四类公共题轮流出，不含个人题/);
  assert.doesNotMatch(root.textContent, /回忆录 · 2026|选一场挑战|本局题量|选题方式/);
  assert.match(root.textContent, /猜月份难度/);
  assert.deepEqual(root.all().filter(n => n.tag === 'fieldset').map(n => n['aria-label'] || n.children[0].textContent),
    ['挑战类型', '选题方式', '本局题量', '猜月份难度']);
  assert.equal(root.button('10 题')['aria-pressed'], 'true');
  root.button('困难 · 十二选一').click();
  root.button('随机挑战').click();
  root.button('5 题').click();
  root.button('开始挑战').click();
  await tick();
  assert.deepEqual({...calls.at(-1).body}, {kind: 'D00', size: 5, mode: 'random', difficulty: 'hard'});
  assert.match(root.textContent, /<b>不是HTML<\/b>/);
  assert.doesNotMatch(root.textContent, /这是解答/);
  const btn = root.button('A四月');
  btn.click(); btn.click();
  await tick();
  assert.equal(calls.filter(r => r.path.endsWith('/answer')).length, 1);
  assert.match(root.textContent, /这是解答/);
  root.button('回到当时').click();
  assert.equal(none.clip, 'c');
  root.button('下一题').click();
  root.button('暂停挑战').click();
  root.button('放弃本局').click();
  assert(!calls.some(c => c.method === 'DELETE'));
  root.button('继续挑战').click();
  for (let i = 1; i < 5; i++) {
    root.button('下一题').click(); root.button('A四月').click(); await tick();
    if (i === 1) assert.doesNotMatch(root.textContent, /回到当时/);
  }
  root.button('查看成绩与复盘').click();
  const recap = root.all().filter(n => n.tag === 'details');
  assert.equal(recap.length, 5);
  recap[1].button('回到当时').click();
  assert.equal(none.clip, 'later');
  assert.doesNotMatch(recap[2].textContent, /回到当时/);
  recap[3].button('回到当时').click();
  assert.equal(none.clip, 'later');
  assert.match(root.textContent, /答对 0 \/ 5 题 · 时光拾贝人/);
  root.button('保存成绩单').click();
  await tick();
  assert.equal(saved[0][0].type, 'image/png');
  assert.equal(saved[0][0].size, 3);
  root.button('再来一局').click(); await tick();
  assert.doesNotMatch(root.textContent, /时光拾贝人/);

  const short = setup('D05', 6);
  await tick();
  assert(short.root.button('10 题').disabled && short.root.button('20 题').disabled);
  short.root.button('开始挑战').click(); await tick();
  short.error = new Error('network');
  short.root.button('A四月').click(); await tick();
  short.error = null;
  assert.match(short.root.textContent, /不会自动重交.*成绩单.*不能补领/);
  short.root.button('重新读取进度').click(); await tick();
  assert.equal(short.calls.at(-1).path, '/challenges/current');
  assert.equal(short.calls.filter(r => r.path.endsWith('/answer')).length, 1);
  short.window.confirm = () => true;
  short.root.button('放弃本局').click(); await tick();
  assert.equal(short.calls.at(-2).method, 'DELETE');
  assert.equal(short.calls.at(-2).body.game, 'a');
  const stale = setup(); stale.controller.abort(); await tick();
  assert.doesNotMatch(stale.root.textContent, /开始挑战/);
  console.log('ok: 年报挑战入口、可选档位、继续/放弃、双击、恢复、揭晓、复盘、保存与迟到响应');
})().catch(e => { console.error(e); process.exit(1); });
