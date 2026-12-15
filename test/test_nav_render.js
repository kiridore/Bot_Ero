// 最小 DOM stub 验证 nav.js 注入逻辑（路径分区导航）
// 样式归位 base.css：nav.js 只注入 DOM，.site-nav 规则在共享层且无硬编码色值
const fs = require("fs");
let inserted = null;
let headTouched = false;

global.location = { hostname: "littlero.tech", pathname: "/profile/checkin" };
global.document = {
  createElement(tag) {
    return { tagName: tag, textContent: "", className: "", innerHTML: "", attributes: {}, setAttribute(k, v) { this.attributes[k] = v; } };
  },
  head: { appendChild() { headTouched = true; } },
  body: { insertBefore(n) { inserted = n; } },
};
const navSrc = fs.readFileSync("core/web/static/nav.js", "utf8");
eval(navSrc);

const checks = [];
checks.push(["nav 已注入", inserted !== null && inserted.tagName === "nav"]);
checks.push(["nav 类名", inserted && inserted.className === "site-nav"]);
checks.push(["不注入内联样式", !headTouched && !navSrc.includes("createElement(\"style\")")]);

const baseCss = fs.readFileSync("core/web/static/base.css", "utf8");
checks.push(["base.css 含 .site-nav 规则", baseCss.includes(".site-nav {") && baseCss.includes(".site-nav a.active")]);
checks.push(["nav 样式块无硬编码色值", (() => {
  const start = baseCss.indexOf("/* —— 顶部导航条");
  const end = baseCss.indexOf(".toolbar {", start);
  if (start < 0 || end <= start) return false;
  return !/#[0-9a-fA-F]{3,8}\b/.test(baseCss.slice(start, end));
})()]);

checks.push(["含主页入口", inserted && inserted.innerHTML.includes("littlero.tech")]);
checks.push(["当前分区高亮", inserted && inserted.innerHTML.includes('class="active"') && inserted.innerHTML.includes('href="/profile"')]);
checks.push(["含全部分区", inserted && ["/gallery", "/trpg", "/guestbook", "/profile/schedule", "/activities"].every((p) => inserted.innerHTML.includes('href="' + p + '"'))]);
// 跑团只保留一个顶层入口，跑团记录在页内页签里切换
checks.push(["跑团入口唯一", inserted && (inserted.innerHTML.match(/href="\/trpg"/g) || []).length === 1]);
checks.push(["顶层不再有跑团记录", inserted && !inserted.innerHTML.includes('href="/trpg/records"')]);

let fail = 0;
for (const [name, ok] of checks) {
  console.log(`${ok ? "ok" : "FAIL"} - ${name}`);
  if (!ok) fail++;
}
process.exit(fail ? 1 : 0);
