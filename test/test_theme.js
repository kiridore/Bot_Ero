// theme.js 行为验证：<head> 同步加载时依 localStorage 设置 <html data-theme>；
// 非法值回退默认（无属性）；BoteroTheme.get/set 读写 localStorage；
// set() 在支持 View Transitions 且非 reduced-motion 时经 startViewTransition 圆形扩散，
// 否则同步应用（旧路径）。
const fs = require("fs");

function makeEnv(stored, opts) {
  const o = opts || {};
  const store = { value: stored };
  const calls = { set: [], remove: 0 };
  const props = {};
  const classes = new Set();
  const env = {
    documentElement: {
      dataset: {},
      style: {
        setProperty(k, v) { props[k] = v; },
        removeProperty(k) { delete props[k]; },
      },
      classList: {
        add(c) { classes.add(c); },
        remove(c) { classes.delete(c); },
        contains(c) { return classes.has(c); },
      },
    },
  };
  const doc = { documentElement: env.documentElement };
  if (o.pointer) {
    doc._listeners = {};
    doc.addEventListener = function (type, fn) { doc._listeners[type] = fn; };
  }
  const vt = { calls: 0, hadClass: false, cb: null };
  if (o.viewTransition) {
    doc.startViewTransition = function (cb) {
      vt.calls++;
      vt.hadClass = classes.has("theme-vt");
      vt.cb = cb;
      // 模拟真实浏览器：回调异步执行（旧快照捕获之后）
      const finished = Promise.resolve().then(function () { cb(); });
      return { finished };
    };
  }
  global.localStorage = {
    getItem: (k) => (k === "botero_theme" ? store.value : null),
    setItem: (k, v) => { if (k === "botero_theme") { store.value = v; calls.set.push(v); } },
    removeItem: (k) => { if (k === "botero_theme") { store.value = null; calls.remove++; } },
  };
  global.document = doc;
  global.window = { innerWidth: 800, innerHeight: 600 };
  if (o.reduced) {
    global.window.matchMedia = () => ({ matches: true });
  } else if (o.matchMedia) {
    global.window.matchMedia = () => ({ matches: false });
  }
  return { store, calls, props, classes, doc, vt };
}

let fail = 0;
function check(name, ok) { console.log(`${ok ? "ok" : "FAIL"} - ${name}`); if (!ok) fail++; }

const src = fs.readFileSync("core/web/static/theme.js", "utf8");

(async () => {
  // 1. 预存 dark → 首帧前已设置 data-theme
  {
    const { store } = makeEnv("dark");
    eval(src);
    check("预存 dark → <html data-theme=dark>", global.document.documentElement.dataset.theme === "dark");
    check("get() 返回 dark", window.BoteroTheme.get() === "dark");
  }

  // 2. 无记录 / 非法值 → 无属性、get() 回退 ""
  for (const v of [null, "neon"]) {
    makeEnv(v);
    eval(src);
    check(`预存 ${v} → 无 data-theme 属性`, !("theme" in global.document.documentElement.dataset));
    check(`预存 ${v} → get() 为 ""`, window.BoteroTheme.get() === "");
  }

  // 3. set("mono") → 属性 + localStorage 写入
  {
    const { store, calls } = makeEnv(null);
    eval(src);
    window.BoteroTheme.set("mono");
    check("set(mono) → <html data-theme=mono>", global.document.documentElement.dataset.theme === "mono");
    check("set(mono) → localStorage=mono", store.value === "mono" && calls.set.length === 1);
  }

  // 4. set("") → 清属性 + removeItem
  {
    const { store, calls } = makeEnv("dark");
    eval(src);
    window.BoteroTheme.set("");
    check("set(\"\") → 属性清除", !("theme" in global.document.documentElement.dataset));
    check("set(\"\") → removeItem 调用", calls.remove === 1 && store.value === null);
  }

  // 5. set 非法值 → 按默认处理且不写盘
  {
    const { store } = makeEnv(null);
    eval(src);
    window.BoteroTheme.set("neon");
    check("set(neon) → 无属性", !("theme" in global.document.documentElement.dataset));
    check("set(neon) → 不写 localStorage", store.value === null);
  }

  // 6. 支持 View Transitions 且非 reduced → 圆形扩散（callback 异步应用主题，结束清理）
  {
    const { store, props, classes, doc, vt } = makeEnv(null, { viewTransition: true, matchMedia: true, pointer: true });
    eval(src);
    const pointerdown = (doc._listeners || {}).pointerdown;
    check("VT: 已挂 pointerdown 捕获监听", typeof pointerdown === "function");
    pointerdown({ clientX: 30, clientY: 40 });
    window.BoteroTheme.set("dark");
    check("VT: 调用 startViewTransition", vt.calls === 1);
    check("VT: 过渡开始前已加 theme-vt 类", vt.hadClass === true);
    check("VT: 圆心变量写入", props["--vt-x"] === "30px" && props["--vt-y"] === "40px" && /^\d+(\.\d+)?px$/.test(props["--vt-r"] || ""));
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
    check("VT: 主题已应用", global.document.documentElement.dataset.theme === "dark");
    check("VT: localStorage 写入", store.value === "dark");
    check("VT: 过渡结束移除 theme-vt 类", !classes.has("theme-vt"));
    check("VT: 圆心变量清理", !("--vt-x" in props) && !("--vt-y" in props) && !("--vt-r" in props));
  }

  // 7. reduced-motion → 同步路径，不调用 startViewTransition
  {
    let called = 0;
    const { store, classes } = makeEnv(null, { reduced: true });
    global.document.startViewTransition = function () { called++; return { finished: Promise.resolve() }; };
    eval(src);
    window.BoteroTheme.set("mono");
    check("reduce: 同步应用主题", global.document.documentElement.dataset.theme === "mono" && store.value === "mono");
    check("reduce: 不调用 startViewTransition", called === 0 && !classes.has("theme-vt"));
  }

  process.exit(fail ? 1 : 0);
})();
