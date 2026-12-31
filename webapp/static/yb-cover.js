(() => {
  "use strict";

  const title = "板油还不可以休息哦";
  const chapters = {
    "00": "封面",
    A01: "我们一起度过的这一年", A02: "群聊生命体征", A03: "群聊生物钟", A04: "那些特别的日子",
    A07: "板油大辞典", A08: "表情包博物馆", A10: "群聊奇妙数据", A11: "年度颁奖典礼",
    B01: "好久不见", B02: "这一年的你", B03: "你的年度足迹", B04: "你的生物钟",
    B05: "你最热闹的一天", B06: "你的语言习惯", B07: "一看就知道是你", B08: "你的表情包收藏",
    B09: "你和大家", B10: "你的年度精彩瞬间", B11: "你和小埃", B12: "年初与年末的你",
    B13: "你的年度印象", B14: "个人年度总结图",
    C01: "小埃的自白", C02: "工作报告", C03: "成长历程", C04: "功能变迁", C05: "幕后故事",
    D00: "年度回忆挑战", E01: "尾声", E02: "群友年度留言墙", T07: "纪念品收藏页"
  };
  const themes = [
    ["A01", "我们的 2026"], ["B01", "我的 2026"], ["C01", "小埃的 2026"],
    ["D00", "年度回忆挑战"], ["E01", "写在最后"]
  ];
  const items = (data, key) => data.blocks?.find(block => block.key === key)?.items || [];
  const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function logo(ui) {
    const image = ui.el("img", "yb-cover-logo");
    image.src = "/static/yearbook-logo.png";
    image.alt = "小埃";
    return image;
  }

  function imprint(ui) {
    const poem = ui.el("div", "yb-cover-poem");
    poem.append(logo(ui), ui.el("h2", "", title), ui.el("p", "", "二〇二六 · 年度回顾"));
    return poem;
  }

  function portraits(data, ui) {
    const people = items(data, "members").filter(item => item.image);
    const wall = ui.el("div", "yb-cover-wall");
    const grid = ui.el("div", "yb-cover-grid");
    const count = ui.el("span");
    count.setAttribute("aria-live", "polite");
    let page = 0;
    const size = 20, pages = Math.ceil(people.length / size);
    function show(index) {
      page = index;
      count.textContent = `${page + 1} / ${pages}`;
      grid.replaceChildren();
      for (const person of people.slice(page * size, (page + 1) * size)) {
        const photo = ui.el("img");
        photo.alt = photo.title = person.label;
        grid.append(photo);
        ui.image(photo, person.image);
      }
    }
    if (people.length) {
      wall.append(grid);
      if (pages > 1) {
        const nav = ui.el("div", "yb-cover-pages");
        nav.append(ui.button("上一组", () => show((page + pages - 1) % pages)), count,
          ui.button("下一组", () => show((page + 1) % pages)));
        wall.append(nav);
      }
      show(0);
    }
    return wall;
  }

  function cover(root, data, ui) {
    const {el, button} = ui;
    const scene = el("div", "yb-cover-view yb-cover-scene");
    const book = el("div", "yb-cover-book");
    const board = el("div", "yb-cover-board");
    const cloth = el("div", "yb-cover-cloth");
    const gold = el("div", "yb-cover-gold");
    const invite = el("div", "yb-cover-invite");
    const actions = el("div", "yb-cover-actions");
    const read = button("开始阅读", open, "yb-cover-start");
    gold.append(el("small", "", "群聊纪念册"), el("span", "yb-cover-year", "2026"),
      el("h1", "", title), logo(ui), el("span", "yb-cover-edition", "年度回顾"));
    cloth.append(gold);
    board.append(cloth);
    book.append(el("div", "yb-cover-ribbon"), board);
    actions.append(read);
    invite.append(el("h2", "", "不知不觉，\n又聊了一年。"),
      el("p", "", "往回翻翻，\n说不定有句你早忘了的话。"), actions);
    scene.append(book, invite);
    root.append(scene);

    function open() {
      if (read.disabled) return;
      read.disabled = true;
      if (reduced()) return ui.go("02");
      const right = el("div", "yb-cover-paper");
      const left = el("div", "yb-cover-verso");
      const preview = el("div", "yb-cover-toc");
      preview.append(el("strong", "", "目录"));
      for (const [key, name] of themes) {
        if (ui.edition.chapters.includes(key)) preview.append(el("span", "", name));
      }
      right.append(preview);
      left.append(imprint(ui));
      board.append(left);
      book.append(right);
      // 环衬的每一段都绕上一段的右边缘旋转，沿书脊起弧，不拉伸整张纸。
      const shade = i => `rgb(89 60 24 / ${.02 + .28 * Math.cos(i * Math.PI / 16) ** 2})`;
      let parent = book;
      for (let i = 0; i < 16; i++) {
        const strip = el("div", "yb-cover-strip");
        strip.style.setProperty("--shade-from", shade(i));
        strip.style.setProperty("--shade-to", shade(i + 1));
        parent.append(strip);
        parent = strip;
      }
      const fit = Math.min(1, scene.clientWidth * .43 / book.offsetWidth);
      book.style.setProperty("--fit", fit);
      book.style.setProperty("--shift", `${scene.clientWidth / 2 - book.offsetLeft - book.offsetWidth * (1 - fit) / 2}px`);
      book.inert = invite.inert = true;
      function finish(event) {
        if (event.animationName !== "yb-cover-lift" || ui.signal.aborted || !scene.isConnected) return;
        ui.go("02");
      }
      book.addEventListener("animationend", finish, {signal: ui.signal});
      book.addEventListener("animationcancel", finish, {signal: ui.signal});
      scene.classList.add("yb-cover-opening");
    }
  }

  function moments(data, ui) {
    const list = ui.el("div", "yb-cover-moments");
    for (const item of items(data, "moments")) {
      if (!item.clip) continue;
      if (!list.childElementCount) list.append(ui.el("span", "", "日常回放"));
      const link = ui.button(item.label, () => ui.replay(item.clip, link));
      list.append(link);
    }
    return list;
  }

  function directory(root, data, ui) {
    const {el, button} = ui;
    const spread = el("div", "yb-cover-view yb-cover-spread yb-cover-directory");
    const contents = el("nav", "yb-cover-contents");
    const links = el("div", "yb-cover-actions");
    const available = Object.keys(chapters).filter(key => ui.edition.chapters.includes(key));
    const link = (key, label = chapters[key]) => button(label, () => ui.go(key));
    contents.append(el("h2", "", "目录"));
    for (const [start, name] of themes) {
      if (!available.includes(start)) continue;
      const row = el("div", "yb-cover-theme");
      row.append(link(start, name));
      const keys = available.filter(key => key[0] === start[0]);
      if (keys.length > 1) {
        const sub = el("details");
        const toggle = el("summary", "", "章节");
        toggle.setAttribute("aria-label", `${name}的章节`);
        sub.append(toggle, ...keys.map(key => link(key)));
        row.append(sub);
      }
      contents.append(row);
    }
    if (available.includes("T07")) links.append(link("T07", "纪念品收藏页"));
    const all = el("details", "yb-cover-index");
    all.append(el("summary", "", "全部章节索引"), ...available.map(key => link(key, `${key}　${chapters[key]}`)));
    contents.append(links, all);
    spread.append(imprint(ui), contents);
    root.append(spread);
  }

  function epilogue(root, data, ui) {
    const end = ui.el("div", "yb-cover-view yb-cover-end");
    const farewell = ui.el("h2", "", "今年辛苦了，");
    farewell.append(ui.el("span", "", "现在可以休息一下哦"));
    end.append(ui.el("span", "yb-cover-mark", "写在最后"), moments(data, ui), portraits(data, ui), farewell);
    if (ui.edition.chapters.includes("E02")) end.append(ui.button("去留言墙", () => ui.go("E02"), "yb-cover-start"));
    root.append(end);
  }

  window.YearbookViews = window.YearbookViews || {};
  Object.assign(window.YearbookViews, {"00": cover, "02": directory, E01: epilogue});
})();
