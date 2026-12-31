// AC-11：只用合成统计、片段与帧，执行与浏览器相同的页面脚本。
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const html = fs.readFileSync("webapp/yearbook/reader.html", "utf8");
const script = fs.readFileSync("webapp/static/yearbook.js", "utf8");
const authScript = fs.readFileSync("core/web/static/auth.js", "utf8");
const tick = () => new Promise(resolve => setImmediate(resolve));
const id = n => n.toString(16).padStart(32, "0");
const api = "/api/yearbook/2026/";
const media = n => `${api}media/${id(n)}`;
const stamp = Date.parse("2026-12-29T09:26:34Z");
const hostile = "<script>throw 1</script>" + "很长的消息\n".repeat(180);
const clip = {id: id(10), label: "暮色"};
const day = {day: "2026-12-28", partial: false, has_gap: false, messages: 20, speakers: 5, clips: []};
const last = {...day, day: "2026-12-29", partial: true, has_gap: true, clips: [clip]};
const message = {id: id(1), nickname: "同名", avatar: media(1), ms: stamp, is_me: false,
  break_before: false, parts: [{kind: "text", text: hostile}]};
const movie = {kind: "image", thumb: media(2), media: media(3), animated: true};
const replay = {id: clip.id, revision: id(9), highlights: [id(2), id(5)], messages: [message,
  {...message, id: id(2), avatar: null, is_me: true, break_before: true, parts: [
    {kind: "reply", target: id(1)}, {kind: "reply", target: id(5), text: "片段之外"},
    {kind: "face", text: "[微笑]"}, {kind: "at", text: "@同名"}, {kind: "missing"}, movie,
    ...["https://invalid/", "/other", media(2) + "?x", media(2) + "/..", media(2) + "#frag"]
      .map(media => ({kind: "image", media})), {kind: "html", text: "非法富文本"}
  ]}]};

class Node extends EventTarget {
  constructor(tag) {
    super();
    this.tag = tag;
    this.children = [];
    this.dataset = {};
    this.style = {};
    this.className = "";
    this.classList = {add: c => { this.className += " " + c; }};
    this.offsetHeight = 50;
    this.clientWidth = this.scrollWidth = 320;
    this.clientHeight = this.scrollHeight = 500;
    this.scrollTop = this.scrollLeft = 0;
  }
  set innerHTML(_) { assert.fail("禁止插入原始 HTML"); }
  set textContent(text) { this.replaceChildren(String(text)); }
  get textContent() { return this.children.map(c => typeof c === "string" ? c : c.textContent).join(""); }
  setAttribute(name, value) { this[name] = String(value); }
  append(...nodes) {
    for (const n of nodes) {
      if (n instanceof Node) n.offsetTop = this.children.length * 50;
      this.children.push(n);
    }
  }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  querySelectorAll(sel) {
    return this.children.filter(n => n instanceof Node).flatMap(n => [
      ...(n.className.split(" ").includes(sel.slice(1)) ? [n] : []), ...n.querySelectorAll(sel)
    ]);
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0]; }
  click() { if (!this.disabled) this.onclick(); }
  focus() { Node.focus = this; }
  scrollIntoView() { this.visible = true; }
  showModal() { this.open = true; }
  close() { this.open = false; }
  emit(event) { this.dispatchEvent(new Event(event)); }
  getContext() { return {clearRect() {}, drawImage: frame => { this.pixel = frame.pixel; }}; }
}

function page() {
  const nodes = {};
  for (const [, tag, name, rest] of html.matchAll(/<(\w+) id="(\w+)"([^>]*)>/g)) {
    nodes[name] = new Node(tag);
    nodes[name].hidden = rest.includes("hidden");
  }
  const window = new Node(), document = new Node(), calls = [], timers = new Set();
  window.cookieStore = new Node();
  document.getElementById = name => nodes[name];
  document.createElement = tag => new Node(tag);
  const state = {revision: id(9), logout: 0, login: 0, closed: 0, calls, timers, nodes,
    document, window, movieError: 0, statsError: 0, replay, days: [day, last]};
  const location = {hostname: "127.0.0.1", protocol: "http:", pathname: "/yearbook/2026", search: "",
    set href(url) { state.login++; state.redirect = url; }};
  const storage = new Map();
  const localStorage = {
    getItem: key => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, value),
    removeItem(key) { state.logout++; storage.delete(key); }
  };
  class ImageDecoder {
    tracks = {selectedTrack: {frameCount: 2}};
    async decode({frameIndex}) {
      return {image: {displayWidth: 400, displayHeight: 200, duration: 300000, pixel: frameIndex, close() {}}};
    }
    close() { state.closed++; }
  }
  class IntersectionObserver {
    constructor(cb) { this.cb = cb; }
    observe(target) { queueMicrotask(() => this.cb([{target, isIntersecting: true}])); }
    disconnect() {}
    unobserve() {}
  }
  window.fetch = async (path, options) => {
    calls.push({path, options});
    const pending = state.intercept?.(path);
    if (pending) return pending;
    if (path.startsWith(api + "stats?")) {
      const params = new URLSearchParams(path.split("?")[1]);
      const page = Number(params.get("page"));
      if (state.statsError) return {status: state.statsError};
      return {ok: true, json: () => ({revision: state.revision, cutoff_ms: stamp, page, page_size: 31,
        items: page === 1 ? state.days.slice(0, 1) : state.days, total: state.days.length ? 33 : 0})};
    }
    if (path === api + "replays/" + clip.id) return {ok: true, json: () => state.replay};
    if (path === media(3) && state.movieError) return {status: state.movieError};
    return {ok: true, blob: () => ({type: path === media(3) ? "image/gif" : "image/png", stream() {}})};
  };
  const context = vm.createContext({window, document, location, localStorage, IntersectionObserver, ImageDecoder, AbortController,
    matchMedia: () => ({matches: false}), createImageBitmap: async () => ({width: 80, height: 40, close() {}}),
    setTimeout(fn) { timers.add(fn); return fn; }, clearTimeout(fn) { timers.delete(fn); }
  });
  // 与真实页面同序，连同共享登录的 cookie 后备和全局 401 拦截一起验证。
  assert.match(html, /src="\/static\/yearbook\.js".*src="\/shared\/auth\.js/s);
  vm.runInContext(script, context);
  vm.runInContext(authScript, context);
  window.GalleryAuth.save({token: "session1"});
  const key = vm.runInContext("STORAGE_KEY", context);
  state.cookieOnly = token => {
    window.GalleryAuth.save({token});
    storage.delete(key);
  };
  state.otherTab = token => {
    if (token) window.GalleryAuth.save({token});
    else storage.delete(key); // 退出时，storage 事件可能先于 cookie 清除到达。
    window.dispatchEvent(Object.assign(new Event("storage"), {key, newValue: localStorage.getItem(key), storageArea: localStorage}));
    if (!token) document.cookie = "";
  };
  state.advance = () => { for (const fn of [...timers]) { timers.delete(fn); fn(); } };
  state.visibility = hidden => { document.hidden = hidden; document.emit("visibilitychange"); };
  document.emit("DOMContentLoaded");
  return state;
}

async function open(state) {
  const n = state.nodes;
  await tick();
  n.nextPage.click();
  await tick();
  n.days.children[1].click();
  n.speakers.click();
  n.days.scrollTop = 53;
  n.clips.querySelector(".clip").click();
  await tick();
  return n;
}

(async () => {
  const state = page(), n = state.nodes;
  await tick();
  assert.equal(n.cutoff.textContent, "2026-12-29 17:26:34");
  assert.equal(n.clips.children.length, 0);
  assert.equal(n.days.querySelectorAll(".has-clips").length, 0);
  assert.equal(n.prevPage.disabled, true);
  await open(state);
  assert.equal(n.nextPage.disabled, true);
  assert.match(n.days.textContent, /5 人.*部分覆盖.*有缺口.*回放/);
  assert.equal(n.replay.open, true);
  assert.match(n.thread.textContent, /片段开始.*同名.*17:26:34/);
  assert.ok(n.thread.textContent.includes(hostile));
  assert.match(n.thread.textContent, /记录有缺口.*同名.*\[微笑\]@同名历史图片缺失.*片段结束/s);
  assert.doesNotMatch(n.thread.textContent, /片段之外|非法富文本/);
  assert.equal(n.thread.querySelectorAll(".mine").length, 1);
  assert.equal(n.thread.querySelectorAll(".reply").length, 1);
  assert.equal(n.highlights.children.length, 1);
  assert.deepEqual(state.calls.map(c => c.path), [api+"stats?page=1&page_size=31", api+"stats?page=2&page_size=31",
    api+"replays/"+clip.id, media(1), media(2)]);
  n.thread.scrollTop = 57;
  n.highlights.children[0].click();
  assert.equal(Node.focus, n.thread.querySelector(".mine"));
  n.jumpBack.click();
  assert.equal(n.thread.scrollTop, 57);
  n.thread.querySelector(".reply").click();
  assert.equal(Node.focus, n.thread.querySelector(".message"));
  n.jumpBack.click();
  assert.equal(Node.focus, n.thread.querySelector(".reply"));
  assert.equal(n.thread.scrollTop, 57);
  const photo = n.thread.querySelector(".animated");
  photo.click(); await tick();
  assert.equal(state.calls.at(-1).path, media(3));
  for (const {options} of state.calls) {
    assert.equal(options.headers.Authorization, "Bearer session1");
    assert.equal(options.cache, "no-store");
    assert.equal(options.mode, "same-origin");
    assert.equal(options.redirect, "error");
  }
  const canvas = n.picture.children[0];
  n.zoomIn.click();
  assert.equal(canvas.style.width, "480px");
  n.zoomOut.click();
  assert.equal(canvas.style.width, "320px");
  state.advance(); await tick();
  assert.equal(canvas.pixel, 1);
  n.pause.click(); state.advance(); await tick();
  assert.equal(canvas.pixel, 1);
  n.pause.click(); state.advance(); await tick();
  assert.equal(canvas.pixel, 0);
  n.viewer.oncancel(new Event("cancel"));
  assert.equal(state.timers.size, 0);
  assert.equal(state.closed, 1);
  assert.equal(Node.focus, photo);
  assert.equal(n.replay.open, true);
  assert.equal(n.thread.scrollTop, 57);
  n.closeReplay.click();
  assert.equal(n.replay.open, false);
  assert.equal(n.speakers["aria-pressed"], "true");
  assert.equal(n.days.children[1]["aria-pressed"], "true");
  assert.ok(n.days.children[1].visible);
  assert.equal(n.days.scrollTop, 53);
  assert.equal(Node.focus, n.clips.querySelector(".clip"));
  console.log("OK 日期、指标、文本、同名、范围、受控图片、动图帧和逐层焦点");

  Node.focus.click(); await tick();
  n.thread.scrollTop = 113;
  n.thread.querySelector(".animated").click(); await tick();
  const offset = state.calls.length;
  state.visibility(true);
  assert.equal(n.thread.textContent + n.days.textContent + n.clipTitle.textContent + n.picture.textContent, "");
  assert.equal(n.viewer.open, false);
  state.visibility(false);
  assert.equal(n.stats.hidden, true);
  await tick();
  assert.deepEqual(state.calls.slice(offset, offset + 2).map(c => c.path), [api+"stats?page=2&page_size=31", api+"replays/"+clip.id]);
  assert.equal(n.thread.scrollTop, 113);
  assert.equal(n.days.scrollTop, 53);
  assert.equal(n.viewer.open, true);
  assert.equal(n.speakers["aria-pressed"], "true");
  state.window.emit("pagehide"); state.revision = id(11); state.window.emit("pageshow"); await tick();
  assert.equal(n.pageNumber.textContent, "1 / 2");
  assert.equal(n.messages["aria-pressed"], "true");
  assert.equal(n.replay.open, false);
  state.days = []; state.visibility(true); state.visibility(false); await tick();
  assert.match(n.days.textContent, /暂无统计/);
  assert.equal(n.nextPage.disabled, true);
  console.log("OK 后台清屏、同版重验、切版回首页、空结果");

  const repeated = page();
  repeated.replay = {...replay, messages: [
    {...message, parts: [{kind: "image", media: media(4)}]}, replay.messages[1]
  ]};
  const reader = await open(repeated);
  reader.thread.scrollTop = 113;
  reader.thread.querySelectorAll(".preview")[1].offsetHeight = 173;
  reader.thread.querySelector(".animated").click(); await tick();
  let releaseReplay, releaseThumb;
  const delayReplay = path => path === api + "replays/" + clip.id && new Promise(resolve => { releaseReplay = resolve; });
  repeated.intercept = delayReplay;
  repeated.visibility(true); repeated.visibility(false); await tick();
  const pending = repeated.calls.at(-1);
  assert.equal(pending.path, api + "replays/" + clip.id);
  assert.equal(reader.thread.textContent, "正在读取片段…");
  assert.equal(reader.viewer.open, false);
  repeated.visibility(true);
  assert.equal(pending.options.signal.aborted, true);
  repeated.intercept = path => path === media(2) && new Promise(resolve => { releaseThumb = resolve; });
  repeated.visibility(false); await tick();
  assert.equal(reader.thread.scrollTop, 113);
  assert.equal(reader.thread.querySelectorAll(".preview")[1].style.minHeight, "173px");
  assert.equal(reader.viewer.open, true);
  assert.equal(reader.picture.children[0].pixel, 0); // 恢复第二张动图，而不是第一张静图
  releaseReplay({ok: true, json: () => ({...replay, revision: id(12)})}); await tick();
  assert.equal(reader.thread.scrollTop, 113);
  assert.equal(reader.viewer.open, true);
  repeated.intercept = delayReplay;
  repeated.visibility(true); repeated.visibility(false); await tick();
  assert.equal(reader.thread.textContent, "正在读取片段…");
  reader.closeReplay.click();
  assert.equal(repeated.calls.at(-1).options.signal.aborted, true);
  repeated.intercept = null;
  repeated.visibility(true); repeated.visibility(false); await tick();
  assert.equal(reader.replay.open, false);
  reader.clips.querySelector(".clip").click(); await tick();
  releaseReplay({ok: true, json: () => repeated.replay});
  releaseThumb({status: 401}); await tick();
  assert.equal(repeated.logout, 0);
  assert.equal(reader.thread.scrollTop, 0);
  assert.equal(reader.viewer.open, false);
  reader.thread.scrollTop = 71;
  reader.highlights.children[0].click();
  const targetTop = reader.thread.scrollTop;
  assert.notEqual(targetTop, 71);
  const targetPhoto = reader.thread.querySelector(".animated");
  targetPhoto.click(); await tick();
  reader.closeViewer.click();
  assert.equal(Node.focus, targetPhoto);
  assert.equal(reader.thread.scrollTop, targetTop);
  reader.jumpBack.click();
  assert.equal(reader.thread.scrollTop, 71);
  assert.equal(Node.focus, reader.highlights.children[0]);
  console.log("OK 连续恢复保留锚点、预览高度和灯箱索引，旧响应隔离，重开从头、跳转看图可返回");

  const switched = page(), reading = await open(switched);
  assert.equal(reading.thread.querySelector(".mine").dataset.key, id(2));
  reading.thread.scrollTop = 113;
  const oldPhoto = reading.thread.querySelector(".animated");
  oldPhoto.click(); await tick();
  const beforeSwitch = switched.calls.length;
  switched.document.hidden = true; // 先收到换号通知，再派发 visibilitychange。
  switched.otherTab("session2");
  assert.equal(reading.thread.textContent + reading.picture.textContent + reading.days.textContent, "");
  assert.equal(reading.viewer.open || reading.replay.open, false);
  assert.equal(switched.timers.size, 0);
  switched.visibility(true);
  assert.equal(switched.calls.length, beforeSwitch);
  for (const [token, mine] of [["session2", 0], ["reader", -1]]) {
    switched.replay = {...replay, messages: replay.messages.map((m, i) => ({...m, is_me: i === mine}))};
    if (mine === 0) switched.visibility(false);
    else switched.otherTab(token);
    assert.equal(reading.stats.hidden, true);
    await tick();
    assert.equal(reading.pageNumber.textContent, "1 / 2");
    assert.equal(reading.messages["aria-pressed"], "true");
    assert.equal(reading.replay.open, false);
    oldPhoto.click();
    assert.equal(reading.viewer.open, false);
    assert.equal(reading.days.scrollTop, 0);
    const start = switched.calls.length - 1;
    await open(switched);
    assert.equal(reading.thread.scrollTop, 0);
    assert.equal(reading.thread.querySelectorAll(".message").length, 2);
    assert.deepEqual(reading.thread.querySelectorAll(".mine").map(node => node.dataset.key), mine === 0 ? [id(1)] : []);
    for (const call of switched.calls.slice(start)) assert.equal(call.options.headers.Authorization, `Bearer ${token}`);
  }
  const beforeExit = switched.calls.length;
  switched.otherTab(null); await tick();
  assert.equal(reading.thread.textContent + reading.days.textContent, "");
  assert.equal(switched.calls.length, beforeExit);
  assert.equal(switched.redirect, "/login?next=%2Fyearbook%2F2026");
  const cookies = page();
  for (const token of ["cookie1", "cookie2"]) {
    const screen = await open(cookies);
    cookies.cookieOnly(token);
    if (token === "cookie1") cookies.window.cookieStore.emit("change");
    else cookies.window.emit("focus");
    assert.equal(screen.thread.textContent, "");
    await tick();
    assert.equal(screen.pageNumber.textContent, "1 / 2");
    assert.equal(cookies.calls.at(-1).options.headers.Authorization, `Bearer ${token}`);
  }
  console.log("OK 同版跨标签换号先清屏、重置锚点、同名作者方向、无本人气泡、cookie 后备和退出");

  for (const [status, reason] of [[403, /请求被拒/], [404, /已不可用/], [422, /参数有误/], [503, /年度回顾暂不可用/]]) {
    const s = page(), dom = await open(s);
    const before = s.calls.length;
    s.visibility(true); s.statsError = status; s.visibility(false); await tick();
    assert.equal(dom.stats.hidden, true);
    assert.equal(dom.thread.children.length, 0);
    assert.equal(dom.retry.hidden, false);
    assert.match(dom.status.textContent, reason);
    assert.doesNotMatch(dom.status.textContent, /缺失|资格|群籍/);
    s.window.emit("pageshow"); s.advance(); await tick();
    assert.equal(s.calls.length, before + 1);
    assert.deepEqual([s.logout, s.login], [0, 0]);
    s.statsError = 0; dom.retry.click(); await tick();
    assert.equal(dom.pageNumber.textContent, "1 / 2");
    assert.equal(dom.replay.open, false);
  }
  const stopped = page(), panel = await open(stopped);
  stopped.movieError = 404;
  const beforeStop = stopped.calls.length;
  panel.thread.querySelector(".animated").click(); await tick();
  assert.equal(panel.stats.hidden, true);
  assert.equal(panel.thread.textContent + panel.picture.textContent, "");
  assert.match(panel.status.textContent, /已不可用/);
  assert.deepEqual([stopped.calls.length, stopped.login, stopped.logout], [beforeStop + 1, 0, 0]);
  const auth = page(), dom = await open(auth);
  auth.movieError = 401;
  dom.thread.querySelector(".animated").click(); await tick();
  assert.equal(dom.stats.hidden, true);
  assert.equal(dom.replay.open || dom.viewer.open, false);
  const after401 = auth.calls.length;
  auth.window.emit("pageshow"); await tick();
  assert.equal(auth.calls.length, after401);
  assert.deepEqual([auth.login, auth.logout, auth.calls.filter(c => c.path === media(3)).length], [1, 1, 1]);
  const changed = page(), view = await open(changed);
  let release;
  changed.intercept = path => path === media(3) && new Promise(resolve => { release = resolve; });
  view.thread.querySelector(".animated").click(); await tick();
  const old = changed.calls.at(-1);
  changed.otherTab("session2"); await tick();
  assert.equal(old.options.signal.aborted, true);
  release({status: 401}); await tick();
  assert.equal(changed.logout, 0);
  assert.equal(view.replay.open, false);
  assert.equal(view.pageNumber.textContent, "1 / 2");
  changed.intercept = path => path.includes("page=2") && new Promise(resolve => { release = resolve; });
  view.nextPage.click(); changed.visibility(true); changed.visibility(false); await tick();
  release({ok: true, json: () => ({items: [last], page: 2, page_size: 31, revision: id(9), total: 33, cutoff_ms: stamp})}); await tick();
  assert.equal(view.pageNumber.textContent, "1 / 2");
  assert.equal(view.clips.children.length, 0);
  const late = page(), waiting = await open(late);
  late.intercept = delayReplay;
  late.visibility(true); late.visibility(false); await tick();
  const oldClip = late.calls.at(-1);
  late.window.GalleryAuth.save({token: "reader"}); // 同版旧详情比换号通知先到。
  releaseReplay({ok: true, json: () => replay}); await tick();
  assert.equal(oldClip.options.signal.aborted, true);
  assert.equal(waiting.thread.textContent, "");
  assert.equal(waiting.pageNumber.textContent, "1 / 2");
  assert.equal(late.calls.at(-1).options.headers.Authorization, "Bearer reader");
  console.log("OK 状态码、仅大图 401 一次、换号及迟到响应隔离");

  const retry = page(), screen = await open(retry);
  retry.intercept = path => path === media(3) && Promise.reject(new Error("offline"));
  screen.thread.querySelector(".animated").click(); await tick();
  assert.match(screen.picture.textContent, /图片加载失败/);
  assert.doesNotMatch(screen.picture.textContent, /缺失/);
  retry.intercept = null;
  screen.picture.querySelector(".retry-photo").click(); await tick();
  assert.equal(screen.picture.children[0].pixel, 0);
  screen.closeViewer.click(); screen.closeReplay.click();
  retry.replay = {...replay, revision: id(12)};
  screen.clips.querySelector(".clip").click(); await tick();
  assert.equal(screen.pageNumber.textContent, "1 / 2");
  assert.equal(screen.replay.open, false);
  assert.equal(screen.thread.textContent, "");
  retry.revision = id(13);
  screen.nextPage.click(); await tick();
  assert.equal(screen.pageNumber.textContent, "1 / 2");
  assert.equal(screen.clips.children.length, 0);
  console.log("OK 临时图片失败和重试、打开片段及统计翻页遇到换版");
})().catch(error => { console.error(error); process.exitCode = 1; });
