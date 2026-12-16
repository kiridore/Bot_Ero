// 共享灯箱关闭时序行为验证（最小 DOM stub）
// 关闭须等待灯箱自身 transitionend（不再用短于过渡时长的定时器）；子元素事件不截断；
// reduced-motion 立即移除；关闭途中重开不误删新灯箱。
const fs = require("fs");

function makeEl(tag) {
  const classes = new Set();
  const listeners = {};
  const el = {
    tagName: String(tag).toUpperCase(),
    children: [],
    parentNode: null,
    textContent: "",
    alt: "",
    src: "",
    ontouchstart: undefined,
    ontransitionend: null, // 浏览器里有该属性（null），close 据此选择过渡路径
    classList: {
      add(...cs) { cs.forEach((c) => classes.add(c)); },
      remove(...cs) { cs.forEach((c) => classes.delete(c)); },
      contains(c) { return classes.has(c); },
    },
    set className(v) {
      classes.clear();
      String(v).split(/\s+/).filter(Boolean).forEach((c) => classes.add(c));
    },
    get className() { return [...classes].join(" "); },
    setAttribute() {},
    getAttribute() { return null; },
    appendChild(c) { c.parentNode = el; el.children.push(c); return c; },
    append(...cs) { cs.forEach((c) => el.appendChild(c)); },
    removeChild(c) {
      const i = el.children.indexOf(c);
      if (i >= 0) { el.children.splice(i, 1); c.parentNode = null; }
    },
    addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
    removeEventListener(type, fn) {
      const a = listeners[type] || [];
      const i = a.indexOf(fn);
      if (i >= 0) a.splice(i, 1);
    },
    emit(type, ev) { (listeners[type] || []).slice().forEach((fn) => fn(ev || { target: el })); },
  };
  return el;
}

const body = makeEl("body");
let reduced = false;

global.document = {
  createElement: (tag) => makeEl(tag),
  body,
  addEventListener() {},
};
global.window = {
  matchMedia: () => ({ matches: reduced }),
};
global.requestAnimationFrame = (fn) => fn();

eval(fs.readFileSync("core/web/static/lightbox.js", "utf8"));
const lb = window.GalleryLightbox;

let fail = 0;
function check(name, ok) { console.log(`${ok ? "ok" : "FAIL"} - ${name}`); if (!ok) fail++; }

// 1. 打开 → 隐藏类被移除（rAF 后可见）
lb.open("/img/a.png", "说明");
let overlay = body.children[body.children.length - 1];
check("打开后 overlay 在 body 中", overlay && overlay.classList.contains("lightbox"));
check("打开后 hidden 已移除", !overlay.classList.contains("hidden"));
const img = overlay.children[1].children[0]; // figure > img
check("overlay 内含 img", img && img.tagName === "IMG");

// 2. 关闭：加 closing；子元素 transitionend 不截断；自身 transitionend 才移除
lb.close();
check("关闭加 closing 类", overlay.classList.contains("closing"));
check("关闭后节点暂未移除（等过渡）", body.children.includes(overlay));
img.emit("transitionend", { target: img });
check("img 的 transitionend 不截断关闭", body.children.includes(overlay));
overlay.emit("transitionend", { target: overlay });
check("自身 transitionend 后移除节点", !body.children.includes(overlay));

// 3. reduced-motion：立即移除
reduced = true;
lb.open("/img/b.png", "");
const o2 = body.children[body.children.length - 1];
lb.close();
check("reduced-motion 下立即移除", !body.children.includes(o2));
reduced = false;

// 4. 关闭途中重开：旧灯箱的 transitionend 不误删新灯箱
lb.open("/img/c.png", "");
const o3 = body.children[body.children.length - 1];
lb.close();
lb.open("/img/d.png", "");
const o4 = body.children[body.children.length - 1];
check("重开后新旧灯箱并存（旧待淡出）", o3 !== o4 && body.children.includes(o3) && body.children.includes(o4));
o3.children[1].children[0].emit("load");
o3.children[1].children[0].emit("error");
check("旧图迟到的成功和失败都不能清掉新图加载态", o4.classList.contains("is-loading"));
o4.children[1].children[0].emit("load");
check("新图自己加载完成才解除占位", !o4.classList.contains("is-loading"));
o3.emit("transitionend", { target: o3 });
check("旧灯箱移除后新灯箱仍在", !body.children.includes(o3) && body.children.includes(o4));

// 5. 源码回归守卫：不再用 200ms 硬编码定时器删除
const src = fs.readFileSync("core/web/static/lightbox.js", "utf8");
check("lightbox.js 不再 setTimeout(..., 200)", !/setTimeout\([\s\S]*?,\s*200\s*\)/.test(src));
check("lightbox.js 使用 transitionend", src.includes("transitionend"));

process.exit(fail ? 1 : 0);
