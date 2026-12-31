(() => {
  'use strict';
  const css = 'yb-awards-';

  function heading(root, data, ui) {
    root.classList.add(css + 'page');
    root.append(ui.el('p', css + 'part', '我们的 2026　/　群友篇'), ui.el('h2', '', data.title));
    if (!data.blocks?.length) {
      root.append(ui.el('p', css + 'lead', data.key === 'A10' ? '这期没有趣味记录。' : '这期没有公布奖项。'));
      return false;
    }
    if (data.lead) root.append(ui.el('p', css + 'lead', data.lead));
    return true;
  }

  function fun(root, data, ui) {
    if (!heading(root, data, ui)) return;
    const choices = ui.el('div', css + 'actions');
    const entries = ui.el('div', css + 'entries');
    entries.setAttribute('aria-live', 'polite');
    const buttons = data.blocks.map((block, i) => ui.button(block.title, () => select(i), css + 'choice'));
    choices.append(...buttons);
    root.append(choices, entries, ui.el('p', css + 'note', data.note));
    function select(index) {
      buttons.forEach((button, i) => button.setAttribute('aria-pressed', String(index === i)));
      entries.replaceChildren();
      for (const item of data.blocks[index].items) {
        const card = ui.el('article', css + 'entry');
        card.append(ui.el('h3', '', item.label), ui.stat('strong', css + 'value', item.value),
          ui.el('p', css + 'note', item.note));
        if (item.clip) {
          const open = ui.button('回到现场 →', () => ui.replay(item.clip, open), css + 'link');
          open.setAttribute('aria-label', item.label + '，回到现场');
          card.append(open);
        }
        entries.append(card);
      }
    }
    select(0);
  }

  function ceremony(root, data, ui) {
    if (!heading(root, data, ui)) return;
    const awards = data.blocks;
    let current = -1;
    const controls = ui.el('div', css + 'actions');
    const all = ui.button('查看全部获奖', () => showAll(list.hidden), css + 'choice');
    controls.append(all);
    window.YearbookViews.keepsakes(controls, 'A11', ui);
    const stage = ui.el('div', css + 'stage');
    const podium = ui.el('div', css + 'podium');
    podium.setAttribute('aria-live', 'polite');
    podium.setAttribute('aria-atomic', 'true');
    const pages = ui.el('div', css + 'actions');
    const prev = ui.button('上一项', () => reveal(current - 1), css + 'choice');
    const next = ui.button('揭晓第一项', () => reveal(current + 1), css + 'primary');
    pages.append(prev, next);
    stage.append(podium, pages);
    const list = ui.el('div', css + 'list');
    root.append(controls, stage, list, ui.el('p', css + 'note', data.note));

    function honor(block, i) {
      const card = ui.el('article', css + 'honor');
      const first = block.items[0];
      const mark = `${i + 1} / ${awards.length}　·　${first.tags[0]}`;
      const names = ui.el('ul', css + 'names');
      for (const item of block.items) names.append(ui.el('li', '', item.label));
      card.append(ui.el('p', css + 'mark', mark), ui.el('h3', '', block.title), names,
        ui.stat('strong', css + 'result', first.value), ui.el('p', css + 'note', block.note));
      return card;
    }

    function reveal(index) {
      current = index;
      const last = current === awards.length - 1;
      prev.disabled = current <= 0;
      next.disabled = last;
      next.textContent = last ? '已全部揭晓' : '揭晓下一项';
      podium.replaceChildren(honor(awards[current], current));
      if (last) (prev.disabled ? all : prev).focus({preventScroll: true});
      else if (prev.disabled) next.focus({preventScroll: true});
    }

    function showAll(expanded) {
      stage.hidden = expanded;
      list.hidden = !expanded;
      all.textContent = expanded ? '返回逐项揭晓' : '查看全部获奖';
      all.setAttribute('aria-expanded', String(expanded));
      if (expanded && !list.childElementCount) list.append(...awards.map(honor));
    }

    showAll(false);
    prev.disabled = true;
    podium.append(ui.el('p', css + 'seal', '奖'), ui.el('h3', '', `共 ${awards.length} 项年度荣誉`));
  }

  window.YearbookViews = window.YearbookViews || {};
  window.YearbookViews.A10 = fun;
  window.YearbookViews.A11 = ceremony;
})();
