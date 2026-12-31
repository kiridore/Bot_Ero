(() => {
  'use strict';
  const views = window.YearbookViews = window.YearbookViews || {};
  const catalogs = new WeakMap();
  const cls = suffix => 'yb-keepsakes-' + suffix;

  // 一次阅读中的连续章节共用同一目录。换页、换号、恢复都由阅读器换掉 signal。
  function catalog(ui) {
    if (!catalogs.has(ui.signal)) {
      const result = ui.request('/souvenirs');
      catalogs.set(ui.signal, result);
      result.catch(() => catalogs.delete(ui.signal));
    }
    return catalogs.get(ui.signal);
  }

  function load(root, ui, render) {
    const retry = () => load(root, ui, render);
    root.replaceChildren(ui.el('p', '', '正在取出纪念品…'));
    catalog(ui).then(({items, notice}) => {
      if (ui.signal.aborted) return;
      root.replaceChildren();
      render(items, notice);
    }).catch(() => {
      if (!ui.signal.aborted) root.replaceChildren(ui.button('未能读取纪念品，重试', retry));
    });
  }

  async function sameImage(preview, file) {
    if (preview.size !== file.size) return false;
    const [before, after] = await Promise.all([preview.arrayBuffer(), file.arrayBuffer()]);
    const bytes = new Uint8Array(after);
    return new Uint8Array(before).every((byte, i) => byte === bytes[i]);
  }

  function editor(root, item, ui, inReport = false) {
    const {el, button, signal} = ui;
    const box = el('div', cls('editor'));
    const frame = el('div', cls('frame'));
    const panel = el('div', cls('panel'));
    const status = el('p', cls('status'));
    status.setAttribute('role', 'status');
    const fieldset = name => {
      const node = el('fieldset');
      node.setAttribute('aria-label', name);
      panel.append(node);
      return node;
    };
    if (inReport) panel.append(el('p', cls('kicker'), '14 / 14'));
    panel.append(el('h2', '', item.label));
    let template = item.templates[0], generation = 0, visible = false, preview;
    const choices = fieldset('总结图版式');
    const buttons = item.templates.map(name => {
      const tab = button(name, () => {
        if (template === name) return;
        template = name;
        update();
      });
      choices.append(tab);
      return tab;
    });
    const controls = [];
    if (item.fields.length) {
      const fields = fieldset('展示内容');
      for (const {key, label} of item.fields) {
        const wrap = el('label');
        const input = el('input');
        input.type = 'checkbox';
        input.value = key;
        input.checked = true;
        input.onchange = () => update();
        controls.push(input);
        wrap.append(input, label);
        fields.append(wrap);
      }
    }
    const save = button('保存年度总结图', async () => {
      const id = generation;
      save.disabled = true;
      try {
        const blob = await ui.file(url());
        if (signal.aborted || id !== generation) return;
        if (blob.type !== item.mime) throw new Error();
        const matches = await sameImage(preview.blob, blob);
        if (signal.aborted || id !== generation) return;
        if (!matches) return update(blob);
        ui.save(blob, `我的2026-${template}`);
        status.textContent = preview.dimensions;
      } catch {
        if (!signal.aborted && id === generation) status.textContent = '文件未能完整读取，请重新保存。';
      } finally {
        if (!signal.aborted && id === generation) save.disabled = false;
      }
    }, cls('primary'));
    save.disabled = true;
    const retry = button('重新预览', () => update());
    retry.hidden = true;
    panel.append(el('p', cls('note'), '仅影响这张图，不改个人报告。分享后无法远程收回。'), save, retry, status);
    box.append(frame, panel);
    root.append(box);

    function url() {
      const fields = controls.filter(node => node.checked).map(node => node.value).join(',');
      return item.export_url + '?' + new URLSearchParams({template, fields});
    }
    function clear() {
      frame.replaceChildren();
      if (preview) URL.revokeObjectURL(preview.path);
      preview = null;
    }
    async function update(replacement) {
      const id = ++generation;
      buttons.forEach((node, i) => node.setAttribute('aria-pressed', String(item.templates[i] === template)));
      if (!visible) return;
      clear();
      save.disabled = true;
      retry.hidden = true;
      status.textContent = '正在排印…';
      let path;
      try {
        const blob = replacement || await ui.file(url());
        if (signal.aborted || id !== generation) return;
        if (blob.type !== item.mime) throw new Error();
        const image = el('img');
        image.alt = `${template} · ${controls.filter(node => node.checked).map(node => node.parentNode.textContent).join('、') || '不展示统计数字'}`;
        path = URL.createObjectURL(blob);
        image.src = path;
        await image.decode();
        if (signal.aborted || id !== generation) return;
        frame.append(image);
        preview = {path, blob, dimensions: `${image.naturalWidth} × ${image.naturalHeight} · PNG`};
        status.textContent = replacement ? '总结图已更新，请核对新预览后再点「保存年度总结图」。' : preview.dimensions;
        save.disabled = false;
      } catch {
        if (signal.aborted || id !== generation) return;
        retry.hidden = false;
        status.textContent = '没能生成预览，请重试。';
      } finally {
        if (path && path !== preview?.path) URL.revokeObjectURL(path);
      }
    }
    const observer = new IntersectionObserver(entries => {
      if (!entries.some(entry => entry.isIntersecting) || signal.aborted) return;
      observer.disconnect();
      visible = true;
      update();
    });
    observer.observe(box);
    update();
    signal.addEventListener('abort', () => { observer.disconnect(); clear(); }, {once: true});
  }

  function downloads(root, items, ui, grouped = false) {
    const row = ui.el('div', cls('links'));
    for (const item of items) {
      const format = {'application/pdf':'PDF', 'image/png':'PNG', 'text/html':'HTML'}[item.mime];
      const label = item.kind === 'collection' ? item.label : `${item.label} · ${format}`;
      const action = `保存${label}`;
      const button = ui.button(grouped ? item.label : action, async () => {
        button.disabled = true;
        try {
          await ui.download(item.export_url, `2026-${item.label}`);
        } finally {
          if (!ui.signal.aborted) button.disabled = false;
        }
      });
      if (grouped) {
        button.setAttribute('aria-label', action);
        button.className = cls('download');
      }
      row.append(button);
    }
    if (items.length) root.append(row);
  }

  views.keepsakes = (root, key, ui) => {
    if (!/^(A01|A07|A08|A11|C01|C03)$/.test(key)) return;
    const slot = ui.el('div', cls('source'));
    root.append(slot);
    load(slot, ui, items => downloads(slot, items.filter(item => item.chapter === key), ui));
  };

  views.B14 = (root, data, ui) => {
    load(root, ui, items => {
      const card = items.find(item => item.kind === 'card');
      if (card) editor(root, card, ui, true);
      const slot = ui.el('div', cls('source'));
      root.append(slot);
      downloads(slot, items.filter(item => item.kind === 'report'), ui);
    });
  };

  views.T07 = (root, data, ui) => {
    const shelf = ui.el('div', cls('shelf'));
    root.append(shelf);
    load(shelf, ui, (items, notice) => {
      shelf.append(ui.el('h1', '', '纪念品'),
        ui.el('p', cls('note'), '不保留生成或下载记录。已保存的文件无法远程收回。'));
      for (const [kind, heading] of [['poster','纪念海报'], ['card'],
        ['report','个人报告'], ['certificate','获奖证书'], ['collection','群体离线收藏版']]) {
        const works = items.filter(item => item.kind === kind);
        if (!works.length && kind !== 'collection') continue;
        const area = ui.el('section');
        shelf.append(area);
        if (kind === 'card') editor(area, works[0], ui);
        else {
          const grouped = works.length > 1 && works.every(item => item.mime === 'image/png');
          area.append(ui.el('h2', '', heading + (grouped ? ' · PNG' : '')));
          if (kind === 'collection') {
            const unavailable = notice ? '目前没有可下载的群体收藏版。' : '群体收藏版将在留言封存、核对后另行发布。';
            area.append(ui.el('p', cls('note'), works.length ?
              '精装册和互动版保存后都能离线阅读。' : unavailable));
          }
          downloads(area, works, ui, grouped);
        }
      }
      shelf.append(ui.el('h2', '', '挑战成绩单'), ui.el('p', cls('note'), '请在答完题后保存成绩单，离开成绩页就不能补领了。'),
        ui.button('前往年度回忆挑战', () => ui.go('D00')));
    });
  };
})();
