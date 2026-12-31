(() => {
  'use strict';
  const prefix = 'yb-wall-';
  const normalize = text => text.replace(/\r\n?/g, '\n').trim();

  function encode(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = reader.onabort = reject;
      reader.onload = () => resolve(reader.result.split(',')[1]);
      reader.readAsDataURL(file);
    });
  }

  function wall(root, data, ui) {
    const {el, button, signal} = ui;
    const page = el('div', prefix + 'page');
    const head = el('header', prefix + 'head');
    const state = el('span', prefix + 'stamp');
    head.append(el('h2', '', '群友年度留言墙'), state);
    const note = el('p', prefix + 'note');
    const layout = el('div', prefix + 'layout');
    const desk = el('div', prefix + 'desk');
    const feed = el('div', prefix + 'feed');
    const status = el('div', prefix + 'status', '正在读取留言…');
    status.setAttribute('role', 'status');
    status.tabIndex = -1;
    layout.append(desk, feed);
    page.append(head, note, status, layout);
    root.append(page);
    let current, draft, busy = false;

    function photo(url) {
      const view = button('', event => ui.zoom(url, event.currentTarget), prefix + 'photo');
      const img = el('img');
      img.alt = '放大查看留言配图';
      view.append(img);
      ui.image(img, url);
      return view;
    }

    function card(item) {
      const letter = el('article', prefix + 'letter');
      const byline = el('h4', '', item.signature);
      if (item.is_me) byline.append(el('span', prefix + 'self', '我'));
      letter.append(byline, el('p', prefix + 'text', item.text));
      if (item.image) letter.append(photo(item.image));
      return letter;
    }

    function showDesk(result) {
      draft = null;
      const mine = result.mine;
      desk.replaceChildren();
      if (mine) {
        desk.append(el('h3', '', '我的留言'), card(mine),
          el('p', prefix + 'fine', mine.offline_consent ? '已同意收录到群体离线收藏版' : '仅在线展示'));
      }
      if (!result.sealed) {
        if (!mine) return edit(result);
        const actions = el('div', prefix + 'actions');
        actions.append(button('修改留言', () => edit(result), prefix + 'primary'),
          button('删除留言', () => {
            if (window.confirm('确定删除这条留言和配图吗？删除后无法恢复。')) {
              submit('DELETE', {revision: result.revision, expected: mine.version});
            }
          }));
        desk.append(actions);
      } else {
        desk.append(el('p', prefix + 'fine', '如需撤下自己的留言，请私下联系年报负责人。'),
          button('查看纪念品与收藏', () => ui.go('T07')));
      }
    }

    function edit(result) {
      const mine = result.mine;
      const field = el('label', prefix + 'field', `署名：${result.signature}`);
      const input = el('textarea');
      input.setAttribute('aria-label', '留言正文');
      input.placeholder = '想跟大家说点什么？';
      input.rows = 5;
      input.value = mine?.text || '';
      draft = input;
      const count = el('span', prefix + 'count');
      field.append(input, count);
      const file = el('input');
      file.type = 'file';
      file.accept = 'image/jpeg,image/png,image/webp';
      file.hidden = true;
      const attach = el('div', prefix + 'field');
      attach.append(file, button(mine?.image ? '更换配图' : '选择配图（可选）', () => file.click()),
        el('small', '', '限一张静态图（JPEG、PNG 或 WebP），不超过 5 MiB 和 1,600 万像素。'));
      const selection = el('div', prefix + 'selection');
      const consent = el('input');
      consent.type = 'checkbox';
      const choice = el('label', prefix + 'choice');
      choice.append(consent, el('span', '', '同意将我的署名、留言及配图收录到群体离线收藏版'));
      let action = 'keep';
      function changed() {
        consent.checked = false;
        update();
      }
      function select(next) {
        action = next;
        if (action !== 'replace') file.value = '';
        selection.replaceChildren();
        if (action === 'replace') {
          selection.append(el('span', '', file.files[0].name),
            button(mine?.image ? '取消换图' : '取消配图', () => select('keep')));
        } else if (mine?.image && action === 'keep') {
          selection.append(photo(mine.image), button('移除配图', () => select('remove')));
        } else if (mine?.image) {
          selection.append(button('恢复原图', () => select('keep')));
        }
        changed();
      }
      file.onchange = () => select(file.files.length ? 'replace' : 'keep');
      const send = button(mine ? '保存修改' : '发表留言', () => {
        const body = {revision: result.revision, expected: mine?.version || '', text: normalize(input.value),
          image_action: action, offline_consent: consent.checked};
        submit('PUT', body, file.files[0]);
      }, prefix + 'primary');
      function update() {
        const length = Array.from(normalize(input.value)).length;
        const size = file.files[0]?.size;
        const problem = size > 5 * 1024 * 1024 ? '配图超过 5 MiB' : size === 0 ? '配图为空' : '';
        count.textContent = `${length} / 1,000 字` + (problem ? ' · ' + problem : '');
        input.setAttribute('aria-invalid', String(length > 1000));
        send.disabled = !length || length > 1000 || !!problem;
      }
      input.oninput = changed;
      const actions = el('div', prefix + 'actions');
      actions.append(send);
      if (mine) actions.append(button('取消修改', () => showDesk(result)));
      desk.replaceChildren(el('h3', '', mine ? '修改我的留言' : '写留言'), field, attach, selection, choice,
        el('p', prefix + 'fine', '不勾选也能发表。改了文字或配图，想收进离线版就要重新勾选。'), actions);
      if (mine?.image) select('keep');
      consent.checked = mine?.offline_consent || false;
      update();
      if (mine) input.focus();
    }

    function showFeed(result) {
      const title = el('h3', '', `大家的留言 · ${result.total}`);
      title.tabIndex = -1;
      const list = el('div', prefix + 'letters');
      result.items.forEach(item => list.append(card(item)));
      feed.replaceChildren(title, list);
      if (!result.total) feed.append(el('p', prefix + 'empty', result.sealed ? '今年没有留言。' : '还没有人留言。'));
      const pages = Math.ceil(result.total / result.page_size);
      if (pages > 1) {
        const nav = el('div', prefix + 'pager');
        const prev = button('上一页', () => load(result.page - 1, true));
        const next = button('下一页', () => load(result.page + 1, true));
        prev.disabled = result.page <= 1;
        next.disabled = result.page >= pages;
        nav.append(prev, el('span', '', `${result.page} / ${pages}`), next);
        feed.append(nav);
      }
      return title;
    }

    function reload(message) {
      state.textContent = '待刷新';
      note.textContent = '';
      layout.hidden = true;
      status.replaceChildren(el('span', '', message));
      if (draft?.value) {
        draft.readOnly = true;
        const copy = el('label', prefix + 'field', '你刚写的内容（可先复制再刷新）');
        copy.append(draft);
        status.append(copy);
      }
      status.append(button('重新读取留言', () => load(current?.page || 1)));
      status.focus();
    }

    async function load(number, paging = false, message = '') {
      if (busy || signal.aborted) return;
      busy = layout.inert = true;
      try {
        let result = await ui.request(`/wall?page=${number}&page_size=12`);
        if (signal.aborted) return;
        if (number > 1 && !result.items.length) {
          result = await ui.request(`/wall?page=${Math.max(1, Math.ceil(result.total / result.page_size))}&page_size=12`);
          if (signal.aborted) return;
        }
        if (paging && result.mine?.version !== current.mine?.version && !result.sealed) {
          return reload('你的留言已更新，请重新读取后再改。');
        }
        state.textContent = result.sealed ? '已封存' : '征集中';
        note.textContent = result.sealed
          ? '留言已封存，只能阅读。群体离线收藏版的下载情况见「纪念品」。'
          : '每人可以留一条。登录后大家都能看到。封存前可以修改或删除。';
        if (!paging || result.sealed) showDesk(result);
        current = result;
        const title = showFeed(result);
        layout.hidden = layout.inert = false;
        status.textContent = message;
        if (paging) title.focus();
        else if (message) status.focus();
      } catch {
        if (!signal.aborted) reload('暂时无法读取留言。');
      } finally {
        busy = false;
      }
    }

    async function submit(method, body, file) {
      if (busy || signal.aborted) return;
      busy = layout.inert = true;
      status.textContent = '正在提交…';
      try {
        if (file) body.image_base64 = await encode(file);
        if (signal.aborted) return;
        await ui.request('/wall/me', {method, body});
      } catch (error) {
        if (signal.aborted) return;
        if (error.status === 409) return reload('留言或年报已更新。这次没有覆盖新内容，请重新读取。');
        if (error.status === 403) return reload('暂时不能修改留言，请重新查看是否已封存。');
        if (![413, 422].includes(error.status)) return reload('还不知道是否提交成功。请先重新读取，不要重复提交。');
        layout.inert = false;
        status.textContent = error.status === 413 ? '图片过大，请检查文件大小和像素。' : '请检查留言内容。配图可选，限一张能打开的静态图。';
        status.focus();
        return;
      } finally {
        busy = false;
      }
      await load(body.expected ? current.page : Math.ceil((current.total + 1) / current.page_size), false,
        method === 'DELETE' ? '留言已删除。' : body.expected ? '修改已保存。' : '留言已发表。');
    }

    load(1);
  }

  window.YearbookViews = window.YearbookViews || {};
  window.YearbookViews.E02 = wall;
})();
