// 在独立上下文执行真实 motion.js；样式变量读取正式 base.css。
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const script = fs.readFileSync("core/web/static/motion.js", "utf8");
const css = fs.readFileSync("core/web/static/base.css", "utf8");

function fixture(skip) {
  const observed = [], animations = [], events = {}, root = new Set();
  let mutate, intersect;
  class IntersectionObserver {
    constructor(cb, opts) {
      assert.equal(opts.rootMargin, "0px 0px 25% 0px");
      intersect = cb;
    }
    observe(el) { observed.push(el); }
    unobserve() {}
  }
  class MutationObserver {
    constructor(cb) { mutate = cb; }
    observe() {}
  }
  const context = {
    document: {
      documentElement: { classList: root },
      querySelectorAll: () => [],
      addEventListener(name, cb, capture) { assert.ok(capture); events[name] = cb; },
    },
    getComputedStyle: () => ({ getPropertyValue: key => css.split(key + ":")[1].split(";")[0].trim() }),
    matchMedia: () => ({ matches: skip === "reduce" }),
    IntersectionObserver, MutationObserver,
  };
  context.window = context;
  delete context[skip];
  vm.runInNewContext(script, context);
  function node(tag = "ARTICLE") {
    const classes = new Set();
    return {
      tagName: tag, nodeType: 1, isConnected: true,
      classList: { add: v => classes.add(v), contains: v => classes.has(v) },
      style: { setProperty(key, val) { this[key] = val; } },
      getAttribute() { return this.delay; },
      hasAttribute: key => key === "data-reveal" && tag === "ARTICLE",
      querySelectorAll: () => [],
      closest() { return this.lightbox; },
      animate(frames, opts) { animations.push({ frames, opts }); },
    };
  }
  return { root, observed, animations, events, node, intersect,
    add: (...nodes) => mutate(nodes.map(el => ({ addedNodes: [el] }))) };
}

for (const skip of ["reduce", "IntersectionObserver", "MutationObserver"]) {
  assert.equal(fixture(skip).root.has("js-motion"), false, skip + " 退化时正文不能隐藏");
}
const f = fixture();
assert.ok(f.root.has("js-motion"));
const group = f.node("SECTION");
const cards = Array.from({ length: 12 }, () => f.node());
group.querySelectorAll = () => cards;
cards.forEach(c => { c.parentElement = group; });
f.add(group, ...cards);
assert.deepEqual(f.observed, cards);
const delay = el => el.style["--reveal-delay"];
assert.deepEqual(cards.map(delay), ["0ms", "24ms", "48ms", ...Array(9).fill("72ms")]);
const first = f.node(), explicit = f.node();
explicit.delay = "42";
f.add(cards[0], first, explicit);
assert.equal(f.observed.length, 14);
assert.equal(delay(first), "0ms");
assert.equal(delay(explicit), "42ms");
f.intersect([{ target: first, isIntersecting: true }]);
assert.ok(first.classList.contains("revealed"));

const [fresh, cached, failed, box] = Array.from({ length: 4 }, () => f.node("IMG"));
cached.complete = true;
box.lightbox = true;
f.add(fresh, cached, failed, box);
f.events.error({ target: failed });
for (const target of [fresh, fresh, cached, failed, box]) {
  target.complete = true;
  f.events.load({ target });
}
assert.equal(f.animations.length, 1);
assert.equal(f.animations[0].opts.duration, 150);
assert.equal(f.animations[0].frames[0].opacity, 0);
console.log("ok - 12 张嵌套卡片只观察一次；独立批次与显式延迟、图片成功/缓存/失败/灯箱、无观察器和减少动效均通过");
