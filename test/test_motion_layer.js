// 全站动效层静态/结构断言：motion.css / motion.js / base.css / nav.js 的约束与契约
const fs = require("fs");

const checks = [];
function check(name, ok) { checks.push([name, !!ok]); }

function stripComments(s) {
  return s.replace(/\/\*[\s\S]*?\*\//g, "");
}

const motionCss = stripComments(fs.readFileSync("core/web/static/motion.css", "utf8"));
const motionJs = fs.readFileSync("core/web/static/motion.js", "utf8");
const baseCss = fs.readFileSync("core/web/static/base.css", "utf8");
const navJs = fs.readFileSync("core/web/static/nav.js", "utf8");

// —— AC02 弹窗过渡 ——
check("dialog 基础态规则", /(^|\n)\s*dialog\s*\{/.test(motionCss));
check("dialog[open] 归位", motionCss.includes("dialog[open]"));
check("@starting-style 存在", motionCss.includes("@starting-style"));
check("allow-discrete 用于 overlay/display", motionCss.includes("overlay var(--motion-base) allow-discrete") && motionCss.includes("display var(--motion-base) allow-discrete"));
check("backdrop 过渡", motionCss.includes("dialog::backdrop") && motionCss.includes("dialog[open]::backdrop"));
check("dialog 过渡用 token", /dialog\s*\{[^}]*var\(--motion-base\)\s*var\(--ease\)/s.test(motionCss));

// —— AC02 揭示分档 ——
check("揭示 card 变体", motionCss.includes('[data-reveal="card"]') && motionCss.includes("@keyframes reveal-pop"));
check("揭示 row 变体", motionCss.includes('[data-reveal="row"]'));
check("揭示 section 变体", motionCss.includes('[data-reveal="section"]'));
check("缺省 reveal-in 保留", motionCss.includes("@keyframes reveal-in"));

// —— AC02 按压反馈用 scale 而非 transform ——
check("按压用独立 scale 属性", /scale:\s*0\.96\s*;/.test(motionCss));
check("按压不再用 transform: scale", !/transform:\s*scale\(0\.96\)/.test(motionCss));
for (const cls of [".tools-btn", ".tools-icon-btn", ".tools-icon-btn-sm", ".cal-nav-btn", ".weekday-btn", ".trpg-tab", ".forum-tag", ".tools-tag", ".weekly-pager-btn"]) {
  check(`按压选择器含 ${cls}`, motionCss.includes(cls + ":active") || motionCss.includes(cls + ":not(:disabled):active"));
}

// —— AC02 主题扩散 / 跨页顶栏 ——
check("主题扩散规则", motionCss.includes("html.theme-vt::view-transition-new(root)") && motionCss.includes("@keyframes theme-reveal"));
check("主题扩散用 clip-path + 变量", motionCss.includes("clip-path: circle(0 at var(--vt-x") && motionCss.includes("var(--vt-r"));
check("跨页顶栏命名视图元素", /html:not\(\.theme-vt\)\s*\.site-nav\s*\{[^}]*view-transition-name:\s*site-nav/.test(motionCss));
check("新页过渡时长用 --motion-base", /::view-transition-new\(root\)\s*\{[^}]*var\(--motion-base\)/.test(motionCss));

// —— AC02 加载脉动 ——
check("加载脉动样式", motionCss.includes(".motion-loading") && motionCss.includes("@keyframes motion-pulse"));

// —— AC02 清理死 API ——
check("motion.css 无 .entering", !motionCss.includes(".entering") && !motionCss.includes("motion-enter"));
check("motion.js 无 enter/stagger", !motionJs.includes("function enter") && !motionJs.includes("stagger"));
check("motion.js 暴露 loading", /loading:\s*loading/.test(motionJs) && motionJs.includes('toggle("motion-loading"'));
check("motion.js 保留 animateNumber", motionJs.includes("animateNumber: animateNumber"));

// —— AC02 关键帧属性白名单：只允许 opacity / transform / clip-path ——
{
  const allowed = new Set(["opacity", "transform", "clip-path"]);
  const bad = [];
  let i = 0;
  while (true) {
    const start = motionCss.indexOf("@keyframes", i);
    if (start < 0) break;
    const open = motionCss.indexOf("{", start);
    let depth = 0, end = open;
    for (let p = open; p < motionCss.length; p++) {
      if (motionCss[p] === "{") depth++;
      else if (motionCss[p] === "}") { depth--; if (depth === 0) { end = p; break; } }
    }
    const body = motionCss.slice(open, end);
    const re = /([a-z-]+)\s*:/g;
    let m;
    while ((m = re.exec(body))) {
      if (!allowed.has(m[1])) bad.push(m[1]);
    }
    i = end + 1;
  }
  check("新增关键帧只动 opacity/transform/clip-path", bad.length === 0);
  if (bad.length) console.log("  非白名单关键帧属性:", [...new Set(bad)].join(", "));
}

// —— AC02 reduced-motion 覆盖新增选择器 ——
{
  const idx = motionCss.lastIndexOf("@media (prefers-reduced-motion: reduce)");
  const block = idx >= 0 ? motionCss.slice(idx) : "";
  check("reduced-motion 块存在", idx >= 0);
  check("全站停用动画和过渡（包括后载页面规则）", /\*,\s*\*::before,\s*\*::after,\s*dialog::backdrop\s*\{[^}]*animation:\s*none !important;[^}]*transition:\s*none !important;/.test(block));
  for (const token of ["dialog::backdrop", "theme-vt", "navigation: none"]) {
    check(`reduced-motion 覆盖 ${token}`, block.includes(token));
  }
}

// —— AC06 指定样式文件无硬编码过渡时长 ——
{
  const files = ["core/web/static", "webapp/static"].flatMap(dir =>
    fs.readdirSync(dir).filter(f => /\.(css|html)$/.test(f)).map(f => dir + "/" + f)
  );
  const pages = files.filter(f => f.endsWith(".html"));
  check("覆盖全部 HTML 入口", pages.length >= 27);
  for (const f of pages) {
    const html = fs.readFileSync(f, "utf8").replace(/(\.(?:css|js))\?[^"]*"/g, '$1"');
    const theme = html.indexOf('<script src="/shared/theme.js"></script>');
    const base = html.indexOf('href="/shared/base.css"');
    check(f + " 同步主题先于 base，动效层已接入", theme >= 0 && theme < base &&
      html.includes('href="/shared/motion.css"') && html.includes('src="/shared/motion.js"'));
    for (const [, dir, name] of html.matchAll(/href="\/(shared|static)\/([^"?]+\.css)/g)) {
      const local = (dir === "shared" ? "core/web/static/" : "webapp/static/") + name;
      if (!fs.existsSync(local)) check(f + " 引用了不存在的 " + local, false);
    }
  }
  const hits = [];
  for (const f of files) {
    const css = stripComments(fs.readFileSync(f, "utf8"));
    const re = /transition\s*:([^;]*)/g;
    let m;
    while ((m = re.exec(css))) {
      if (/\d+(\.\d+)?m?s\b/.test(m[1])) hits.push(f + " → transition:" + m[1].trim());
    }
  }
  check("样式文件无硬编码 transition 时长", hits.length === 0);
  if (hits.length) console.log("  硬编码时长:", hits.join(" | "));
}

// —— AC07 图片加载淡入 ——
check("motion.js 捕获 load 监听", /addEventListener\(\s*"load"/.test(motionJs) && /,\s*true\s*\n?\s*\)/.test(motionJs));
check("motion.js 跳过灯箱图片", motionJs.includes('closest(".lightbox")'));
check("motion.js 接管时识别未完成图片", motionJs.includes("!el.complete") && motionJs.includes("pendingImages.add(el)"));
check("motion.js 淡入用 WAAPI", /img\.animate\(/.test(motionJs));
check("motion.js 时长/曲线读 token", motionJs.includes('getPropertyValue("--motion-fast")') && motionJs.includes('getPropertyValue("--ease")'));
check("motion.js 不写死时长字面量", !/duration:\s*\d+/.test(motionJs));

// —— AC05 导航样式归位 ——
check("base.css 含 .site-nav 规则", baseCss.includes(".site-nav {") && baseCss.includes(".site-nav a.active"));
check("nav.js 不注入 style", !navJs.includes('createElement("style")'));
{
  const start = baseCss.indexOf("/* —— 顶部导航条");
  const end = baseCss.indexOf(".toolbar {", start);
  check("nav 样式块无硬编码色值", start >= 0 && end > start && !/#[0-9a-fA-F]{3,8}\b/.test(baseCss.slice(start, end)));
}

// —— AC03 揭示语义值：全部调用点取值 ∈ {card,row,section} ——
{
  const dir = "webapp/static";
  const files = fs.readdirSync(dir).filter((f) => /\.(js|html)$/.test(f) && !f.endsWith(".min.js"));
  const bad = [];
  const all = [];
  const reAttr = /dataset\.reveal\s*=\s*("([^"]*)"|''|"")/g;
  const reHtml = /data-reveal(?:="([^"]*)"|(?=[\s>]))/g;
  for (const f of files) {
    const src = fs.readFileSync(dir + "/" + f, "utf8");
    let m;
    while ((m = reAttr.exec(src))) all.push({ f, v: m[2] || "" });
    while ((m = reHtml.exec(src))) all.push({ f, v: m[1] === undefined ? "" : m[1] });
  }
  for (const a of all) {
    if (!["card", "row", "section"].includes(a.v)) bad.push(`${a.f}: "${a.v}"`);
  }
  check(`reveal 语义值全部合法（共 ${all.length} 处）`, all.length >= 21 && bad.length === 0);
  if (bad.length) console.log("  非法取值:", bad.join(" | "));
}

let fail = 0;
for (const [name, ok] of checks) {
  console.log(`${ok ? "ok" : "FAIL"} - ${name}`);
  if (!ok) fail++;
}
process.exit(fail ? 1 : 0);
