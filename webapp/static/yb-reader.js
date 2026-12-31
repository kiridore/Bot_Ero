(() => {
  "use strict";

  const fetchBook = window.fetch.bind(window);
  const api = "/api/yearbook/2026";
  const id = /^[a-f0-9]{32}$/;
  const media = /^\/api\/yearbook\/2026\/media\/[a-f0-9]{32}$/;
  const filePath = /^\/exports\/[a-f0-9]{32}(?:\?[^#]*)?$/;
  const extensions = new Map([
    ["image/png", "png"], ["image/gif", "gif"], ["application/pdf", "pdf"], ["text/html", "html"]
  ]);
  const volumes = [
    ["A01", "A02", "A03", "A04"], ["A07", "A08"], ["A10", "A11"],
    Array.from({length: 14}, (_, i) => `B${String(i + 1).padStart(2, "0")}`),
    ["C01", "C02", "C03", "C04", "C05"]
  ];
  const next = ["文化篇", "群友篇", "我的 2026", "小埃的 2026", "年度回忆挑战"];
  const $ = name => document.getElementById(name);
  const main = $("ybReader"), status = $("ybStatus"), notice = $("ybNotice");
  const panel = $("ybEntry"), detail = $("ybDetail"), player = window.YearbookReplay;
  let edition, session, page, entry, suspended = true, signingOut = false;
  // 浏览器历史只写位置序号；不在 URL、storage 或 history 中留正文和个人资料。
  let trail = [], index = 0;

  function el(tag, cls = "", text = "") {
    const node = document.createElement(tag);
    node.className = cls;
    if (text !== "") node.textContent = text;
    return node;
  }

  function active(signal) {
    if (signal.aborted || suspended) return false;
    if (!document.hidden && GalleryAuth.token() === session) return true;
    suspend();
    resume();
    return false;
  }

  function requireActive(signal) {
    if (!active(signal)) throw new DOMException("请求已取消", "AbortError");
  }

  function closeEntry() {
    if (!entry) return;
    const {controller, source, previous} = entry;
    controller.abort();
    entry = previous;
    if (entry) {
      detail.replaceChildren(entry.node);
      detail.scrollTop = entry.top;
    } else {
      panel.close();
      detail.replaceChildren();
    }
    source?.focus({preventScroll: true});
  }

  function clear() {
    page?.abort();
    while (entry) closeEntry();
    main.replaceChildren();
    notice.textContent = status.textContent = "";
    notice.hidden = $("ybRetry").hidden = $("ybBack").hidden = true;
    $("ybDirectory").disabled = $("ybSouvenirs").disabled = true;
  }

  function errorFor(code) {
    const message = {
      401: "请重新登录社区。", 403: "这项操作未获允许。", 404: "这份内容已不可用。",
      409: "内容已更新，请重新读取。", 413: "提交内容过大。", 422: "请检查提交的内容。",
      503: "年度回顾暂不可用，请稍后再试。"
    }[code] || "读取失败，请检查网络后重试。";
    return Object.assign(new Error(message), {status: code});
  }

  function fail(error, signal) {
    if (!active(signal)) return;
    clear();
    trail = [];
    if (error.status === 401) {
      signingOut = true;
      GalleryAuth.clear();
      GalleryAuth.goLogin();
      return;
    }
    status.textContent = errorFor(error.status).message;
    $("ybRetry").hidden = false;
  }

  async function read(path, signal, {method = "GET", body} = {}, binary = false) {
    requireActive(signal);
    if (!/^\/[a-z0-9]+(?:\/[a-z0-9]+)*(?:\?[^#]*)?$/i.test(path)) throw errorFor(422);
    const headers = GalleryAuth.headers();
    const options = {signal, method, headers, mode: "same-origin", credentials: "same-origin", redirect: "error", cache: "no-store"};
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      options.body = JSON.stringify({...body, revision: edition.revision});
    }
    if (method === "GET" && /^\/(chapters|entries|museum|me|souvenirs|exports)\b/.test(path)) {
      path += (path.includes("?") ? "&" : "?") + "revision=" + edition.revision;
    }
    const response = await fetchBook(api + path, options);
    requireActive(signal);
    if (response.redirected || !response.ok) {
      const error = errorFor(response.status);
      if ([401, 404, 503].includes(error.status) || binary && error.status === 403) fail(error, signal);
      // 事务冲突由墙或挑战自行处理，只有跨版冲突使整页失效。
      if (error.status === 409 && path !== "/edition") await read("/edition", signal);
      throw error;
    }
    if (binary) return response;
    const data = await response.json();
    requireActive(signal);
    if (!id.test(data.revision) || (edition && data.revision !== edition.revision)) {
      const error = errorFor(409);
      fail(error, signal);
      throw error;
    }
    return data;
  }

  async function file(path, signal, formats) {
    if (path.startsWith(api + "/")) path = path.slice(api.length);
    if (!filePath.test(path)) throw errorFor(422);
    const res = await read(path, signal, {}, true);
    const blob = await res.blob();
    requireActive(signal);
    const hash = res.headers.get("X-Content-SHA256");
    const revision = res.headers.get("X-Yearbook-Revision");
    if (revision && revision !== edition.revision) {
      const error = errorFor(409);
      fail(error, signal);
      throw error;
    }
    const type = blob.type.split(";")[0];
    const expected = formats.get(api + path.split("?")[0]);
    // 不在纪念品目录内的独立导出仅有获准保存的单图。
    if (res.status !== 200 || !extensions.has(type) || (expected ? expected !== type : !type.startsWith("image/")) || !blob.size ||
        Number(res.headers.get("Content-Length")) !== blob.size) throw errorFor(503);
    if (hash !== null) {
      const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
      const hex = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
      if (hex !== hash.toLowerCase()) throw errorFor(503);
    }
    await read("/edition", signal);
    requireActive(signal);
    return blob;
  }

  function save(blob, filename, signal) {
    requireActive(signal);
    const ext = extensions.get(blob.type.split(";")[0]);
    if (!ext || !blob.size) throw errorFor(503);
    const link = el("a");
    link.download = filename.replace(/[/\\:*?"<>|\x00-\x1f]/g, "_").replace(/\.[a-z0-9]+$/i, "") + "." + ext;
    link.href = URL.createObjectURL(blob);
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  function partialMonth(ms) {
    if (!Number.isFinite(ms)) return "";
    const cutoff = new Date(ms + 8 * 3600000);
    const month = cutoff.getUTCMonth();
    if (new Date(cutoff.getTime() + 1000).getUTCMonth() !== month) return "";
    return `${month + 1} 月截至 ${cutoff.getUTCDate()} 日 ${cutoff.toISOString().slice(11, 19)}，未满整月。`;
  }

  // 只接受视图明确标出的统计栏。原文负责占位、复制和读屏，动效不改正文。
  function statRenderer(signal) {
    if (!window.Motion?.animateNumber || !window.IntersectionObserver) return el;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    const observer = new window.IntersectionObserver(entries => {
      for (const {target, isIntersecting} of entries) {
        if (!isIntersecting && target.isConnected) continue;
        observer.unobserve(target);
        if (!target.isConnected || reduced.matches || signal.aborted) {
          delete target.dataset.tick;
          continue;
        }
        const raw = target.textContent;
        const decimals = raw.split(".")[1]?.length || 0;
        const format = new Intl.NumberFormat("zh-CN", {
          useGrouping: raw.includes(","), minimumFractionDigits: decimals, maximumFractionDigits: decimals
        });
        window.Motion.animateNumber(target, Number(target.value), {
          from: 0, duration: 760, decimals,
          render(value, done) {
            if (done) delete target.dataset.tick;
            else target.dataset.tick = format.format(Number(value));
          }
        });
      }
    });
    signal.addEventListener("abort", () => observer.disconnect(), {once: true});

    return (tag, cls, text = "") => {
      if (reduced.matches || text == null) return el(tag, cls, text);
      const node = el(tag, cls);
      text = String(text);
      let start = 0;
      for (const match of text.matchAll(/-?\d+(?:,\d{3})*(?:\.\d+)?/g)) {
        const raw = match[0], end = match.index + raw.length;
        // 复合值只取带统计单位的部分，不动年份、月日、时刻和序号。
        if (raw !== text && !/^\s*(?:小时|分钟|毫秒|[%％条位人次种轮晚天个字张页册件倍分秒行份段句])/.test(text.slice(end))) continue;
        const value = Number(raw.replaceAll(",", ""));
        if (!value || !Number.isFinite(value)) continue;
        const tally = el("data", "yb-tally");
        tally.value = String(value);
        tally.append(el("bdi", "", raw));
        tally.dataset.tick = "0";
        node.append(text.slice(start, match.index), tally);
        observer.observe(tally);
        start = end;
      }
      node.append(text.slice(start));
      return node;
    };
  }

  function makeUI(signal, choice) {
    const images = new Map(), formats = new Map();
    signal.addEventListener("abort", () => {
      for (const item of images.values()) if (item.url) URL.revokeObjectURL(item.url);
      images.clear();
    }, {once: true});
    async function image(img, path) {
      if (!media.test(path) || !active(signal)) return;
      const old = images.get(img);
      if (old?.url) URL.revokeObjectURL(old.url);
      const item = {};
      images.set(img, item);
      try {
        const res = await read(path.slice(api.length), signal, {}, true);
        const blob = await res.blob();
        if (!active(signal) || images.get(img) !== item) return;
        if (!img.isConnected) return images.delete(img);
        if (!/^image\/(png|jpeg|gif|webp|avif|bmp)$/.test(blob.type) || !blob.size) throw errorFor(503);
        item.url = URL.createObjectURL(blob);
        const release = () => {
          URL.revokeObjectURL(item.url);
          if (images.get(img) === item) images.delete(img);
        };
        img.addEventListener("load", release, {once: true});
        img.addEventListener("error", release, {once: true});
        img.src = item.url;
      } catch {
        if (active(signal) && images.get(img) === item) {
          images.delete(img);
          img.alt = "图片加载失败";
        }
      }
    }
    function button(label, callback, className = "") {
      const node = el("button", className, label);
      node.type = "button";
      node.onclick = event => { if (active(signal)) callback(event); };
      return node;
    }
    return {
      signal, edition, choice, el, stat: statRenderer(signal), button, image, partialMonth: partialMonth(edition.cutoff_ms),
      go: (key, preset) => { if (active(signal)) go(key, preset); },
      back: () => { if (active(signal)) back(); },
      entry: (key, source) => { if (active(signal)) openEntry(key, source); },
      replay: (clip, source) => { if (active(signal)) player.replay(clip, source); },
      zoom: (url, source, animated) => { if (active(signal) && media.test(url)) player.zoom(url, source, animated); },
      async request(path, options) {
        const data = await read(path, signal, options);
        if (path === "/souvenirs") {
          requireActive(signal);
          edition = {...edition, notice: data.notice};
          if (trail[index].key === "T07") {
            notice.textContent = data.notice;
            notice.hidden = !data.notice;
          }
          for (const item of data.items) formats.set(item.export_url, item.mime);
        }
        return data;
      },
      file: path => file(path, signal, formats),
      save: (blob, name) => save(blob, name, signal),
      async download(path, name) {
        try {
          save(await file(path, signal, formats), name, signal);
          return true;
        } catch {
          if (active(signal)) window.alert("文件未能完整读取，请重试。");
          return false;
        }
      }
    };
  }

  function render(parent, data, ui) {
    const section = el("section", "yb-section");
    section.dataset.chapter = data.key;
    section.tabIndex = -1;
    if (data.title) section.setAttribute("aria-label", data.title);
    parent.append(section);
    const cleanup = window.YearbookViews[data.key](section, data, ui);
    if (typeof cleanup === "function") ui.signal.addEventListener("abort", cleanup, {once: true});
    if (["A01", "A07", "A08", "C01", "C03"].includes(data.key)) {
      window.YearbookViews.keepsakes?.(section, data.key, ui);
    }
    return section;
  }

  async function openEntry(key, source) {
    if (!id.test(key) || !active(page.signal)) return;
    // 词族详情还可以进入原词；返回时保留原词族的滚动和焦点。
    if (entry) entry.top = detail.scrollTop;
    const controller = new AbortController();
    const {signal} = controller;
    const node = el("div", "", "正在读取详情…");
    entry = {controller, source, node, previous: entry};
    detail.replaceChildren(node);
    if (!panel.open) panel.showModal();
    try {
      const data = await read(`/entries/${key}`, signal);
      if (!active(signal)) return;
      if (!["T04", "T05"].includes(data.key)) throw errorFor(503);
      node.replaceChildren();
      render(node, data, makeUI(signal));
      detail.scrollTop = 0;
    } catch (error) { fail(error, signal); }
  }

  function remember() {
    if (trail[index] && main.childElementCount) trail[index].top = window.scrollY;
  }

  function go(key, choice) {
    if (!active(page.signal) || !edition.chapters.includes(key)) return;
    remember();
    trail.splice(++index, Infinity, {key, choice});
    history.pushState({index}, "");
    show();
  }

  function back() {
    if ($("viewer").open) player.closeViewer();
    else if ($("replay").open) player.closeReplay();
    else if (panel.open) closeEntry();
    else if (index) history.back();
    else go("02");
  }

  async function show() {
    clear();
    page = new AbortController();
    const {signal} = page;
    const {key, choice, top} = trail[index];
    player.attach({signal, revision: edition.revision, active: () => active(signal), fail: e => fail(e, signal)});
    $("ybDirectory").disabled = !edition.chapters.includes("02");
    $("ybSouvenirs").disabled = !edition.chapters.includes("T07");
    $("ybBack").hidden = !index;
    status.textContent = "正在翻页…";
    try {
      const ui = makeUI(signal, choice);
      const volume = volumes.findIndex(group => group.includes(key));
      const keys = volumes[volume] || [key];
      let pages;
      if (key.startsWith("B")) {
        ui.personal = await read("/me", signal);
        pages = ui.personal.pages;
      } else if (["D00", "E02", "T07"].includes(key)) {
        pages = [{key}];
      } else {
        pages = await Promise.all(keys.map(k => read(`/chapters/${k}`, signal)));
      }
      if (!active(signal)) return;
      status.textContent = "";
      if (edition.notice && key === "02") {
        notice.textContent = edition.notice;
        notice.hidden = false;
      }
      let target;
      for (const [i, expected] of keys.entries()) {
        const data = pages[i];
        if (data.key !== expected || !edition.chapters.includes(expected)) throw errorFor(503);
        const section = render(main, data, ui);
        if (expected === key) target = section;
      }
      if (volume >= 0) {
        const turn = el("nav", "yb-turn");
        turn.append(ui.button("返回目录", () => go("02")),
          ui.button(`继续 · ${next[volume]} →`, () => go(volumes[volume + 1]?.[0] || "D00")));
        main.append(turn);
      }
      target.focus({preventScroll: true});
      if (top !== undefined || keys[0] === key) window.scrollTo(0, top || 0);
      else target.scrollIntoView({block: "start"});
    } catch (error) { fail(error, signal); }
  }

  function suspend() {
    if (suspended) return;
    suspended = true;
    remember();
    clear();
  }

  async function resume(event) {
    const exited = event?.type === "storage" && event.newValue === null && event.key === STORAGE_KEY;
    const token = exited && !event.storageArea?.getItem(event.key) ? "" : GalleryAuth.token();
    if (signingOut) return;
    if (token !== session || exited) {
      suspend();
      trail = [];
      session = token;
    }
    if (!suspended || document.hidden) return;
    if (!token) {
      signingOut = true;
      return GalleryAuth.goLogin();
    }
    suspended = false;
    const previous = edition?.revision;
    edition = null;
    page = new AbortController();
    const {signal} = page;
    status.textContent = "正在翻开年鉴…";
    try {
      const book = await read("/edition", signal);
      if (!active(signal)) return;
      if (!book.chapters.includes("00")) throw errorFor(503);
      edition = book;
      if (book.revision !== previous || !trail.length) {
        index = 0;
        trail = [{key: "00"}];
        history.replaceState({index}, "");
      }
      show();
    } catch (error) { fail(error, signal); }
  }

  document.addEventListener("DOMContentLoaded", () => {
    history.scrollRestoration = "manual";
    $("ybDirectory").onclick = () => go("02");
    $("ybSouvenirs").onclick = () => go("T07");
    $("ybBack").onclick = back;
    $("ybRetry").onclick = () => { suspend(); resume(); };
    $("ybClose").onclick = closeEntry;
    panel.oncancel = event => { event.preventDefault(); closeEntry(); };
    window.addEventListener("popstate", event => {
      if (!trail.length || !active(page.signal)) return;
      // 浏览器后退与面板的关闭按钮一致，先退出大图、回放、详情，不重建底下的正文。
      if (event.state?.index === index - 1 && ($("viewer").open || $("replay").open || panel.open)) {
        history.pushState({index}, "");
        back();
        return;
      }
      remember();
      index = trail[event.state?.index] ? event.state.index : 0;
      show();
    });
    document.addEventListener("visibilitychange", () => document.hidden ? suspend() : resume());
    window.addEventListener("pagehide", suspend);
    for (const type of ["pageshow", "storage", "focus"]) window.addEventListener(type, resume);
    window.cookieStore?.addEventListener("change", resume);
    resume();
  });
})();
