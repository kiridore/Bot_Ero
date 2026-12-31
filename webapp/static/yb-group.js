(() => {
  'use strict';
  const fmt = n => n.toLocaleString('zh-CN', {maximumFractionDigits: 2});
  const pad = n => String(n).padStart(2, '0');
  const time = minute => `${pad(Math.floor(minute / 60))}:${pad(minute % 60)}`;
  const monthOf = item => Number(item.label.slice(5, 7));
  const labels = ['消息量', '日均消息', '发言人数', '人均消息', '环比'];
  const units = ['条', '条/日', '人', '条/人', '%'];
  const value = (v, i) => v == null ? '—' : `${i === 4 && v > 0 ? '+' : ''}${fmt(v)} ${units[i]}`;
  const palette = ['#375d4e', '#bd734c', '#7c9d86', '#b4965d', '#597891', '#885644', '#537b67', '#b48788', '#93a355', '#44686b'];
  const prefix = 'yb-group-';
  const el = (tag, name, text) => {
    const node = document.createElement(tag);
    if (name) node.className = prefix + name;
    if (text != null) node.textContent = text;
    return node;
  };
  const note = text => el('p', 'note', text);
  const live = () => {
    const node = el('div', 'readout');
    node.setAttribute('aria-live', 'polite');
    return node;
  };
  const pressed = (node, state) => node.setAttribute('aria-pressed', String(state));
  function duration(ms) {
    ms = Math.round(ms);
    const h = Math.floor(ms / 3600000), m = Math.floor(ms / 60000) % 60, s = (ms % 60000) / 1000;
    return (h ? `${fmt(h)} 小时 ` : '') + (m ? `${m} 分 ` : '') + (s || !ms ? `${s} 秒` : '');
  }
  function tabs(ui, options, selected, change) {
    const node = el('div', 'tabs');
    options.forEach((option, index) => {
      const button = ui.button(option, () => {
        for (const b of node.children) pressed(b, b === button);
        change(index);
      });
      pressed(button, index === selected);
      node.append(button);
    });
    return node;
  }
  function replay(ui, item, target, label = '回到那一刻 →') {
    if (item.clip) target.append(ui.button(label, e => ui.replay(item.clip, e.currentTarget), prefix + 'link'));
  }
  function section(parent, title, text) {
    const node = el('section', 'figure');
    node.append(el('h3', '', title));
    if (text) node.append(note(text));
    parent.append(node);
    return node;
  }
  function barPlot(ui, values, chosen, describe, select, stacked) {
    const plot = el('div', 'plot');
    const max = Math.max(0, ...values), min = Math.min(0, ...values), span = max - min || 1;
    plot.style.setProperty('--zero', `${-min / span * 100}%`);
    plot.style.setProperty('--columns', values.length);
    if (values.length === 24) plot.classList.add(prefix + 'hours');
    values.forEach((v, i) => {
      const button = ui.button('', () => select(i));
      button.disabled = v == null;
      button.title = describe(i);
      button.setAttribute('aria-label', button.title);
      pressed(button, i === chosen);
      button.style.setProperty('--h', `${Math.abs(v || 0) / span * 100}%`);
      const bar = el('i', 'bar');
      if (v < 0) button.dataset.negative = 'true';
      if (v == null) button.append(el('span', 'void', '—'));
      else if (stacked) stacked(bar, i);
      else button.append(ui.stat('strong', '', fmt(v)));
      button.append(bar, el('b', '', values.length === 12 ? i + 1 : pad(i)));
      plot.append(button);
    });
    return plot;
  }
  function selectBar(plot, i) {
    Array.from(plot.children).forEach((b, index) => pressed(b, index === i));
  }
  // 热力图只占一个 Tab 位置，方向键逐格移动；触屏也可直接点选。
  function heatKeys(grid, columns) {
    grid.addEventListener('keydown', event => {
      const step = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -columns, ArrowDown: columns}[event.key];
      if (!step) return;
      event.preventDefault();
      const cells = Array.from(grid.querySelectorAll('button'));
      let i = cells.indexOf(event.target) + step;
      while (cells[i]?.disabled) i += step;
      if (cells[i]) {
        cells[i].focus();
        cells[i].click();
      }
    });
  }
  function tile(ui, text, count, max, select) {
    const b = ui.button('', () => select(b), prefix + 'tile');
    b.setAttribute('aria-label', text);
    b.title = text;
    b.tabIndex = -1;
    b.disabled = count == null;
    b.dataset.level = count ? Math.ceil(5 * Math.sqrt(count / max)) : 0;
    return b;
  }
  function mark(grid, button) {
    const prev = grid.querySelector('[aria-pressed=true]');
    if (prev) { pressed(prev, false); prev.tabIndex = -1; }
    pressed(button, true);
    button.tabIndex = 0;
  }
  function legend(node) {
    const line = el('div', 'legend', '少');
    for (let i = 0; i <= 5; i++) {
      const swatch = el('i', 'tile');
      swatch.dataset.level = i;
      line.append(swatch);
    }
    line.append('多');
    node.append(line);
  }

  function overview(page, blocks, ui) {
    const [total, speakers, active] = blocks.volume.items[0].values;
    const [seconds] = blocks.reading.items[0].values;
    const [books, pages, chars] = blocks.books.items[0].values;
    const acts = el('div', 'acts');
    page.append(acts);
    const scenes = [
      [blocks.volume, fmt(total), '条消息', `${fmt(speakers)} 位发言者，${active} 天有消息。`],
      [blocks.reading, duration(seconds * 1000), '', seconds >= 60 ? `折合约 ${fmt(seconds)} 秒。` : ''],
      [blocks.books, fmt(books), '册', `文字共 ${fmt(chars)} 字，约 ${fmt(pages)} 页。`]
    ];
    scenes.forEach(([block, big, unit, description], i) => {
      const scene = section(acts, `0${i+1}　${block.title}`);
      const number = ui.stat('div', prefix + 'number', big);
      number.append(el('span', '', unit));
      scene.append(number);
      if (description) scene.append(ui.stat('p', '', description));
      scene.append(note(block.note));
    });
    const mix = section(page, '04　' + blocks.mix.title, blocks.mix.note);
    const groups = el('div', 'pair');
    for (const [key, unit] of [['messages', '条'], ['elements', '次']]) {
      const list = el('div', 'strips');
      list.append(el('h4', '', key === 'messages' ? '按消息' : '按元素'));
      const items = blocks.mix.items.filter(i => i.key === key);
      const high = Math.max(1, ...items.map(i => +i.value));
      for (const item of items) {
        const line = el('div', 'strip', item.label);
        const bar = el('i');
        bar.style.width = `${+item.value / high * 100}%`;
        line.append(bar, ui.stat('span', '', `${fmt(+item.value)} ${unit}`));
        list.append(line);
      }
      groups.append(list);
    }
    mix.append(groups);
  }

  function pulse(page, blocks, ui, state, animate) {
    const [total, days, people] = blocks.summary.items[0].values;
    const months = Array.from({length: 12}, (_, i) => blocks.months.items.find(m => monthOf(m) === i + 1));
    const hero = el('div', 'hero'), words = live(), giant = el('div', 'giant');
    hero.append(words, giant);
    const header = el('div', 'head');
    const area = el('div', 'monthly'), detail = live();
    const main = el('section', 'main');
    main.append(hero, header, area, detail);
    page.append(main);
    const peak = () => months.filter(m => m?.tags.includes('peak' + state.metric));
    if (!state.day) {
      const initial = peak()[0] || blocks.months.items[0];
      state.day = blocks.days.items.filter(d => monthOf(d) === monthOf(initial))
        .reduce((a, b) => a.values[0] >= b.values[0] ? a : b).label;
    }
    const selectedMonth = () => +state.day.slice(5, 7) - 1;
    let plot;
    function draw() {
      const i = state.metric, best = peak(), v = best[0]?.values[i];
      const questions = ['哪个月最热闹？', '按日均算，哪个月的消息最多？', '哪个月发言的人最多？', '哪个月人均发消息最多？', '哪个月的消息量环比最高？'];
      const names = best.map(m => monthOf(m) + ' 月').join('、');
      const tie = best.length > 1;
      const phrases = [tie ? '各有' : '有', '平均每天有', tie ? '各有' : '有', '平均每人发了', '消息量环比为'];
      const caption = !total ? '这段时间没有发言记录。'
        : v == null ? '没有足够的记录来算环比。'
        : `${names}${tie ? '并列最高，' : ''}${phrases[i]} ${fmt(v)} ${i === 2 ? '位发言者' : i === 4 ? '%' : '条消息'}。`;
      words.replaceChildren(el('h2', '', questions[i]), el('p', '', caption));
      const overall = [total, total/days, people, people ? total/people : null, v][i];
      giant.replaceChildren(ui.stat('bdi', '', overall == null ? '—' : fmt(overall) + (i === 4 ? '%' : '')));
      giant.append(el('span', '', ['消息总数 · 条', '日均消息 · 条', '发言人数 · 人', '人均消息 · 条', '最高月环比'][i]));
      const values = months.map(m => m?.values[i] ?? null);
      plot = barPlot(ui, values, selectedMonth(), j => `${j+1} 月 · ${value(values[j], i)}`, chooseMonth);
      area.replaceChildren(plot);
      animate(plot, 'month-' + i);
    }
    header.append(tabs(ui, labels, state.metric, i => { state.metric = i; draw(); }), note('点月份看详情'));
    draw();
    const monthTable = el('details', 'table');
    monthTable.append(el('summary', '', '查看每月数据和计算方法'));
    const table = el('table'), row = el('tr');
    for (const label of ['月份', ...labels, '统计天数']) row.append(el('th', '', label));
    table.append(row);
    months.forEach((m, i) => {
      const tr = el('tr');
      tr.append(el('th', '', `${i+1} 月`));
      for (let j = 0; j < 5; j++) tr.append(el('td', '', value(m?.values[j], j)));
      tr.append(el('td', '', m?.values[5] ?? '—'));
      table.append(tr);
    });
    const scroll = el('div', 'scroll');
    scroll.tabIndex = 0;
    scroll.append(table);
    monthTable.append(scroll, note('日均按统计范围内的自然日算，人均按当月发言人数算。环比是消息量比上月增减的百分比。上月没有消息或不在统计范围内，就用「—」表示。'));
    main.append(monthTable);
    const calendar = section(page, '群聊日历', '一格一天。点一下，看看那天几点最热闹。');
    const controls = el('div', 'head');
    legend(controls);
    const picker = el('input');
    picker.type = 'date';
    picker.setAttribute('aria-label', '选择日期');
    picker.min = blocks.days.items[0].label;
    picker.max = blocks.days.items.at(-1).label;
    picker.onchange = () => { chooseDay(lookup.has(picker.value) ? picker.value : state.day); };
    controls.append(picker);
    const grid = el('div', 'calendar');
    const lookup = new Map(blocks.days.items.map(d => [d.label, d]));
    const high = Math.max(1, ...blocks.days.items.map(d => d.values[0]));
    const tiles = new Map();
    for (let m = 1; m <= 12; m++) {
      const month = el('div', 'month');
      month.append(el('b', '', m + '月'));
      const length = new Date(2026, m, 0).getDate();
      for (let d = 1; d <= length; d++) {
        const key = `2026-${pad(m)}-${pad(d)}`, day = lookup.get(key);
        const b = tile(ui, `${key} · ${day ? fmt(day.values[0]) + ' 条' : '不在统计范围内'}`,
          day?.values[0], high, () => chooseDay(key));
        month.append(b);
        tiles.set(key, b);
      }
      grid.append(month);
    }
    heatKeys(grid, 7);
    calendar.append(controls, grid, note('每月从 1 日往右看。空框表示这一天不在统计范围内。'));
    const daily = live(), density = el('div', 'density');
    calendar.append(daily, density);
    const members = section(page, '这一年，谁在说话？', '默认显示发消息最多的十位，其余归在「其他」。点名字高亮，再点取消，可以同时选几位。');
    const highlight = comparisons(members, blocks.people.items, months, ui, state, chooseMonth, selectedMonth);
    const trend = section(page, '每个月有多少人发过消息？', '每人每月只算一次，不看谁在线、谁刚入群。');
    const counts = months.map(m => m?.values[2] ?? null);
    const trendPlot = barPlot(ui, counts, selectedMonth(), i => `${i+1} 月 · ${value(counts[i], 2)}`, chooseMonth);
    const trendNote = live();
    trend.append(trendPlot, trendNote);
    animate(trendPlot, 'people');
    function chooseMonth(index) {
      const day = blocks.days.items.find(d => monthOf(d) === index + 1);
      if (day) chooseDay(day.label);
    }
    function chooseDay(day) {
      state.day = picker.value = day;
      mark(grid, tiles.get(day));
      const i = selectedMonth(), m = months[i], d = lookup.get(day);
      selectBar(plot, i);
      selectBar(trendPlot, i);
      const before = counts[i-1], change = counts[i] - before;
      trendNote.textContent = `${i+1} 月 · ${counts[i]} 人` + (before == null ? '' : change === 0 ? '，与上月相同' : `，比上月${change > 0 ? '多' : '少'} ${Math.abs(change)} 人`);
      highlight();
      const text = el('div', 'head');
      text.append(el('strong', '', `${i+1} 月`), ui.stat('span', '', `${fmt(m.values[0])} 条消息　日均 ${fmt(m.values[1])} 条　${m.values[2]} 位发言者`),
        ui.stat('p', prefix + 'note', `人均 ${m.values[3] == null ? '—' : fmt(m.values[3]) + ' 条'} · 环比 ${value(m.values[4], 4)} · ${m.values[5]} 天`));
      detail.replaceChildren(text);
      const first = blocks.clips.items.find(c => monthOf(c) === i + 1);
      if (first) replay(ui, first, detail, `重温 ${i+1} 月 ${+first.label.slice(8)} 日的片段 →`);
      daily.replaceChildren(el('strong', '', `${i+1} 月 ${+day.slice(8)} 日`), ui.stat('span', '', `${fmt(d.values[0])} 条 · ${d.values[1]} 人 · 图片 ${d.values[2]} 张`));
      for (const clip of blocks.clips.items.filter(c => c.label === day)) replay(ui, clip, daily, `重温 ${time(clip.values[0])} 的片段 →`);
      densityView(density, blocks, ui, state);
    }
    chooseDay(state.day);
  }
  function densityView(root, blocks, ui, state) {
    const day = state.day;
    const counts = Array(1440).fill(0);
    for (const source of [blocks.density, blocks['bot-density']]) {
      let pos = 0;
      for (const v of source?.items.find(d => d.label === day)?.values || []) {
        if (v < 0) pos -= v;
        else counts[pos++] += v;
      }
    }
    const [start, end] = blocks.intervals.items.find(d => d.label === day)?.values || [0, 86399999];
    const head = el('div', 'head'), body = el('div', 'scroll'), readout = live();
    const stamp = ms => time(Math.floor(ms / 60000)) + ':' + pad(Math.floor(ms / 1000) % 60);
    head.append(tabs(ui, ['每 10 分钟', '每分钟'], state.minute ? 1 : 0, i => { state.minute = !!i; show(); }),
      note(`${stamp(start)} 至 ${stamp(end)}，按格子划分时段，不从每条消息开始算。`));
    const hint = note('左右滑动查看其余分钟。');
    root.replaceChildren(head, readout, hint, body);
    function show() {
      const step = state.minute ? 1 : 10, columns = 60 / step;
      const cells = [];
      for (let t = 0; t < 1440; t += step) {
        const a = t * 60000, z = (t + step) * 60000 - 1;
        const n = a <= end && z >= start ? counts.slice(t, t + step).reduce((x, y) => x + y) : null;
        const from = n != null && a < start ? stamp(start) : time(t);
        const to = n != null && z > end ? stamp(end) : time(t + step);
        cells.push({n, text: `${from}–${to}　${n == null ? '不在统计范围内' : fmt(n) + ' 条'}`});
      }
      const high = Math.max(...cells.map(c => c.n)), grid = el('div', 'matrix');
      grid.style.setProperty('--cols', columns);
      if (state.minute) grid.classList.add(prefix + 'fine');
      grid.append(el('span', '', '分钟'));
      for (let i = 0; i < columns; i++) grid.append(el('span', '', state.minute && i % 5 ? '' : pad(i * step)));
      const peak = cells.findIndex(c => c.n === high);
      cells.forEach((cell, i) => {
        if (i % columns === 0) grid.append(el('b', '', pad(Math.floor(i / columns)) + ' 时'));
        const choose = button => { mark(grid, button); readout.textContent = cell.text; };
        const b = tile(ui, cell.text, cell.n, high, choose);
        grid.append(b);
        if (i === peak) choose(b);
      });
      heatKeys(grid, columns);
      body.replaceChildren(grid);
      const active = grid.querySelector('[aria-pressed=true]');
      body.scrollLeft = active.offsetLeft - (body.clientWidth - grid.firstChild.offsetWidth - active.offsetWidth) / 2;
      hint.hidden = grid.offsetWidth <= body.clientWidth;
    }
    show();
  }

  function comparisons(parent, people, months, ui, state, chooseMonth, selectedMonth) {
    const list = el('details', 'members');
    const selections = el('div', 'checks'), legend = el('div', 'names'), holder = el('div', 'stack'), detail = live();
    const summary = el('summary', '', '另选发言者');
    const search = el('input');
    search.type = 'search';
    search.placeholder = '按昵称查找';
    search.setAttribute('aria-label', '按昵称查找发言者');
    search.oninput = () => {
      for (const label of selections.children) label.hidden = !label.textContent.includes(search.value.trim());
    };
    list.append(summary, search, selections);
    list.hidden = !people.length;
    parent.append(list, legend, holder, detail);
    const chosen = new Set(state.picks || people.slice(0, 10).map(p => p.key));
    const highlights = new Set();
    const dim = index => String(highlights.size > 0 && !highlights.has(index));
    people.forEach(person => {
      const label = el('label'), input = el('input');
      input.type = 'checkbox';
      input.checked = chosen.has(person.key);
      input.onchange = () => {
        if (input.checked) chosen.add(person.key);
        else chosen.delete(person.key);
        state.picks = Array.from(chosen);
        draw();
      };
      label.append(input, `${person.label} · ${person.value} 天`);
      selections.append(label);
    });
    let plot, items;
    const sums = months.map(m => m?.values[0] ?? null);
    function highlight() {
      const i = selectedMonth();
      selectBar(plot, i);
      detail.replaceChildren(ui.stat('strong', '', `${i+1} 月 · ${fmt(sums[i])} 条`));
      items.forEach((p, index) => {
        const line = el('div', 'compare', p.label);
        const span = ui.stat('span', '', fmt(p.values[i]) + ' 条');
        line.append(span);
        line.style.setProperty('--color', p.color);
        line.dataset.dim = dim(index);
        detail.append(line);
      });
    }
    function draw() {
      items = people.filter(p => chosen.has(p.key)).map((p, i) => ({...p, color: palette[i % palette.length]}));
      const rest = sums.map((sum, i) => sum - items.reduce((acc, p) => acc + p.values[i], 0));
      items.push({label: '其他', values: rest, color: '#c7c4aa'});
      highlights.clear();
      legend.replaceChildren();
      items.forEach((p, index) => {
        const b = ui.button(p.label, () => {
          if (highlights.has(index)) highlights.delete(index);
          else highlights.add(index);
          pressed(b, highlights.has(index));
          for (const bar of plot.querySelectorAll('i > span')) bar.dataset.dim = dim(Number(bar.dataset.index));
          highlight();
        });
        b.style.setProperty('--color', p.color);
        pressed(b, false);
        legend.append(b);
      });
      plot = barPlot(ui, sums, selectedMonth(), i => `${i+1} 月 · ${value(sums[i], 0)}`, chooseMonth, (bar, i) => {
        items.forEach((p, j) => {
          if (!p.values[i]) return;
          const chunk = el('span');
          chunk.title = `${p.label} · ${fmt(p.values[i])} 条`;
          chunk.dataset.index = j;
          chunk.style.background = p.color;
          chunk.style.height = `${p.values[i] / sums[i] * 100}%`;
          bar.append(chunk);
        });
      });
      holder.replaceChildren(plot);
      highlight();
    }
    draw();
    return highlight;
  }

  function rhythm(page, blocks, ui, state, animate) {
    const hours = blocks.hours.items[0].values, high = Math.max(...hours);
    const peaks = hours.flatMap((v, i) => v === high ? [pad(i)] : []);
    const head = high ? `${peaks.join(' 点、')} 点${peaks.length > 1 ? '的消息数并列第一' : '最热闹'}。` : '这段时间没有发言记录。';
    page.append(el('h2', '', head));
    function hourChart(target, counts, key) {
      const initial = counts.indexOf(Math.max(...counts)), report = live();
      const describe = i => `${pad(i)}:00–${pad(i)}:59　${fmt(counts[i])} 条`;
      const plot = barPlot(ui, counts, initial, describe, i => {
        selectBar(plot, i);
        report.textContent = describe(i);
      });
      report.textContent = describe(initial);
      target.append(plot, report);
      animate(plot, key);
    }
    const hourly = section(page, '一天的二十四格', '按北京时间统计。点一格，看这个钟点一共发了多少条消息。');
    hourChart(hourly, hours, 'hours');
    const week = section(page, '同一个钟点，星期几最热闹？');
    legend(week);
    const matrix = el('div', 'matrix'), reportDay = live();
    matrix.style.setProperty('--cols', 24);
    matrix.append(el('span'));
    for (let i = 0; i < 24; i++) matrix.append(el('span', '', i % 2 ? '' : i));
    const peak = Math.max(...blocks.week.items.flatMap(d => d.values));
    blocks.week.items.forEach(d => {
      matrix.append(el('b', '', d.label.slice(-1)));
      d.values.forEach((v, i) => {
        const text = `${d.label} ${pad(i)}:00–${pad(i)}:59　${fmt(v)} 条`;
        const select = button => { mark(matrix, button); reportDay.textContent = text; };
        const button = tile(ui, text, v, peak, select);
        matrix.append(button);
        if (!reportDay.textContent && v === peak) select(button);
      });
    });
    heatKeys(matrix, 24);
    week.append(matrix, reportDay);
    const [nights, median, mean] = blocks.quiet.items[0].values;
    const quiet = section(page, '夜深了，群里能安静多久？', '每晚 22:00 到次日 11:00，找出群里连续没消息的最长一段时间。这不代表谁睡了多久。');
    if (nights) quiet.append(ui.stat('p', prefix + 'answer', `中位数 ${duration(median)}`),
      ui.stat('p', prefix + 'note', `${nights} 个夜晚 · 平均约 ${duration(Math.round(mean / 1000) * 1000)}`));
    else quiet.append(note('夜间记录不足，算不出时长。'));
    const early = hours.slice(0, 8);
    const morning = section(page, '从深夜到清晨');
    morning.append(ui.stat('p', prefix + 'note', `00:00–08:00，共 ${fmt(early.reduce((sum, n) => sum + n, 0))} 条消息。`));
    hourChart(morning, early, 'morning');
  }

  function records(page, blocks, ui) {
    page.append(el('h2', '', '这段时间的群聊纪录'));
    const cards = el('div', 'cards');
    page.append(cards);
    Object.values(blocks).forEach((block, i) => {
      const card = section(cards, pad(i+1) + '　' + block.title);
      const [winner] = block.items;
      if (!winner) {
        card.append(el('p', 'answer', '没有符合条件的记录'), note(block.note));
        return;
      }
      const [best, second, samples] = winner.values;
      const show = n => winner.value === '毫秒' ? (n === 0 && winner.note === '同秒' ? '同秒' : duration(n)) : fmt(n) + ' ' + winner.value;
      card.append(ui.stat('p', prefix + 'answer', show(best)), ui.stat('p', prefix + 'note', `${fmt(samples)} 个样本` + (block.items.length > 1 ? ` · ${fmt(block.items.length)} 项并列` : '')));
      function moment(item, target) {
        const line = el('div', 'moment', item.label + (item.note ? ' · ' + item.note : ''));
        replay(ui, item, line);
        target.append(line);
      }
      moment(winner, card);
      if (block.items.length > 1) {
        const ties = el('details');
        ties.append(el('summary', '', '查看其余并列'));
        let offset = 1;
        const more = ui.button('继续查看并列', () => appendPage());
        function appendPage() {
          const page = block.items.slice(offset, offset + 30);
          for (const item of page) moment(item, ties);
          offset += page.length;
          if (offset < block.items.length) ties.append(more);
          else more.remove();
        }
        ties.ontoggle = () => { if (ties.open && offset === 1) appendPage(); };
        card.append(ties);
      }
      card.append(note(block.note));
      if (second != null) {
        const compare = el('details');
        compare.append(el('summary', '', '同口径对比'));
        for (const n of [best, second]) {
          const line = el('div', 'strip', n === best ? '纪录' : '次位');
          const bar = el('i');
          bar.style.width = `${n / Math.max(best, second) * 100}%`;
          line.append(bar, el('span', '', show(n)));
          compare.append(line);
        }
        card.append(compare);
      }
    });
  }

  const renderers = {A01: overview, A02: pulse, A03: rhythm, A04: records};
  function mount(root, data, ui) {
    const book = el('div', 'book'), top = el('header', 'head'), page = el('div', 'page');
    const state = {metric: 0, minute: false}, seen = new Set();
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
    const observer = !reduced.matches && 'IntersectionObserver' in window ? new IntersectionObserver(entries => {
      for (const entry of entries) if (entry.isIntersecting) {
        const node = entry.target;
        observer.unobserve(node);
        if (node.isConnected && !seen.has(node.dataset.animation)) {
          seen.add(node.dataset.animation);
          node.classList.add(prefix + 'draw');
        }
      }
    }) : null;
    function animate(node, key) {
      if (observer && !seen.has(key)) {
        node.dataset.animation = key;
        observer.observe(node);
      }
    }
    function render(index) {
      observer?.disconnect();
      page.replaceChildren();
      const scope = index ? 'everyone-' : 'members-';
      const blocks = Object.fromEntries(data.blocks.filter(b => b.key.startsWith(scope)).map(b => [b.key.slice(scope.length), b]));
      if (index && data.key === 'A02') blocks.density = data.blocks.find(b => b.key === 'members-density');
      renderers[data.key](page, blocks, ui, state, animate);
    }
    const scope = tabs(ui, ['仅群友', '含小埃'], 0, render);
    top.append(el('div', 'kicker', data.title), scope);
    const foot = note(data.note);
    book.append(top, page, foot);
    root.append(book);
    render(0);
    return () => observer?.disconnect();
  }
  window.YearbookViews = window.YearbookViews || {};
  for (const key of Object.keys(renderers)) window.YearbookViews[key] = mount;
})();
