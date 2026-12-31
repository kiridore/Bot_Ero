(() => {
  'use strict';
  const orders = ['uses', 'people', 'days', 'span'];
  const metrics = ['发送次数', '使用人数', '使用天数', '首末跨度'];
  const units = ['次', '人', '天', '天'];
  const items = (data, key) => data.blocks.find(b => b.key === key)?.items || [];
  const animated = item => item.tags.includes('动图');
  const metric = (item, index) => `${item.values[index].toLocaleString('zh-CN')} ${units[index]}`;

  function picture(ui, item) {
    const img = ui.el('img', 'yb-museum-picture');
    img.alt = item.label;
    ui.image(img, item.thumb || item.image);
    return img;
  }

  function zoom(ui, item) {
    const open = ui.button('', () => ui.zoom(item.image, open, animated(item)), 'yb-museum-zoom');
    open.setAttribute('aria-label', `放大${item.label}${animated(item) ? '（动图）' : ''}`);
    open.dataset.zoomBase = 'natural';
    open.append(picture(ui, item));
    return open;
  }

  function detail(ui, item, text) {
    const open = ui.button(text, () => ui.entry(item.entry, open), 'yb-museum-link');
    open.setAttribute('aria-label', `查看${item.label}的详情和传播史`);
    return open;
  }

  function save(ui, item) {
    const file = `${item.label}.${animated(item) ? 'gif' : 'png'}`;
    return ui.button('保存这张图', () => ui.download(item.export_url, file), 'yb-museum-action');
  }

  function reveal(node) {
    node.focus({preventScroll: true});
    node.scrollIntoView({block: 'start'});
  }

  // 全馆只在读者进入时请求一页。切筛选和快速翻页时，旧响应不能覆盖新页。
  function gallery(root, halls, ui, leave) {
    const {el, button} = ui;
    const head = el('div', 'yb-museum-row');
    const title = el('h3', '', '全馆漫游');
    title.tabIndex = -1;
    head.append(title, button('← 返回展柜', leave, 'yb-museum-link'));
    const filters = el('form', 'yb-museum-filters');
    function select(label, choices) {
      const control = el('select');
      control.setAttribute('aria-label', label);
      choices.forEach(([value, text]) => control.add(new Option(text, value)));
      control.onchange = () => load(1);
      return control;
    }
    const hall = select('选择展馆', [['', '全部展馆'], ...halls.map(h => [h.label, h.label])]);
    const sort = select('排序依据', orders.map((key, i) => [key, metrics[i]]));
    const search = el('input');
    search.type = 'search';
    search.maxLength = 20;
    search.placeholder = '藏品编号';
    search.setAttribute('aria-label', '搜索藏品编号');
    const submit = el('button', 'yb-museum-action', '查找');
    submit.type = 'submit';
    filters.onsubmit = event => { event.preventDefault(); load(1); };
    filters.append(hall, sort, search, submit);
    const note = el('p', 'yb-museum-note');
    const status = el('p', 'yb-museum-status');
    status.setAttribute('role', 'status');
    const grid = el('div', 'yb-museum-flow');
    // 图片解码或旋转屏幕后，按实际高度排到下一处空位，保持视觉和键盘顺序一致。
    const layout = new ResizeObserver(entries => {
      for (const {target} of entries) target.style.gridRowEnd = `span ${target.offsetHeight + 12}`;
    });
    ui.signal.addEventListener('abort', () => layout.disconnect(), {once: true});
    const pager = el('div', 'yb-museum-pager');
    root.append(head, filters, note, status, grid, pager);
    let sequence = 0;

    async function load(page, q = search.value.trim()) {
      const current = ++sequence;
      const params = new URLSearchParams({page, page_size: 24, hall: hall.value, sort: sort.value, q});
      note.textContent = halls.find(h => h.label === hall.value)?.note || '';
      status.textContent = '正在取出藏品…';
      layout.disconnect();
      grid.replaceChildren();
      pager.replaceChildren();
      try {
        const result = await ui.request(`/museum?${params}`);
        if (current !== sequence || ui.signal.aborted) return;
        const pages = Math.ceil(result.total / result.page_size);
        status.textContent = result.total ? `共 ${result.total} 件 · 第 ${result.page} / ${pages} 页` : '没有符合条件的藏品，换个展馆或编号看看。';
        for (const item of result.items) {
          const card = el('article', 'yb-museum-card');
          const plaque = el('div', 'yb-museum-row');
          plaque.append(detail(ui, item, `${item.label} →`), ui.stat('small', '', metric(item, sort.selectedIndex)));
          card.append(zoom(ui, item), plaque);
          grid.append(card);
          layout.observe(card);
        }
        if (pages < 2) return;
        function turn(to) {
          reveal(title);
          load(to, q);
        }
        const prev = button('上一页', () => turn(page - 1));
        const next = button('下一页', () => turn(page + 1));
        prev.disabled = page === 1;
        next.disabled = page === pages;
        const jump = el('input');
        jump.type = 'number';
        jump.min = 1;
        jump.max = pages;
        jump.required = true;
        jump.value = page;
        jump.setAttribute('aria-label', `跳到第几页，共 ${pages} 页`);
        const go = () => { if (jump.reportValidity()) turn(Number(jump.value)); };
        jump.onkeydown = e => { if (e.key === 'Enter') go(); };
        pager.append(prev, jump, button('跳转', go), next);
      } catch {
        if (current !== sequence || ui.signal.aborted) return;
        status.textContent = '暂时无法读取馆藏。';
        pager.append(button('重新加载', () => load(page, q)));
      }
    }
    return (name, order) => {
      search.value = '';
      hall.value = name;
      sort.value = order;
      reveal(title);
      load(1);
    };
  }

  function museum(root, data, ui) {
    const {el, button} = ui;
    const halls = items(data, 'halls');
    const front = el('div', 'yb-museum-main');
    const all = el('div', 'yb-museum-main');
    all.hidden = true;
    root.append(front, all);
    const heading = el('div', 'yb-museum-row');
    const name = el('div');
    const title = el('h2', '', data.title);
    title.tabIndex = -1;
    name.append(el('p', 'yb-museum-eyebrow', '文化篇 · 收藏展'), title);
    const tabs = el('div', 'yb-museum-tabs');
    heading.append(name, tabs);
    front.append(heading);
    if (!items(data, 'uses').length) {
      front.append(el('p', 'yb-museum-note', '目前没有展出的藏品。'));
      return;
    }
    let order = 'uses';
    const show = gallery(all, halls, ui, () => {
      all.hidden = true;
      front.hidden = false;
      reveal(title);
    });
    function enter(hall = '', sort = order) {
      front.hidden = true;
      all.hidden = false;
      show(hall, sort);
    }
    const cabinet = el('div', 'yb-museum-cabinet');
    const feature = el('div', 'yb-museum-feature');
    feature.setAttribute('aria-live', 'polite');
    const tray = el('div', 'yb-museum-tray');
    const footer = el('div', 'yb-museum-row yb-museum-footer');
    footer.append(el('p', 'yb-museum-note', '点小图切换，点大图放大。'),
      button(`逛全馆 · ${halls[0].value} 件 →`, () => enter(), 'yb-museum-action'));
    cabinet.append(feature, tray);
    front.append(cabinet, footer);

    function choose(item, selected) {
      for (const tile of tray.children) tile.setAttribute('aria-pressed', String(tile === selected));
      const plaque = el('div', 'yb-museum-plaque');
      const special = item.tags.find(tag => tag !== '动图' && !halls.slice(0, 4).some(h => h.label === tag));
      plaque.append(el('small', '', item.value || special || '年度馆藏'), el('h3', '', item.label),
        ui.stat('p', '', `发送 ${metric(item, 0)} · ${metric(item, 1)}用过`),
        ui.stat('p', '', `出现 ${metric(item, 2)} · 跨度 ${metric(item, 3)}`), detail(ui, item, '详情与传播史 →'));
      feature.replaceChildren(zoom(ui, item), plaque);
    }
    function arrange(index) {
      order = orders[index];
      Array.from(tabs.children).forEach((tab, i) => tab.setAttribute('aria-pressed', String(i === index)));
      const group = items(data, order);
      tray.replaceChildren();
      group.forEach((item, i) => {
        const tile = button('', () => choose(item, tile), 'yb-museum-tile');
        if (item.key) tile.append(el('em', '', item.key.padStart(2, '0')));
        tile.append(picture(ui, item), el('span', '', item.label), ui.stat('small', '', metric(item, index)));
        tray.append(tile);
        if (i) tile.setAttribute('aria-pressed', 'false');
      });
      choose(group[0], tray.firstChild);
    }
    metrics.forEach((text, index) => tabs.append(button(text, () => arrange(index))));
    arrange(0);

    const directory = el('div', 'yb-museum-halls');
    halls.forEach((hall, i) => {
      const open = button('', () => enter(hall.label, ['uses', 'people', 'span', 'days'][i] || 'uses'));
      open.append(el('em', '', String(i + 1).padStart(2, '0')), el('strong', '', hall.label), ui.stat('small', '', `${hall.value} 件 →`));
      directory.append(open);
    });
    front.append(el('h3', 'yb-museum-section', '十座展馆'), directory, el('p', 'yb-museum-note', data.note));
    let partialMonth = ui.partialMonth;
    for (const block of data.blocks) {
      if (!['wall', 'champions', 'ecology'].includes(block.key) || !block.items.length) continue;
      front.append(el('h3', 'yb-museum-section', block.title));
      if (block.note) front.append(el('p', 'yb-museum-note', block.note));
      if (block.key !== 'ecology' && partialMonth) {
        front.append(el('p', 'yb-museum-note', partialMonth));
        partialMonth = '';
      }
      const grid = el('div', `yb-museum-${block.key === 'ecology' ? 'people' : 'months'}`);
      for (const item of block.items) {
        if (block.key === 'ecology') {
          const card = el('div');
          card.append(el('strong', '', item.label), ui.stat('b', '', item.value), el('p', '', item.note));
          if (item.tags.length) card.append(el('p', '', item.tags.join('、')));
          grid.append(card);
        } else {
          const tile = button('', () => ui.entry(item.entry, tile), 'yb-museum-tile');
          tile.append(picture(ui, item), ui.stat('span', '', item.value), ui.stat('small', '', item.note));
          grid.append(tile);
        }
      }
      front.append(grid);
    }
  }

  function entry(root, data, ui) {
    const {el, button} = ui;
    const [item] = items(data, 'exhibit');
    const view = el('div', 'yb-museum-entry');
    root.append(view);
    const stats = el('div', 'yb-museum-stats');
    metrics.forEach((name, i) => {
      const value = el('div', '', name);
      value.append(ui.stat('strong', '', metric(item, i)));
      stats.append(value);
    });
    view.append(el('h2', '', item.label), zoom(ui, item), el('p', 'yb-museum-note', `今年首次和末次使用 · ${item.note}`), stats);
    if (item.export_url) view.append(save(ui, item));
    for (const block of data.blocks) {
      if (block.key === 'exhibit') continue;
      view.append(el('h3', '', block.title));
      if (block.note) view.append(el('p', 'yb-museum-note', block.note));
      if (block.key === 'trend') {
        if (ui.partialMonth) view.append(el('p', 'yb-museum-note', ui.partialMonth));
        const chart = el('div', 'yb-museum-trend');
        chart.tabIndex = 0;
        chart.setAttribute('role', 'group');
        chart.setAttribute('aria-label', block.title);
        const counts = block.items[0].values;
        const max = Math.max(...counts, 1);
        counts.forEach((n, i) => {
          const col = el('div');
          const bar = el('i');
          bar.style.height = `${n / max * 74}px`;
          col.append(ui.stat('span', '', n === null ? '—' : String(n)), bar, el('span', '', `${i + 1}月`));
          chart.append(col);
        });
        view.append(chart);
        continue;
      }
      for (const row of block.items) {
        const line = el('div', 'yb-museum-line');
        if (row.clip) {
          const open = button(`${row.label} · 聊天回放 →`, () => ui.replay(row.clip, open), 'yb-museum-link');
          line.append(open);
        } else {
          if (row.image) line.append(zoom(ui, row));
          line.append(el('strong', '', row.label));
          if (row.value) line.append(ui.stat('span', '', row.value));
          if (row.note) line.append(el('small', '', row.note));
          if (row.export_url) line.append(save(ui, row));
        }
        view.append(line);
      }
    }
  }

  window.YearbookViews = window.YearbookViews || {};
  window.YearbookViews.A08 = museum;
  window.YearbookViews.T05 = entry;
})();
