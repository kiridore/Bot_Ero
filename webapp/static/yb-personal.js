/* 我的 2026 · 本人统计与素材只来自这次阅读的 /me。 */
(() => {
  'use strict';
  const prefix = 'yb-personal-';
  const pad = n => String(n).padStart(2, '0');
  const fmt = n => n.toLocaleString('zh-CN');

  function svg(parent, tag, attrs, text = '') {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if (text) node.textContent = text;
    parent.append(node);
    return node;
  }

  // 限定为当前画幅的等比插画。夜景在窄屏裁掉两岸，不压扁建筑和倒影。
  function night(root) {
    const stars = svg(root, 'svg', {class: prefix + 'sky', viewBox: '0 0 1250 740',
      preserveAspectRatio: 'xMidYMin slice', 'aria-hidden': true});
    for (let i = 0; i < 108; i++) {
      const x = (i * 311 + i * i * 19) % 1250, y = (i * 89 + i * i * 13) % 560;
      if (i % 11) svg(stars, 'circle', {cx: x, cy: y, r: i % 3 * .44 + .42, opacity: .22 + i % 5 * .1});
      else svg(stars, 'path', {d: `M${x} ${y - 5}q0 5 4 5q-4 0 -4 5q0 -5 -4 -5q4 0 4 -5`});
    }
    const art = svg(root, 'svg', {class: prefix + 'river', viewBox: '0 0 1440 320',
      preserveAspectRatio: 'xMidYMax slice', 'aria-hidden': true});
    svg(art, 'path', {fill:'#446f67', d:'M0 90Q190 42 372 136Q452 96 572 155T798 155Q937 92 1010 136Q1180 22 1440 74V320H0Z'});
    svg(art, 'path', {fill:'#295852', d:'M0 76Q170 113 332 148T688 190Q790 166 950 173T1252 120Q1351 68 1440 110V320H0Z'});
    svg(art, 'rect', {y:217, width:1440, height:103, fill:'#163d3b'});
    const lamps = ['#efbf7b', '#ffdf92', '#c8804a', '#44726a'];
    for (let layer = 0; layer < 2; layer++) {
      const buildings = svg(art, 'g', {fill:layer ? '#102f31' : '#244b47'});
      for (let i = 0, x = -10; x < 1440; i++) {
        const w = 22 + (i * 73 + 21 * layer) % 43;
        const height = 27 + (i * 53 + 11 * layer) % 51 + (layer ? -12 : 0) + Math.abs(x - 720) * .085;
        const y = Math.round(217 - height);
        svg(buildings,'path',{d:`M${x} 217V${y}h${w}V217Zm5 ${-height}v-5h${w / 2}v5Z`});
        if (i % 4 === layer) svg(buildings, 'path', {d:`M${x + 12} ${y}v-25m-9 5h18m-14 4h10`, stroke:'currentColor'});
        for (let a = x + 5; a < x + w - 5; a += 10) {
          for (let b = y + 7; b < 210; b += 13) {
            const light = lamps[(a * b + b + i) % 9] || '#315653';
            svg(buildings, 'rect', {x:a, y:b, width:4.8, height:7, fill:light});
          }
        }
        x += w + 3;
      }
    }
    for (let i = 0; i < 220; i++) {
      const x = (i * 193 + (i % 4) * 349) % 1440;
      const y = (i * i * 11 + i * 7) % 82;
      svg(art, 'path', {d:`M${x} ${221 + y}h${4 + i % 23}`, stroke:lamps[i % 4], 'stroke-width':i % 3 + 1, opacity:.62 - y / 165});
    }
    svg(art, 'path', {fill:'#0c2c2c', d:'M0 156Q140 131 238 247Q341 236 474 320H0ZM1440 182Q1359 170 1252 253Q1111 245 983 320H1440Z'});
    svg(art, 'path', {fill:'#10282a', d:'M609 268h83l-10 9h-60Zm39 -4v-31l25 30Z'});
    svg(art, 'circle', {cx:638, cy:263, r:3, fill:'#ffd886'});
  }

  function landscape(root, key) {
    const art = svg(root, 'svg', {class:prefix + 'land', viewBox:'0 0 560 540', 'aria-hidden':true});
    const line = (d, fill, stroke='none') => svg(art, 'path', {d, fill, stroke, 'stroke-width':2});
    const sun = key === 'B12' ? '#e6a075' : '#dfba7d';
    svg(art, 'circle', {cx:267,cy:264,r:231, fill:'#e7e6cd'});
    svg(art, 'circle', {cx:key === 'B06' ? 359 : 215, cy:178,r:74,fill:sun});
    line('M61 245Q145 193 195 235T298 266Q405 148 486 253L484 313H68Z','#b5c7aa');
    line('M49 261Q205 409 324 285Q401 230 502 317Q435 496 238 461Q90 440 49 261Z','#719889');
    line('M15 243Q112 266 170 350T335 424L368 477Q108 492 15 243ZM552 249Q426 293 344 420L260 487Q490 465 552 249Z','#315b4d');
    for (let i = 0; i < 12; i++) line(`M${219 + i * 37 % 130} ${340 + i * 6}h${15 + i % 5 * 8}`,'none','#e5d495');
    if (key === 'B01') {
      line('M245 365h87l-8 9h-72Z','#153e36');
      line('M281 360l0 -89q46 51 41 89ZM274 295l-28 62h28Z','#fff6d6');
    } else if (key === 'B06') {
      line('M91 160l304 -62 -190 148 -20 -49Z','#fffbee');
      line('M185 197l210 -99 -190 148 8 -46Z','#c49858');
    } else if (key === 'B08') {
      for (let i = 0; i < 3; i++) {
        const frame = svg(art, 'g', {transform:`translate(${105 + i * 95} ${180 + i % 2 * 48}) rotate(${i * 12 - 12})`});
        svg(frame,'rect',{width:140,height:162,fill:'#fffbed',stroke:'#b5c7aa'});
        svg(frame,'circle',{cx:70,cy:65,r:40,fill:[sun,'#9bbcb0','#bc8162'][i]});
        svg(frame,'path',{d:'M47 54v12m46 -12v12M58 78q12 15 24 0',fill:'none',stroke:'#25493b','stroke-width':4});
      }
    } else if (key === 'B10') {
      line('M96 182h100l21 -34h113l24 34h88v209H96Z','#194639');
      for (const [r,fill] of [[87,sun],[79,'#e5e8d7'],[64,'#315b4d'],[44,'#153b33']]) svg(art,'circle',{cx:269,cy:286,r,fill});
      svg(art,'circle',{cx:253,cy:271,r:11,fill:'#fff6db'});
      line('M358 211h52v21h-52Z','#f4e2bc');
    } else {
      for (let i = 0; i < 6; i++) line(`M${199 + i * 56} ${82 + i * 53 % 114}q14 -3 22 7q9 -17 28 -14q-15 3 -28 21q-10 -12 -22 -14`,'#284f43');
      line('M31 343Q258 538 523 342l-24 35Q275 553 52 382Z','#c29958');
    }
  }

  function bars(ui, item) {
    const chart = ui.el('div', prefix + 'bars');
    const high = Math.max(...item.values, 1);
    item.values.forEach((n, i) => {
      const bar = ui.el('i');
      bar.style.height = `${100 * n / high}%`;
      bar.title = `${item.values.length === 24 ? pad(i) + ' 时' : i + 1}：${n ?? '未覆盖'}`;
      if (item.values.length === 24 && i % 6 === 0) bar.dataset.hour = pad(i);
      chart.append(bar);
    });
    chart.setAttribute('aria-hidden', 'true');
    return chart;
  }

  function block(ui, data) {
    const group = ui.el('div', prefix + 'group');
    if (data.title && !(data.key === 'moments' && data.items?.[0]?.clip)) group.append(ui.el('h3', '', data.title));
    if (data.note) group.append(ui.el('p', prefix + 'note', data.note));
    const list = ui.el('div', prefix + 'items');
    for (const item of data.items || []) {
      const row = ui.el('div', prefix + 'row');
      if (item.image || item.thumb) {
        const photo = ui.button('', e => ui.zoom(item.image || item.thumb, e.currentTarget, item.tags?.includes('动图')), prefix + 'photo');
        const img = ui.el('img');
        img.alt = '放大 · ' + item.label;
        photo.append(img);
        ui.image(img, item.thumb || item.image);
        row.append(photo);
      }
      row.append(ui.el('span', '', item.label));
      if (item.value) row.append(ui.stat('strong', '', item.value));
      if (item.note) row.append(ui.el('p', prefix + 'note', item.note));
      if (item.tags?.length) row.append(ui.el('small', '', item.tags.join(' · ')));
      if (item.values?.length > 1) {
        const caption = ui.el('details', prefix + 'numbers');
        caption.append(ui.el('summary', '', item.values.length === 24 ? '查看逐小时数字' : '查看数值'),
          ui.el('p', '', item.values.map((n, i) => `${item.values.length === 24 ? pad(i) + ' 时' : i + 1}：${n ?? '未覆盖'}`).join('　')));
        row.append(bars(ui, item), caption);
      }
      if (item.entry) row.append(ui.button('查看详情', e => ui.entry(item.entry, e.currentTarget)));
      if (item.clip) row.append(ui.button('重温现场', e => ui.replay(item.clip, e.currentTarget)));
      if (item.export_url) row.append(ui.button('保存图片', () => ui.download(item.export_url, '年鉴图片')));
      list.append(row);
    }
    group.append(list);
    return group;
  }

  function slider(ui, title, max, start, show) {
    const input = ui.el('input', prefix + 'slider');
    input.type = 'range';
    input.min = 0;
    input.max = max;
    input.value = start;
    input.setAttribute('aria-label', title);
    function refresh() { input.setAttribute('aria-valuetext', show(+input.value)); }
    input.addEventListener('input', refresh);
    refresh();
    return input;
  }

  function calendar(ui, target, item) {
    const days = item.values, max = Math.max(...days, 1);
    const grid = ui.el('div', prefix + 'heat');
    grid.setAttribute('aria-hidden','true');
    const cells = days.map((count, i) => {
      const cell = ui.el('i');
      cell.style.setProperty('--yb-personal-shade', count == null ? 'transparent' : `var(--heat-${Math.ceil(4 * Math.sqrt(count / max))})`);
      cell.style.gridRow = 1 + (i + 3) % 7;
      cell.style.gridColumn = 1 + Math.floor((i + 3) / 7);
      grid.append(cell);
      return cell;
    });
    const output = ui.el('div', prefix + 'readout');
    let last;
    const control = slider(ui, '逐日浏览', days.length - 1, days.findIndex(n => n > 0), i => {
      last?.classList.remove(prefix + 'chosen');
      last = cells[i];
      last.classList.add(prefix + 'chosen');
      const d = new Date(Date.UTC(2026, 0, i + 1)), month = d.getUTCMonth();
      const begin = i + 1 - d.getUTCDate();
      const sample = days.slice(begin, begin + new Date(Date.UTC(2026, month + 1, 0)).getUTCDate());
      const total = sample.reduce((a, b) => a + (b || 0), 0);
      output.textContent = `${month + 1} 月 ${d.getUTCDate()} 日 · ${days[i] == null ? '未覆盖' : fmt(days[i]) + ' 条'}　` +
        (sample.every(n => n == null) ? '' : `当月记录 ${fmt(total)} 条`);
      return output.textContent;
    });
    grid.addEventListener('click', e => {
      const index = cells.indexOf(e.target);
      if (index < 0) return;
      control.value = index;
      control.dispatchEvent(new Event('input'));
    });
    target.append(grid, output, control);
  }

  function dial(ui, target, values) {
    const clock = svg(target, 'svg', {viewBox:'-240 -240 480 480', class:prefix + 'clock', 'aria-hidden':true});
    const scale = svg(clock, 'g', {fill:'none', stroke:'#ffebbd', 'stroke-opacity':.32});
    for (const r of [107, 152, 193]) svg(scale,'circle',{r, 'stroke-dasharray':r === 152 ? '2 5' : 'none'});
    const high = Math.max(...values);
    values.forEach((n, i) => {
      const spoke = svg(clock, 'g', {transform:`rotate(${i * 15})`});
      svg(spoke,'line',{y1:-119,y2:-119 - 68 * n / high,stroke:n === high ? '#ffd17b' : i < 6 || i >= 21 ? '#e7cf97' : '#95c6b6',
        'stroke-width':n ? 11 : 4,'stroke-linecap':'round', opacity:n ? 1 : .5});
      if (i % 6 === 0) svg(spoke, 'text', {transform:`translate(0 -219) rotate(${-i * 15})`,y:7},pad(i));
    });
    const time = svg(clock, 'text', {y:-3, class:prefix + 'hour'});
    const count = svg(clock, 'text', {y:39});
    const marker = svg(clock, 'circle', {r:5,cy:-202,fill:'#ffe19f'});
    const input = slider(ui, '选择一小时', 23, values.indexOf(high), i => {
      marker.setAttribute('transform', `rotate(${i * 15})`);
      time.textContent = pad(i) + ':00';
      count.textContent = fmt(values[i]) + ' 条消息';
      return `${i} 时至 ${i} 时 59 分，${count.textContent}`;
    });
    clock.addEventListener('click', e => {
      const rect = clock.getBoundingClientRect();
      const x = e.clientX - rect.left - rect.width / 2, y = e.clientY - rect.top - rect.height / 2;
      if (Math.hypot(x, y) < rect.width * .21) return;
      input.value = (24 + Math.round(Math.atan2(x, -y) * 12 / Math.PI)) % 24;
      input.dispatchEvent(new Event('input'));
    });
    target.append(input);
  }

  function busy(ui, copy, target, pages) {
    const date = ui.el('div', prefix + 'date');
    const body = ui.el('div', prefix + 'day');
    const select = ui.el('select');
    select.setAttribute('aria-label', '并列日期');
    pages.forEach((page, i) => select.add(new Option(page.title, i)));
    function show() {
      const page = pages[select.selectedIndex];
      const [month, day] = page.title.match(/\d+/g);
      date.replaceChildren(ui.el('span', '', '2026 · ' + month + ' 月'),
        ui.el('b', '', pad(day)), ui.el('span', '', page.note));
      const stats = page.items.filter(item => !item.clip && !item.image);
      const photos = page.items.filter(item => item.image);
      const clips = page.items.filter(item => item.clip);
      body.replaceChildren(block(ui, {items:stats}));
      if (clips.length) body.append(ui.button('回到这一天', e => ui.replay(clips[0].clip, e.currentTarget)));
      if (photos.length || clips.length > 1) {
        const moments = ui.el('details', prefix + 'more');
        moments.append(ui.el('summary', '', '查看更多现场'));
        moments.addEventListener('toggle', () => {
          if (moments.open && moments.childElementCount === 1) moments.append(block(ui, {items:[...clips.slice(1), ...photos]}));
        });
        body.append(moments);
      }
    }
    select.addEventListener('change', show);
    show();
    if (pages.length > 1) copy.append(select);
    copy.append(body);
    target.append(date);
  }

  function momentBatch(items, previous) {
    const pick = list => list[Math.floor(Math.random() * list.length)];
    const fresh = items.filter(item => !previous.includes(item));
    // 不够一批时先收下全部新现场，只从上一批补足差额。
    const chosen = fresh.length < 5 ? fresh : [];
    let pool = fresh.length < 5 ? previous : fresh;
    while (chosen.length < 5) {
      const months = [...new Set(pool.map(item => item.key))];
      const count = month => chosen.filter(item => item.key === month).length;
      const least = Math.min(...months.map(count));
      const sparse = months.filter(month => count(month) === least);
      // 候选按时间排列，把可用月份分成连续区间，各随机取一个月。
      const slots = Math.min(5 - chosen.length, sparse.length);
      for (let i = 0; i < slots; i++) {
        const band = sparse.slice(i * sparse.length / slots, (i + 1) * sparse.length / slots);
        const options = pool.filter(item => band.includes(item.key));
        const novel = options.filter(item => !chosen.some(other => other.label === item.label));
        const candidates = novel.length ? novel : options;
        const month = pick([...new Set(candidates.map(item => item.key))]);
        chosen.push(pick(candidates.filter(item => item.key === month)));
      }
      pool = pool.filter(item => !chosen.includes(item));
    }
    return items.filter(item => chosen.includes(item));
  }

  function render(root, data, ui) {
    const {key, blocks = []} = data;
    const page = ui.el('div', prefix + 'page ' + prefix + key);
    const spread = ui.el('div', prefix + 'spread');
    const copy = ui.el('div', prefix + 'copy');
    const art = ui.el('div', prefix + 'art');
    const headline = key === 'B02' && data.lead;
    const lead = ['B02','B03','B04','B06','B08','B11','B13'].includes(key) ? ui.stat : ui.el;
    const intro = lead(headline ? 'h2' : 'p', prefix + (data.lead === '群体视角' ? 'note' : 'lead'), data.lead || '');
    const note = ui.el('p', prefix + 'note', data.note || '');
    let rest = blocks;
    if (!headline) copy.append(ui.el('h2', prefix + 'topic', data.title));
    if (key === 'B01') {
      if (ui.personal.avatar) {
        const portrait = ui.el('img', prefix + 'avatar');
        portrait.alt = '';
        ui.image(portrait, ui.personal.avatar);
        copy.append(portrait);
      }
      if (ui.personal.nickname) copy.append(ui.el('strong', prefix + 'name', ui.personal.nickname));
    }
    if (data.lead) copy.append(intro);
    if (key === 'B01') copy.append(ui.button('试试个人挑战', () => ui.go('D00', 'D05')));
    if (['B01','B06','B08','B10','B12'].includes(key)) landscape(art, key);
    if (key === 'B04') night(page);
    if (key === 'B03' && blocks[0]?.key === 'calendar') {
      calendar(ui, copy, blocks[0].items[0]);
      rest = blocks.slice(1);
    } else if (key === 'B04' && blocks[0]?.key === 'clock') {
      dial(ui, art, blocks[0].items[0].values);
      rest = blocks.slice(1);
    } else if (key === 'B05' && blocks[0]?.key === 'day') {
      const split = data.lead.indexOf('，') + 1;
      intro.replaceChildren(ui.el('span', '', data.lead.slice(0, split)), ui.stat('bdi', '', data.lead.slice(split)));
      busy(ui, copy, art, blocks);
      rest = [];
    } else if (key === 'B10' && blocks[0]?.key === 'moments' && blocks[0].items.length > 5) {
      const scenes = ui.el('div');
      scenes.setAttribute('aria-live', 'polite');
      let batch = [];
      function refresh() {
        batch = momentBatch(blocks[0].items, batch);
        scenes.replaceChildren(block(ui, {...blocks[0], items: batch}));
      }
      refresh();
      copy.append(scenes, ui.button('换一批', refresh));
      rest = blocks.slice(1);
    } else if (blocks.length) {
      copy.append(block(ui, blocks[0]));
      rest = blocks.slice(1);
    }
    if (key === 'B07' && blocks[0]?.key === 'features' && data.note) {
      const method = ui.el('details', prefix + 'more');
      method.append(ui.el('summary', '', '倍数怎么算？'), note);
      copy.append(method);
    } else if (data.note && key !== 'B01') copy.append(note);
    if (key === 'B07') copy.append(ui.button('去板油大辞典', () => ui.go('A07')));
    if (key === 'B13') copy.append(ui.button('查看个人年度总结图', () => {
      root.nextElementSibling?.focus({preventScroll:true});
      root.nextElementSibling?.scrollIntoView({block:'start'});
    }));
    if (key === 'B11') copy.append(ui.button('看看小埃的工作报告', () => ui.go('C02')));
    if (rest.length) {
      const more = ui.el('details', prefix + 'more');
      const labels = {B02: '查看阅读时长和页数', B04: '展开时刻表', B07: '查看原话', B13: '查看年度奖项'};
      more.append(ui.el('summary', '', labels[key] || '查看更多'));
      more.addEventListener('toggle', () => {
        if (more.open && more.childElementCount === 1) for (const part of rest) more.append(block(ui, part));
      });
      copy.append(more);
    }
    spread.append(copy);
    if (art.childElementCount) spread.append(art);
    const foot = ui.el('div', prefix + 'foot');
    foot.append(ui.el('span', '', key.slice(1) + ' / 14'));
    page.append(spread, foot);
    root.append(page);
    if (!['B03','B04','B05'].includes(key) || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(e => e.isIntersecting)) {
        spread.classList.add(prefix + 'seen');
        observer.disconnect();
      }
    });
    observer.observe(spread);
    return () => observer.disconnect();
  }

  window.YearbookViews = window.YearbookViews || {};
  for (let i = 1; i <= 13; i++) window.YearbookViews['B' + pad(i)] = render;
})();
