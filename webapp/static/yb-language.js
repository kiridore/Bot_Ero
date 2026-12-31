(() => {
  'use strict';
  const css = 'yb-language-';
  const block = (page, key) => page.blocks.find(b => b.key === key);
  const list = (page, key) => block(page, key)?.items || [];

  function heading(root, page, ui) {
    root.classList.add(css + (page.key === 'A07' ? 'page' : 'entry'));
    root.append(ui.el('p', css + 'kicker', page.key === 'A07' ? '我们的 2026　／　群聊文化' : '板油大辞典　／　词条'),
      ui.el('h2', '', page.title), ui.stat('p', css + 'intro', page.lead), ui.el('p', css + 'note', page.note));
  }

  function entryLink(item, ui, label = item.label) {
    return ui.button(label, e => ui.entry(item.entry, e.currentTarget), css + 'word');
  }

  function choices(ui, parent, name, labels, select) {
    const row = ui.el('div', css + 'choices');
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', name);
    labels.forEach((label, index) => {
      const button = ui.button(label, () => {
        for (const option of row.children) option.setAttribute('aria-pressed', String(option === button));
        select(index);
      });
      button.setAttribute('aria-pressed', String(!index));
      row.append(button);
    });
    parent.append(row);
  }

  function dictionary(root, page, ui) {
    const {el} = ui;
    const tools = el('div', css + 'tools');
    const controls = el('div', css + 'range');
    const status = el('p', css + 'status');
    status.setAttribute('role', 'status');
    const cloud = el('div', css + 'cloud');
    const directory = el('details', css + 'directory');
    const summary = el('summary');
    const search = el('input');
    search.type = 'search';
    search.placeholder = '搜索词条';
    search.setAttribute('aria-label', '在本栏查找词条');
    const found = el('div', css + 'links');
    const more = ui.button('继续查看', () => showResults(true));
    directory.append(summary, search, found, more);
    root.append(tools, controls, status);
    if (ui.partialMonth) root.append(el('p', css + 'note', ui.partialMonth));
    root.append(cloud, el('p', css + 'note',
      '在这段时间里，至少两人用过、合计出现三次以上的词才进词云。按次数取前 300 个，字越大，用得越多。'), directory);
    let key = 'words', start = 1, end = 12;

    function showResults(append = false) {
      const query = search.value.trim();
      const results = list(page, key).filter(item => item.label.includes(query));
      if (!append) found.replaceChildren();
      const offset = found.childElementCount;
      for (const item of results.slice(offset, offset + 30)) {
        found.append(entryLink(item, ui, `${item.label} · ${item.value}`));
      }
      if (!results.length) found.append(el('p', css + 'note', '没有找到相符的词条。'));
      more.hidden = found.childElementCount >= results.length;
    }
    search.oninput = () => showResults();

    function draw() {
      const words = list(page, key);
      const ranks = list(page, key + '-windows').find(item => item.key === `${start}-${end}`)?.values || [];
      const span = start === end ? `${start} 月` : `${start} — ${end} 月`;
      status.textContent = `${span}　·　${block(page, key).title}　·　${ranks.length} 个词`;
      cloud.replaceChildren();
      if (!ranks.length) {
        cloud.append(el('p', '', '这段时间没有符合条件的词。'));
        return;
      }
      let peak;
      for (const rank of ranks) {
        const item = words[rank];
        const count = item.values.slice(start - 1, end).reduce((sum, n) => sum + (n ?? 0), 0);
        peak ??= count;
        const word = entryLink(item, ui);
        word.title = `${item.label} · ${count.toLocaleString('zh-CN')} 次`;
        word.setAttribute('aria-label', word.title);
        word.style.setProperty('--yb-language-weight', Math.sqrt(count / peak));
        cloud.append(word);
      }
    }

    function setMode(mode) {
      controls.replaceChildren();
      if (mode === 1 || mode === 2) {
        const quarter = mode === 1;
        const selector = el('select');
        selector.setAttribute('aria-label', quarter ? '选择季度' : '选择月份');
        for (let i = 1; i <= (quarter ? 4 : 12); i++) {
          selector.add(new Option(quarter ? `第${'一二三四'[i - 1]}季度` : `${i} 月`, String(i)));
        }
        selector.onchange = () => {
          end = +selector.value * (quarter ? 3 : 1);
          start = end - (quarter ? 2 : 0);
          draw();
        };
        selector.value = String(quarter ? Math.ceil(start / 3) : start);
        controls.append(selector);
        selector.onchange();
      } else if (mode === 3) {
        for (const side of ['起始月', '结束月']) {
          const label = el('label', '', side);
          const slider = el('input');
          const output = el('output');
          slider.type = 'range';
          slider.min = '1';
          slider.max = '12';
          slider.setAttribute('aria-label', side);
          slider.oninput = () => {
            if (side === '起始月') start = Math.min(+slider.value, end);
            else end = Math.max(+slider.value, start);
            slider.value = String(side === '起始月' ? start : end);
            output.textContent = `${slider.value} 月`;
            slider.setAttribute('aria-valuetext', output.textContent);
            draw();
          };
          slider.value = String(side === '起始月' ? start : end);
          label.append(slider, output);
          controls.append(label);
          slider.oninput();
        }
      } else {
        start = 1;
        end = 12;
        draw();
      }
    }

    function setKind(index) {
      key = index ? 'families' : 'words';
      directory.hidden = !list(page, key).length;
      summary.textContent = `${block(page, key).title} · 查阅全部 ${list(page, key).length} 条`;
      search.value = '';
      showResults();
      draw();
    }
    if (list(page, 'families').length) choices(ui, tools, '统计方式', ['原始写法', '确认词族'], setKind);
    choices(ui, tools, '词云时段', ['全年', '季度', '月份', '滑动区间'], setMode);
    setKind(0);
  }

  function figures(root, group, ui) {
    if (!group?.items?.length) return;
    const panel = ui.el('div', css + 'figures');
    for (const item of group.items) {
      const cell = ui.el('div');
      cell.append(ui.el('span', '', item.label), ui.stat('strong', '', item.value));
      panel.append(cell);
    }
    root.append(ui.el('h3', '', group.title));
    if (group.note) root.append(ui.el('p', css + 'note', group.note));
    root.append(panel);
  }

  function monthWall(root, page, ui) {
    const months = page.blocks.filter(b => b.key.startsWith('month-'));
    if (!months.length) return;
    const {el} = ui;
    root.append(el('h3', '', '每月热门词'), el('p', css + 'note',
      '最高频词是当月出现次数最多的词。代表词不一定用得最多，但这个月用得比其他月份更频繁。'));
    if (ui.partialMonth && !block(page, 'words')) root.append(el('p', css + 'note', ui.partialMonth));
    if (months.some(month => month.items.some(item => item.key === 'relative'))) {
      const method = el('details');
      method.append(el('summary', '', '代表词怎么选？'), el('p', css + 'note',
        '当月至少两人用过、合计出现至少五次，才参与排名。倍数是当月词频除以其余月份合起来的词频。两边的词频都按（词次 + 0.5）/（总词次 + 1）平滑，排名按平滑对数优势比计算。'));
      root.append(method);
    }
    const wall = el('div', css + 'wall');
    for (const month of months) {
      const section = el('section');
      section.append(el('h4', '', month.title));
      for (const [key, title] of [['peak', '最高频词'], ['relative', '代表词']]) {
        const words = month.items.filter(w => w.key === key);
        if (!words.length) continue;
        section.append(el('p', css + 'note', title));
        for (const item of words) {
          const link = entryLink(item, ui);
          link.append(ui.stat('span', '', item.value));
          if (item.note) link.append(el('small', '', item.note));
          section.append(link);
        }
      }
      wall.append(section);
    }
    root.append(wall);
  }

  function sceneGrid(items, ui) {
    const {el} = ui;
    const grid = el('div', css + 'scenes');
    for (const item of items) {
      const card = el('article');
      card.append(el('p', css + 'note', item.tags.slice(0, 2).join(' · ')));
      if (item.image) {
        const photo = ui.button('', e => ui.zoom(item.image, e.currentTarget, item.tags.includes('动图')));
        if (item.tags.includes('动图') && !item.thumb) photo.textContent = '查看动图';
        else {
          const img = el('img');
          img.alt = '放大这张复读图';
          photo.append(img);
          ui.image(img, item.thumb || item.image);
        }
        card.append(photo);
      } else card.append(el('blockquote', '', item.label));
      card.append(ui.stat('strong', '', item.value), el('p', css + 'note', item.note));
      if (item.clip) card.append(ui.button('重温现场', e => ui.replay(item.clip, e.currentTarget)));
      grid.append(card);
    }
    return grid;
  }

  window.YearbookViews = window.YearbookViews || {};
  window.YearbookViews.A07 = (root, data, ui) => {
    heading(root, data, ui);
    if (block(data, 'words')) dictionary(root, data, ui);
    figures(root, block(data, 'lab'), ui);
    const endings = list(data, 'endings');
    if (endings.length) {
      const line = ui.el('div', css + 'links');
      line.append(ui.el('span', css + 'note', '写在句尾'));
      for (const item of endings) line.append(entryLink(item, ui, `${item.label} · ${item.value}`));
      root.append(line);
    }
    monthWall(root, data, ui);
    figures(root, block(data, 'rounds'), ui);
    const scenes = block(data, 'scenes');
    if (scenes?.items.length) {
      const details = ui.el('details');
      details.append(ui.el('summary', '', `${scenes.title} · ${scenes.items.length} 条`));
      details.addEventListener('toggle', () => {
        if (details.open && details.childElementCount === 1) details.append(sceneGrid(scenes.items, ui));
      });
      root.append(details);
    }
  };

  function trendChart(trend, ui) {
    const {el} = ui;
    const peak = Math.max(1, ...trend);
    const chart = el('div', css + 'trend');
    chart.tabIndex = 0;
    chart.setAttribute('role', 'group');
    chart.setAttribute('aria-label', '逐月出现次数，可横向滚动');
    for (const [month, count] of trend.entries()) {
      const bar = el('div');
      const fill = el('i');
      fill.style.height = `${100 * count / peak}px`;
      bar.append(ui.stat('span', '', count == null ? '未覆盖' : String(count)), fill, el('span', '', `${month + 1}月`));
      chart.append(bar);
    }
    return chart;
  }

  window.YearbookViews.T04 = (root, data, ui) => {
    const {el} = ui;
    heading(root, data, ui);
    const trend = list(data, 'trend')[0]?.values;
    if (trend?.length) {
      root.append(el('h3', '', '逐月出现次数'));
      if (ui.partialMonth) root.append(el('p', css + 'note', ui.partialMonth));
      root.append(el('p', css + 'swipe', '左右滑动查看全年 →'), trendChart(trend, ui));
    }
    figures(root, block(data, 'life'), ui);
    for (const key of ['spellings', 'clips']) {
      const group = block(data, key);
      if (!group?.items.length) continue;
      const line = el('div', css + 'links');
      for (const item of group.items) {
        if (item.clip) line.append(ui.button(`重温 ${item.label}`, e => ui.replay(item.clip, e.currentTarget)));
        else line.append(entryLink(item, ui, `${item.label} · ${item.value}`));
      }
      root.append(el('h3', '', group.title), line);
    }
  };
})();
