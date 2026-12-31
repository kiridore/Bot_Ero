(() => {
  "use strict";

  // auth.js 的全站 fetch 拦截器无法区分上一个账号迟到的 401。
  const request = window.fetch.bind(window);
  const api = "/api/yearbook/2026";
  const asset = /^\/api\/yearbook\/2026\/media\/[0-9a-f]{32}$/;
  const $ = id => document.getElementById(id);
  const days = $("days"), thread = $("thread"), replay = $("replay");
  const viewer = $("viewer"), picture = $("picture");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let session, pageRequest, clipRequest, imageRequest, suspended = true, loggingOut = false;
  let position = {}, entries = [], clipButton, photoButton, jumpOrigin;
  let reader;

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function button(cls, label, action) {
    const node = el("button", cls, label);
    const {signal} = pageRequest;
    node.onclick = () => { if (active(signal)) action(); };
    return node;
  }

  function beijing(ms) {
    return new Date(ms + 8 * 3600000).toISOString().slice(0, 19).replace("T", " ");
  }

  function anchor(list) {
    const node = Array.from(list.children).find(n => n.offsetTop + n.offsetHeight > list.scrollTop);
    if (node) return {key: node.dataset.key, offset: node.offsetTop - list.scrollTop};
  }

  function restore(list, saved) {
    const node = saved && Array.from(list.children).find(n => n.dataset.key === saved.key);
    if (node) list.scrollTop = node.offsetTop - saved.offset;
  }

  function closeViewer() {
    imageRequest?.abort();
    viewer.close();
    picture.replaceChildren();
    $("controls").hidden = true;
    $("pause").onclick = $("zoomIn").onclick = $("zoomOut").onclick = $("zoomReset").onclick = null;
    photoButton?.focus({preventScroll: true});
    photoButton = null;
    delete position.photo;
  }

  function closeReplay() {
    closeViewer();
    clipRequest?.abort();
    replay.close();
    thread.replaceChildren();
    $("highlights").replaceChildren();
    $("clipDate").textContent = $("clipTitle").textContent = "";
    $("jumpBack").hidden = true;
    clipButton?.focus({preventScroll: true});
    clipButton = jumpOrigin = null;
    delete position.clip;
    delete position.pendingReplay;
  }

  function clearPage() {
    pageRequest?.abort();
    closeReplay();
    $("stats").hidden = $("retry").hidden = true;
    for (const id of ["cutoff", "days", "selection", "clips", "pageNumber", "status"]) $(id).replaceChildren();
    entries = [];
  }

  function suspend() {
    if (suspended) return;
    suspended = true;
    // 仅保留本次阅读的位置，不能保留 DOM、聊天、图像或入口文案。
    const {photo, ...saved} = position;
    if (entries.length) {
      saved.dayAnchor = anchor(days);
      saved.clipScroll = $("clips").scrollTop;
    }
    // 片段重取期间再次挂起，沿用上次的定位，不能从加载提示重新采集。
    if (position.clip && !position.pendingReplay) {
      saved.pendingReplay = {
        photo, messageAnchor: anchor(thread),
        // 锚点可能落在图片中间。重取图片前若气泡已塌缩，滚动会被夹到下一条消息。
        previewHeights: Array.from(thread.querySelectorAll(".preview"), node => node.offsetHeight)
      };
    }
    clearPage();
    position = saved;
  }

  function resume(event) {
    // 另一页退出时先删 localStorage 再清 cookie，不能用尚未清掉的 cookie 恢复旧会话。
    const exited = event?.type === "storage" && event.newValue === null && event.key === STORAGE_KEY;
    const current = exited && !event.storageArea?.getItem(event.key) ? "" : GalleryAuth.token();
    if (loggingOut && !current) return;
    if (current !== session || exited) {
      // storage 可能先于 visibilitychange 到达，必须在换号前取消旧请求并丢弃锚点。
      suspend();
      position = {};
      session = current;
    } else if (!suspended) return;
    if (document.hidden) return;
    if (!current) {
      loggingOut = true;
      return GalleryAuth.goLogin();
    }
    loggingOut = false;
    suspended = false;
    loadPage(position.page || 1, {...position});
  }

  function active(signal) {
    if (signal.aborted) return false;
    if (reader) return reader.active();
    if (!document.hidden && session === GalleryAuth.token()) return true;
    suspend();
    resume();
    return false;
  }

  function fail(error, signal) {
    if (!active(signal)) return;
    if (reader) return reader.fail(error);
    clearPage();
    position = {};
    if (error.status === 401) {
      suspended = loggingOut = true;
      session = "";
      GalleryAuth.clear();
      GalleryAuth.goLogin();
      return;
    }
    $("status").textContent = ({
      403: "请求被拒，请稍后再试。",
      404: "这份内容已不可用，请重新读取年度统计。",
      422: "请求参数有误，请重新读取年度统计。",
      503: "年度回顾暂不可用，请稍后再试。"
    })[error.status] || "读取失败，请检查网络后重试。";
    $("retry").hidden = false;
  }

  async function get(path, signal, media = false) {
    if (!active(signal)) return;
    const response = await request(path, {
      signal, mode: "same-origin", credentials: "same-origin", redirect: "error",
      cache: "no-store", headers: GalleryAuth.headers()
    });
    if (!response.ok || response.redirected) throw response;
    const data = media ? await response.blob() : await response.json();
    if (active(signal)) return data;
  }

  async function loadPage(page, saved = {}) {
    const {revision, metric} = position;
    clearPage();
    if (saved.revision) position = saved;
    $("status").textContent = "正在读取年度统计…";
    pageRequest = new AbortController();
    const {signal} = pageRequest;
    try {
      const data = await get(`${api}/stats?page=${page}&page_size=31`, signal);
      if (!data || !active(signal)) return;
      if (revision && data.revision !== revision) {
        position = {};
        return loadPage(1);
      }
      position = {revision: data.revision, page: data.page, metric: metric || "messages"};
      entries = data.items;
      const count = Math.max(1, Math.ceil(data.total / data.page_size));
      $("prevPage").disabled = data.page <= 1;
      $("nextPage").disabled = !entries.length || data.page >= count;
      $("pageNumber").textContent = `${data.page} / ${count}`;
      $("cutoff").textContent = beijing(data.cutoff_ms);
      $("status").textContent = "";
      $("stats").hidden = false;
      for (const item of entries) {
        const row = button("day", "", () => {
          selectDay(item);
          row.scrollIntoView({block: "nearest"});
        });
        row.dataset.key = row.dataset.day = item.day;
        row.append(el("time", "date", item.day.slice(5).replace("-", " / ")),
          el("span", "bar"), el("strong", "value"));
        const tags = el("span", "tags");
        if (item.partial) tags.append(el("span", "partial", "部分覆盖"));
        if (item.has_gap) tags.append(el("span", "gap", "有缺口"));
        if (item.clips.length) {
          row.classList.add("has-clips");
          tags.append(el("span", "available", "回放"));
        }
        row.append(tags);
        days.append(row);
      }
      showMetric(position.metric);
      $("detail").hidden = !entries.length;
      if (!entries.length) {
        days.append(el("p", "empty", "本页暂无统计"));
        return;
      }
      selectDay(entries.find(item => item.day === saved.day) || entries[0], saved);
      days.scrollTop = 0;
      restore(days, saved.dayAnchor);
    } catch (error) { fail(error, signal); }
  }

  function showMetric(metric) {
    position.metric = metric;
    for (const key of ["messages", "speakers"]) $(key).setAttribute("aria-pressed", key === metric);
    const max = Math.max(1, ...entries.map(item => item[metric]));
    entries.forEach((item, i) => {
      const row = days.children[i];
      row.querySelector(".value").textContent = item[metric].toLocaleString("zh-CN") + (metric === "messages" ? " 条" : " 人");
      row.querySelector(".bar").style.width = `${100 * item[metric] / max}%`;
    });
  }

  function selectDay(item, saved = {}) {
    position.day = item.day;
    position.selected = saved.selected;
    for (const row of days.children) row.setAttribute("aria-pressed", row.dataset.day === item.day);
    const weekday = "日一二三四五六"[new Date(item.day).getUTCDay()];
    const date = el("h3", "calendar", `${Number(item.day.slice(5, 7))} 月 ${Number(item.day.slice(8))} 日`);
    date.append(el("small", "weekday", `星期${weekday}`));
    const numbers = el("div", "totals");
    numbers.append(el("strong", "", item.messages.toLocaleString("zh-CN")), " 条消息",
      el("strong", "", item.speakers.toLocaleString("zh-CN")), " 人发言");
    $("selection").replaceChildren(date, numbers);
    if (item.partial || item.has_gap) {
      $("selection").append(el("span", "coverage", [item.partial && "部分覆盖", item.has_gap && "记录有缺口"].filter(Boolean).join(" · ")));
    }
    const clips = $("clips");
    clips.replaceChildren();
    if (item.clips.length) clips.append(el("h3", "", "聊天回放"));
    for (const link of item.clips) {
      const node = button("clip", link.label, () => openReplay(link, node));
      node.setAttribute("aria-pressed", link.id === saved.selected);
      clips.append(node);
      if (link.id === saved.clip) openReplay(link, node, saved.pendingReplay);
    }
    clips.scrollTop = saved.clipScroll || 0;
  }

  async function openReplay(link, source, saved = {}) {
    if (!/^[a-f0-9]{32}$/.test(link.id)) return;
    closeReplay();
    position.clip = position.selected = link.id;
    position.pendingReplay = saved;
    clipButton = source;
    if (!reader) {
      for (const node of $("clips").querySelectorAll(".clip")) node.setAttribute("aria-pressed", node === source);
    }
    $("clipTitle").textContent = link.label;
    $("clipDate").textContent = reader ? "" : `${position.day}　·　聊天回放`;
    thread.textContent = "正在读取片段…";
    replay.showModal();
    clipRequest = new AbortController();
    const {signal} = clipRequest;
    try {
      const clip = await get(`${api}/replays/${link.id}`, signal);
      if (!clip || !active(signal)) return;
      if (clip.revision !== position.revision) {
        if (reader) return reader.fail({status: 409});
        position = {};
        return loadPage(1);
      }
      if (clip.id !== link.id) throw new Error();
      if (reader && clip.messages.length) $("clipDate").textContent = beijing(clip.messages[0].ms).slice(0, 10);
      renderReplay(clip, signal, saved);
      delete position.pendingReplay;
    } catch (error) { fail(error, signal); }
  }

  function jump(target, source) {
    jumpOrigin = {anchor: anchor(thread), source};
    $("jumpBack").hidden = false;
    thread.scrollTop = target.offsetTop - 16;
    target.focus({preventScroll: true});
  }

  function summary(message) {
    const text = message.parts.map(part => {
      if (part.kind === "image") return "[图片]";
      if (part.kind === "missing") return "[历史图片缺失]";
      if (["text", "at", "face"].includes(part.kind)) return part.text;
    }).join("");
    return `${message.nickname}：${text.slice(0, 70)}${text.length > 70 ? "…" : ""}`;
  }

  function renderReplay(clip, signal, saved) {
    const rows = new Map(clip.messages.map(message => [message.id, {
      message, node: el("article", message.is_me ? "message mine" : "message")
    }]));
    const observer = new IntersectionObserver(records => {
      for (const {target, isIntersecting} of records) {
        if (isIntersecting && !signal.aborted) {
          observer.unobserve(target);
          target.loadPreview();
        }
      }
    }, {root: thread, rootMargin: "200px"});
    signal.addEventListener("abort", () => observer.disconnect(), {once: true});
    const photos = [];
    function preview(parent, path, cls, alt) {
      const slot = el("span", cls);
      slot.loadPreview = () => loadPreview(slot, path, alt, signal);
      parent.append(slot);
      observer.observe(slot);
      return slot;
    }
    function divider(cls, label, key) {
      const node = el("div", `divider ${cls}`, label);
      node.dataset.key = key;
      thread.append(node);
    }
    thread.replaceChildren();
    divider("start", "片段开始", "start");
    let date;
    for (const {message, node} of rows.values()) {
      const stamp = beijing(message.ms);
      if (date !== stamp.slice(0, 10)) {
        date = stamp.slice(0, 10);
        divider("stamp", date, `stamp-${message.id}`);
      }
      if (message.break_before) divider("break", "记录有缺口", `gap-${message.id}`);
      node.tabIndex = -1;
      node.dataset.key = message.id;
      if (message.avatar) preview(node, message.avatar, "avatar", "");
      const body = el("div", "body");
      const byline = el("div", "byline");
      byline.append(el("bdi", "nickname", message.nickname), el("time", "", stamp.slice(11)));
      const bubble = el("div", "bubble");
      for (const part of message.parts) {
        if (part.kind === "reply") {
          const target = rows.get(part.target);
          if (!target) continue;
          const reply = button("reply", summary(target.message), () => jump(target.node, reply));
          bubble.append(reply);
        } else if (part.kind === "image" || (part.kind === "face" && part.media)) {
          if (!asset.test(part.media)) continue;
          const index = photos.length;
          const photo = button(part.kind === "face" ? "photo emoji" : "photo", "", () => openViewer(part, photo, index));
          if (part.animated) photo.classList.add("animated");
          photo.setAttribute("aria-label", part.animated ? "查看动图" : "放大图片");
          const slot = preview(photo, part.thumb || part.media, "preview", part.text || "聊天图片");
          if (saved.previewHeights?.[index]) slot.style.minHeight = `${saved.previewHeights[index]}px`;
          photos.push(photo);
          bubble.append(photo);
        } else if (part.kind === "missing") {
          bubble.append(el("span", "missing", "历史图片缺失"));
        } else if (["text", "at", "face"].includes(part.kind)) {
          bubble.append(el("span", part.kind, part.text));
        }
      }
      body.append(byline, bubble);
      node.append(body);
      thread.append(node);
    }
    divider("end", "片段结束", "end");
    const valid = clip.highlights.filter(key => rows.has(key));
    valid.forEach((key, index) => {
      const target = rows.get(key).node;
      target.classList.add("featured");
      const btn = button("highlight", `精彩点 ${index + 1}`, () => jump(target, btn));
      $("highlights").append(btn);
    });
    thread.scrollTop = 0;
    restore(thread, saved.messageAnchor);
    if (saved.photo != null) photos[saved.photo]?.click();
  }

  async function media(path, signal) {
    if (!asset.test(path)) throw new Error();
    const blob = await get(path, signal, true);
    if (!/^image\/(png|jpeg|gif|webp|avif|bmp)$/.test(blob?.type)) throw new Error();
    return blob;
  }

  function canvasFor(frame, alt, limit = Infinity) {
    const canvas = el("canvas", "image");
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", alt);
    const width = frame.displayWidth || frame.width, height = frame.displayHeight || frame.height;
    const ratio = Math.min(1, limit / Math.max(width, height));
    canvas.width = Math.max(1, Math.round(width * ratio));
    canvas.height = Math.max(1, Math.round(height * ratio));
    return canvas;
  }

  async function still(blob, alt, limit) {
    const bitmap = await createImageBitmap(blob);
    try {
      const canvas = canvasFor(bitmap, alt, limit);
      canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      return canvas;
    } finally { bitmap.close(); }
  }

  async function loadPreview(slot, path, alt, signal) {
    let result;
    try {
      const blob = await media(path, signal);
      result = await still(blob, alt, slot.className === "avatar" ? 96 : 640);
    } catch (error) {
      if (error.status) return fail(error, signal);
      result = slot.className === "avatar" ? button("retry-avatar", "重试", slot.loadPreview) : "图片加载失败，点击查看";
    }
    if (!active(signal)) return;
    const saved = anchor(thread);
    slot.style.minHeight = "";
    slot.replaceChildren(result);
    restore(thread, saved);
  }

  // drawImage(<img>) 对 GIF 只保证取首帧。逐帧解码才能真正停在正在看的那一帧。
  async function animation(blob, signal, onError) {
    const decoder = new ImageDecoder({data: blob.stream(), type: blob.type});
    let timer, paused = reduced.matches, index = 0, decoding = false;
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      decoder.close();
    }, {once: true});
    await decoder.completed;
    const count = decoder.tracks.selectedTrack.frameCount;
    const {image} = await decoder.decode({frameIndex: 0});
    const canvas = canvasFor(image, "聊天动图");
    const context = canvas.getContext("2d");
    let delay;
    function display(frame) {
      try {
        context.clearRect(0, 0, canvas.width, canvas.height);
        context.drawImage(frame, 0, 0);
        delay = frame.duration / 1000 || 100;
      } finally { frame.close(); }
    }
    async function advance() {
      decoding = true;
      try {
        const next = (index + 1) % count;
        const frame = await decoder.decode({frameIndex: next});
        if (paused || signal.aborted) return frame.image.close();
        display(frame.image);
        index = next;
        timer = setTimeout(advance, delay);
      } catch (error) { onError(error); }
      finally { decoding = false; }
    }
    function playback() {
      clearTimeout(timer);
      if (!paused && !decoding) timer = setTimeout(advance, delay);
      $("pause").textContent = paused ? "继续" : "暂停";
    }
    display(image);
    if (count > 1 && !signal.aborted) {
      $("pause").hidden = false;
      $("pause").onclick = () => { paused = !paused; playback(); };
      playback();
    }
    return canvas;
  }

  async function openViewer(part, source, index) {
    imageRequest?.abort();
    imageRequest = new AbortController();
    const {signal} = imageRequest;
    position.photo = index;
    photoButton = source;
    $("pause").hidden = $("controls").hidden = true;
    picture.textContent = "正在读取图片…";
    if (!viewer.open) viewer.showModal();
    function onError(error) {
      if (!active(signal)) return;
      if (error.status) return fail(error, signal);
      imageRequest.abort();
      $("controls").hidden = true;
      if (part.animated && typeof ImageDecoder === "undefined") {
        picture.replaceChildren(el("span", "", "此浏览器不支持逐帧播放，请使用新版 Chrome 或 Firefox。"));
      } else {
        picture.replaceChildren(button("retry-photo", "图片加载失败，点击重试", () => openViewer(part, source, index)));
      }
    }
    try {
      const blob = await media(part.media, signal);
      if (!active(signal)) return;
      const canvas = part.animated ? await animation(blob, signal, onError) : await still(blob, "聊天图片");
      if (!active(signal)) return;
      picture.replaceChildren(canvas);
      $("controls").hidden = false;
      let scale = 1;
      function zoom(value) {
        const x = (picture.scrollLeft + picture.clientWidth / 2) / picture.scrollWidth;
        const y = (picture.scrollTop + picture.clientHeight / 2) / picture.scrollHeight;
        scale = value;
        const limit = source?.dataset?.zoomBase === "natural" ? 1 : Infinity;
        const fit = Math.min(limit, picture.clientWidth / canvas.width, picture.clientHeight / canvas.height);
        canvas.style.width = `${canvas.width * fit * scale}px`;
        picture.scrollLeft = x * picture.scrollWidth - picture.clientWidth / 2;
        picture.scrollTop = y * picture.scrollHeight - picture.clientHeight / 2;
        $("zoomReset").textContent = `${Math.round(scale * 100)}%`;
        $("zoomIn").disabled = scale >= 4;
        $("zoomOut").disabled = scale <= 0.5;
      }
      $("zoomIn").onclick = () => zoom(scale + 0.5);
      $("zoomOut").onclick = () => zoom(scale - 0.5);
      $("zoomReset").onclick = () => zoom(1);
      window.addEventListener("resize", () => zoom(scale), {signal});
      zoom(1);
    } catch (error) { onError(error); }
  }

  $("jumpBack").onclick = () => {
    $("jumpBack").hidden = true;
    restore(thread, jumpOrigin.anchor);
    jumpOrigin.source.focus({preventScroll: true});
    jumpOrigin = null;
  };
  $("closeReplay").onclick = closeReplay;
  $("closeViewer").onclick = closeViewer;
  replay.oncancel = event => { event.preventDefault(); closeReplay(); };
  viewer.oncancel = event => { event.preventDefault(); closeViewer(); };
  // 正式页只接管外层会话；回放、动图和两级焦点恢复与本机验收页共用。
  if ($("ybReader")) {
    window.YearbookReplay = {
      attach(host) {
        reader = pageRequest = host;
        position = {revision: host.revision};
        host.signal.addEventListener("abort", closeReplay, {once: true});
      },
      replay: (id, source) => openReplay({id, label: "聊天回放"}, source),
      zoom: (media, source, animated = false) => openViewer({media, animated}, source),
      closeReplay, closeViewer
    };
    return;
  }
  $("prevPage").onclick = () => loadPage(position.page - 1);
  $("nextPage").onclick = () => loadPage(position.page + 1);
  $("retry").onclick = () => loadPage(1);
  for (const key of ["messages", "speakers"]) $(key).onclick = () => showMetric(key);
  document.addEventListener("DOMContentLoaded", () => {
    document.addEventListener("visibilitychange", () => document.hidden ? suspend() : resume());
    window.addEventListener("pagehide", suspend);
    window.addEventListener("pageshow", resume);
    window.addEventListener("storage", resume);
    window.addEventListener("focus", resume);
    window.cookieStore?.addEventListener("change", resume);
    resume();
  });
})();
