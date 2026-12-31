/* 小埃的 2026 · 原话、现场入口和本人用量均以本次章节响应为准。 */
(() => {
  'use strict';
  const prefix = 'yb-bot-';

  function render(root, data, ui) {
    const el = (tag, cls, text) => ui.el(tag, prefix + cls, text);
    const note = text => el('p', 'note', text);
    const button = (text, click) => ui.button(text, click, prefix + 'button');
    const page = el('article', 'page');
    page.append(el('div', 'folio', '小埃的 2026　/　' + data.key.slice(1)),
      el('h2', 'title', data.title), ui.stat('p', prefix + 'lead', data.lead));
    if (data.note) page.append(note(data.note));
    const blocks = data.blocks || [];
    const mine = new Map(blocks.find(b => b.key === 'mine')?.items.map(i => [i.label, i.value]));

    function section(parent, block) {
      const box = el('section', 'part');
      box.append(el('h3', 'heading', block.title));
      if (block.note) box.append(note(block.note));
      parent.append(box);
      return box;
    }

    function list(parent, block) {
      const box = section(parent, block);
      const rows = el('div', block.key);
      const field = ['summary', 'contact', 'code', 'scale', 'commits', 'writing'].includes(block.key) ? ui.stat : ui.el;
      for (const item of block.items) {
        const row = el('div', 'row');
        row.append(el('span', 'label', item.label), field('strong', prefix + 'value', item.value));
        if (item.note) row.append(note(item.note));
        if (item.clip) row.append(button('回到现场', e => ui.replay(item.clip, e.currentTarget)));
        rows.append(row);
      }
      box.append(rows);
    }

    function ranks(block) {
      const box = section(page, block);
      function appendLevel(parent, path) {
        for (const item of block.items) {
          if (item.tags.length !== path.length + 1 || path.some((x, i) => x !== item.tags[i])) continue;
          const [place, people, days, ...trend] = item.values;
          const row = el('details', 'branch');
          const title = ['分类', '功能', '指令'][path.length];
          const summary = el('summary', 'branch-title', `${title}第 ${place} 名 · ${item.label}`);
          summary.append(ui.stat('b', prefix + 'count', item.value));
          const own = path.length === 1 && mine.get(item.label);
          row.append(summary, ui.stat('p', prefix + 'reach', `${people} 人 · ${days} 天` + (own ? ` · 你发过 ${own}` : '')),
            note(item.note));
          const months = el('div', 'trend');
          const max = Math.max(1, ...trend);
          trend.forEach((v, i) => {
            if (v == null) return;
            const cell = el('span', 'month', `${i + 1}月`);
            cell.append(ui.stat('b', prefix + 'number', String(v)));
            cell.style.setProperty('--level', `${100 * v / max}%`);
            months.append(cell);
          });
          row.append(months);
          if (ui.partialMonth) row.append(note(ui.partialMonth));
          if (path.length < 2) appendLevel(row, item.tags);
          parent.append(row);
        }
      }
      appendLevel(box, []);
    }

    function chart(parent, views, git) {
      const box = section(parent, git ? views[0] : {title: '大家给我发指令时，群里有多热闹？'});
      const controls = el('div', 'controls');
      const readout = el('output', 'readout');
      const grid = el('div', 'grid');
      const legend = note('');
      const modes = git ? ['提交次数', '群友发言'] : ['指令发送', '群友发言'];
      let metric = 0, view = 0, picked;
      grid.addEventListener('keydown', e => {
        if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(e.key)) return;
        e.preventDefault();
        const cells = Array.from(grid.querySelectorAll('button'));
        const current = cells.indexOf(e.target);
        const next = e.key === 'Home' ? 0 : e.key === 'End' ? cells.length - 1 :
          current + (['ArrowLeft', 'ArrowUp'].includes(e.key) ? -1 : 1);
        if (cells[next]) { cells[next].focus(); cells[next].click(); }
      });
      function draw() {
        const items = views[view].items;
        const max = Math.max(1, ...items.map(i => i.values[metric]));
        const selected = items.includes(picked) ? picked : items.find(i => i.values[metric] === max) || items[0];
        legend.textContent = `颜色越深，${modes[metric]}越多。记录不满一天也按实际数量算，斜线表示未覆盖。点击或用方向键查看两项数据。`;
        if (views[view].key === 'months' && ui.partialMonth) legend.textContent += ui.partialMonth;
        grid.replaceChildren();
        const fmt = (value, unit) => value == null ? '未覆盖' : value + unit;
        const describe = i => `${i.label} · ${modes[0]} ${fmt(i.values[0], ' 次')} · 群友发言 ${fmt(i.values[1], ' 条')}`;
        const calendar = git || views[view].key === 'days';
        for (const item of items) {
          const label = calendar ? item.label.slice(-2) : item.label;
          if (calendar && (item === items[0] || label === '01')) {
            grid.append(el('span', 'divider', Number(item.label.slice(5, 7)) + ' 月'));
          }
          const cell = button(label, () => {
            const previous = grid.querySelector('[aria-pressed=true]');
            previous.tabIndex = -1;
            previous.setAttribute('aria-pressed', 'false');
            picked = item;
            cell.tabIndex = 0;
            cell.setAttribute('aria-pressed', 'true');
            readout.textContent = describe(item);
          });
          const value = item.values[metric];
          cell.dataset.tone = value == null ? 'none' : String(Math.ceil(Math.sqrt(value / max) * 4));
          cell.tabIndex = item === selected ? 0 : -1;
          cell.setAttribute('aria-pressed', String(item === selected));
          cell.setAttribute('aria-label', describe(item));
          cell.title = describe(item);
          grid.append(cell);
        }
        readout.textContent = describe(selected);
        Array.from(controls.children).forEach((b, i) => {
          b.setAttribute('aria-pressed', String(i < 2 ? i === metric : i - 2 === view));
        });
      }
      modes.forEach((name, i) => controls.append(button(name, () => { metric = i; draw(); })));
      if (!git) views.forEach((v, i) => controls.append(button(v.title, () => { view = i; draw(); })));
      box.append(controls, legend, readout, grid);
      draw();
    }

    function menus(block) {
      const box = section(page, block);
      const controls = el('div', 'controls');
      const slider = el('input', 'slider');
      slider.type = 'range';
      slider.min = '0';
      slider.max = String(block.items.length - 1);
      slider.setAttribute('aria-label', '历史菜单快照');
      const date = el('output', 'readout');
      const text = el('pre', 'menu');
      const back = button('上一版', () => show(+slider.value - 1));
      const next = button('下一版', () => show(+slider.value + 1));
      function show(i) {
        const item = block.items[i];
        slider.value = String(i);
        back.disabled = i === 0;
        next.disabled = i === block.items.length - 1;
        date.textContent = `${i + 1} / ${block.items.length}　${item.label}`;
        slider.setAttribute('aria-valuetext', date.textContent);
        text.textContent = item.value;
        text.scrollTop = 0;
      }
      slider.addEventListener('input', () => show(+slider.value));
      text.tabIndex = 0;
      controls.append(back, slider, next);
      if (block.items.length > 1) box.append(controls);
      box.append(date, text);
      show(0);
    }

    const technical = el('details', 'technical');
    technical.append(el('summary', 'branch-title', '展开技术细节 · 规模、版本和提交日历'));
    for (const b of blocks) {
      switch (b.key) {
        case 'ranks': ranks(b); break;
        case 'months': chart(page, blocks.filter(x => ['months', 'days', 'hours'].includes(x.key)), false); break;
        case 'days': case 'hours': break;
        case 'menus': menus(b); break;
        case 'calendar': chart(technical, [b], true); break;
        case 'scale': case 'commits': list(technical, b); break;
        default: list(page, b);
      }
    }
    if (technical.childElementCount > 1) page.append(technical);
    root.append(page);
  }

  window.YearbookViews = window.YearbookViews || {};
  for (const key of ['C01', 'C02', 'C03', 'C04', 'C05']) window.YearbookViews[key] = render;
})();
