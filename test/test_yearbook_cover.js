// V01 / ON-11：封面直达二级目录，保留尾声只消费本版的合成章节。
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

class Node extends EventTarget {
  constructor(tag, cls = "", text = "") {
    super();
    this.tag = tag;
    this.className = cls;
    this.text = text;
    this.children = [];
    this.isConnected = true;
    this.classList = {add: name => { this.className += " " + name; }};
    this.style = {setProperty: (k, v) => { this.style[k] = v; }};
    this.clientWidth = 320;
    this.offsetWidth = 220;
    this.offsetLeft = 50;
  }
  set innerHTML(_) { assert.fail("不接受原始 HTML"); }
  set textContent(value) { this.text = value; }
  get textContent() { return this.text + this.children.map(n => n.textContent).join(""); }
  setAttribute(key, value) { this[key] = value; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  get childElementCount() { return this.children.length; }
  focus() { Node.focus = this; }
  scrollIntoView() { Node.top = this; }
  all(tag) { return this.children.flatMap(n => [...(n.tag === tag ? [n] : []), ...n.all(tag)]); }
  click(label) {
    const button = this.all("button").find(n => n.textContent === label);
    assert.ok(button, label);
    if (!button.disabled) button.onclick({currentTarget: button});
    return button;
  }
}

const window = {YearbookViews: {A01: true}, matchMedia: () => ({matches: reduced})};
const source = fs.readFileSync("webapp/static/yb-cover.js", "utf8");
vm.runInNewContext(source, {window});
const views = window.YearbookViews;
assert.equal(views.A01, true);
const root = new Node("section");
const media = i => "/api/yearbook/2026/media/" + i.toString(16).padStart(32, "0");
const clip = "c".repeat(32), caption = "<script>不是标记</script>";
const edition = {chapters: ["00", "01", "02", "A01", "A08", "B01", "B14", "C01", "D00", "E01", "E02", "T07"]};
const data = {blocks: [
  {key: "members", items: [
    ...Array.from({length: 41}, (_, i) => ({label: i ? "同名" : "很长的昵称".repeat(120), image: media(i)})),
    {label: "无头像", image: ""}
  ]},
  {key: "facts", items: [
    {key: "messages", label: "群友发言", value: "782301"}, {key: "days", label: "覆盖日期", value: "332"},
    {key: "first", label: "本期首条发言", value: "01月02日 03:04"},
    {key: "cutoff", label: "统计截止", value: "2026年12月29日 11:02:03"}
  ]},
  {key: "moments", items: [{label: caption, clip}, {label: "无回放"}]}
]};
const controller = new AbortController();
let reduced = false, replay;
const navigation = [], images = [];
const ui = {
  edition, signal: controller.signal,
  el: (...args) => new Node(...args),
  stat: (...args) => new Node(...args),
  button: (text, onclick, css) => Object.assign(new Node("button", css, text), {onclick}),
  go: key => navigation.push(key), replay: (key, source) => { replay = {key, source}; },
  image: (node, url) => { assert.equal(node.src, undefined); images.push(url); }
};
function render(key, content = data) {
  root.replaceChildren();
  views[key](root, content, ui);
}
const finish = (book, animationName) => book.dispatchEvent(Object.assign(new Event("animationend"), {animationName}));
render("00");
assert.match(root.textContent, /不知不觉，\s*又聊了一年。/);
assert.doesNotMatch(root.textContent, /往回翻翻|说不定有句/);
assert.equal(root.all("img")[0].src, "/static/yearbook-logo.png");
assert.deepEqual(root.all("button").map(n => n.textContent), ["开始阅读"]);
assert.equal(views["01"], undefined);
root.click("开始阅读");
const book = root.all("div").find(n => n.className === "yb-cover-book");
assert.ok(book.style["--fit"] < 1);
assert.match(book.textContent, /目录/);
assert.deepEqual(images, []);
finish(book, "yb-cover-hinge");
assert.deepEqual(navigation, []);
finish(book, "yb-cover-lift");
assert.deepEqual(navigation, ["02"]);
reduced = true;
render("00");
root.click("开始阅读");
assert.deepEqual(navigation.splice(0), ["02", "02"]);
assert.deepEqual(images, []);

render("02");
assert.doesNotMatch(root.textContent, /序章|扉页|群聊生命体征/);
for (const label of ["我们的 2026", "我的 2026", "小埃的 2026", "年度回忆挑战", "写在最后", "纪念品收藏页"]) root.click(label);
assert.deepEqual(navigation.splice(0), ["A01", "B01", "C01", "D00", "E01", "T07"]);
assert.equal(root.all("summary")[0].textContent, "");
assert.equal(root.all("summary")[0]["aria-label"], "我们的 2026的章节");
root.click("表情包博物馆");
assert.equal(navigation.pop(), "A08");
const index = root.all("details").find(n => n.textContent.startsWith("全部章节索引"));
assert.deepEqual(index.all("button").map(n => n.textContent.slice(0, 3).trim()), edition.chapters.filter(k => !["01", "02"].includes(k)));
assert.match(index.textContent, /B14\s+个人年度总结图/);
render("E01");
assert.equal(root.all('h2')[0].textContent, '今年辛苦了，现在可以休息一下哦');
assert.match(root.textContent, /写在最后/);
assert.doesNotMatch(root.textContent, /无回放|小埃/);
assert.equal(root.all("img").length, 20);
const sourceButton = root.click(caption);
assert.equal(replay.key, clip);
assert.equal(replay.source, sourceButton);
root.click("下一组");
root.click("下一组");
assert.equal(root.all("img").length, 1);
assert.deepEqual(images, Array.from({length: 41}, (_, i) => media(i)));
root.click("上一组");
assert.match(root.textContent, /2 \/ 3/);
root.click("去留言墙");
assert.equal(navigation.pop(), "E02");
render("E01", {});
assert.equal(root.all("img").length, 0);
assert.doesNotMatch(root.textContent, /回放/);
reduced = false;
render("00");
root.click("开始阅读");
controller.abort();
finish(root.all("div").find(n => n.className === "yb-cover-book"), "yb-cover-lift");
assert.deepEqual(navigation, []);
console.log("yearbook cover: OK");
