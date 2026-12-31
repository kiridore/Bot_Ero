(() => {
  'use strict';
  const names = {D00: '综合挑战', D01: '猜发言者', D02: '猜后续', D03: '猜月份', D04: '猜表情包', D05: '个人挑战'};
  const path = '/challenges';
  const sizes = [5, 10, 20];
  const prefix = 'yb-quiz-';

  function png(raw) {
    return new Blob([Uint8Array.from(atob(raw), c => c.charCodeAt(0))], {type: 'image/png'});
  }

  function quiz(root, data, ui) {
    const {button, signal, el} = ui;
    const page = el('article', prefix + 'page');
    const header = el('header', prefix + 'header');
    const heading = el('h2', '', '年度回忆挑战');
    const main = el('div', prefix + 'panel');
    main.tabIndex = -1;
    const note = text => el('p', prefix + 'note', text);
    const action = (label, fn) => button(label, fn, prefix + 'action');
    const status = el('div', prefix + 'status');
    status.setAttribute('role', 'status');
    header.append(el('span', '', '回忆录 · 2026'), heading);
    page.append(header, status, main);
    root.append(page);
    let kind = ui.choice === 'D05' ? 'D05' : 'D00';
    let size = 10, mode = 'fixed', difficulty = 'normal';
    let current, reviews, available, busy = false;

    function show(...nodes) {
      main.inert = false;
      main.replaceChildren(...nodes);
      main.focus({preventScroll: true});
      if (page.getBoundingClientRect().top < 0) page.scrollIntoView({block: 'start'});
    }

    async function request(suffix, options, done) {
      if (busy || signal.aborted) return;
      busy = true;
      main.inert = true;
      status.textContent = options ? '正在确认…' : '正在读取进度…';
      let result;
      try {
        result = await ui.request(path + suffix, options);
      } catch (err) {
        if (signal.aborted) return;
        const text = err.status === 409 ? '进度已在别处更新，请重新读取。' : '还不知道这次操作有没有成功，请重新读取进度。';
        show(el('h3', '', text), note('不会自动重交。如果最后一题已交卷，但没收到成绩单，就不能补领了。'),
          action('重新读取进度', load));
      } finally {
        busy = false;
        main.inert = false;
        status.textContent = '';
      }
      if (result && !signal.aborted) done(result);
    }

    function load() {
      request('/current', undefined, result => {
        ({current, reviews, available} = result);
        if (current) resume();
        else menu();
      });
    }

    function resume() {
      const description = `${names[current.kind]} · ${current.mode === 'fixed' ? '年度精选' : '随机挑战'} · 已答 ${current.step} / ${current.size} 题`;
      show(el('h3', '', '上次答到这里'), el('p', '', description),
        action('继续挑战', () => reviews.length ? reveal() : play()),
        button('放弃本局', () => {
          if (window.confirm('确定放弃本局吗？放弃后，已答的题和进度都无法恢复。')) {
            request('/current', {method: 'DELETE', body: {game: current.game}}, load);
          }
        }));
    }

    function menu(focus) {
      const count = available.find(v => v.kind === kind).count;
      if (size > count) size = count >= 10 ? 10 : 5;
      const details = el('div', prefix + 'settings');
      let nextFocus;
      function group(title, items, selected, set) {
        const field = el('fieldset');
        field.append(el('legend', '', title));
        const row = el('div', prefix + 'row');
        for (const [key, label, disabled] of items) {
          const btn = button(label, () => { set(key); menu(key); });
          btn.setAttribute('aria-pressed', String(selected === key));
          btn.disabled = !!disabled;
          row.append(btn);
          if (focus === key) nextFocus = btn;
        }
        field.append(row);
        return field;
      }
      const categories = group('选一场挑战', Object.entries(names), kind, v => { kind = v; size = 10; });
      categories.className = prefix + 'categories';
      if (kind === 'D05') details.append(note('题目只用你的记录。不答题也能看个人报告。'));
      if (kind === 'D00') details.append(note('四类公共题轮流出，不含个人题。'));
      if (count < 5) {
        details.append(el('p', '', kind === 'D05' && !count ? '你的记录还不够出题。' : '还不满 5 道题，暂时不能开局。'));
      } else {
        details.append(group('选题方式', [['fixed', '年度精选'], ['random', '随机挑战']], mode, v => { mode = v; }),
          group('本局题量', sizes.map(n => [n, n + ' 题', n > count]), size, v => { size = v; }));
        const months = kind === 'D00' || kind === 'D03';
        if (months) details.append(group('猜月份难度', [['normal', '普通 · 四选一'], ['hard', '困难 · 十二选一']], difficulty, v => { difficulty = v; }));
        if (count < 20) details.append(note(`这类题共有 ${count} 道。`));
        details.append(action('开始挑战', () => {
          const body = {kind, mode, size, difficulty: months ? difficulty : 'normal'};
          request('', {method: 'POST', body}, turn => { current = turn; reviews = []; play(); });
        }));
      }
      const layout = el('div', prefix + 'menu');
      layout.append(categories, details);
      const nodes = [note('不限时，不给提示。'), layout,
        button('继续阅读 · 写在最后', () => ui.go('E01'))];
      if (!nextFocus) return show(...nodes);
      main.replaceChildren(...nodes);
      nextFocus.focus({preventScroll: true});
    }

    async function picture(parent, url, label) {
      const img = el('img', prefix + 'image');
      img.alt = label;
      parent.append(img);
      await ui.image(img, url);
      await img.decode();
    }

    function play() {
      const {game, step, size, choices, prompt, image, category} = current;
      const options = el('div', prefix + (choices.length > 4 ? 'many' : 'options'));
      const question = el('div', prefix + 'question');
      const pictures = [];
      question.append(el('h3', '', prompt));
      if (image) pictures.push(picture(question, image, '题目配图'));
      choices.forEach((choice, i) => {
        const letter = String.fromCharCode(65 + i);
        const btn = button('', () => {
          request('/answer', {method: 'POST', body: {game, step, choice: choice.key}}, result => {
            reviews.push(result.review);
            current = result.current;
            reveal(result);
          });
        });
        btn.append(el('span', '', letter));
        if (choice.image) pictures.push(picture(btn, choice.image, choice.text ? '' : `选项 ${letter} 配图`));
        if (choice.text) btn.append(el('strong', '', choice.text));
        options.append(btn);
      });
      const hint = step === size - 1 ? '最后一题，选好就交卷。成绩单只发一次，没收到或离开后都不能补领。' : '选中即提交。没答完，下次可以接着答。';
      show(note(`${names[category]}　·　第 ${step + 1} / ${size} 题`), question, note(hint), options, button('暂停挑战', resume));
      if (pictures.length) {
        // 图片未齐不能作答；避免翻题后迟到的取图命中已失效的上一题。
        options.inert = true;
        Promise.all(pictures).then(() => { options.inert = false; }).catch(() => {
          if (!signal.aborted && options.isConnected) {
            show(note('图片没加载完，这题还没提交。'), action('重新读取进度', load));
          }
        });
      }
    }

    function illustration(parent, raw, label) {
      if (!raw) return;
      const canvas = el('canvas', prefix + 'image');
      canvas.setAttribute('role', 'img');
      canvas.setAttribute('aria-label', label);
      parent.append(canvas);
      if (typeof createImageBitmap !== 'function') {
        canvas.replaceWith(note('当前浏览器无法显示这张图片。'));
        return;
      }
      createImageBitmap(png(raw)).then(bitmap => {
        if (!signal.aborted && canvas.isConnected) {
          canvas.width = bitmap.width;
          canvas.height = bitmap.height;
          canvas.getContext('2d').drawImage(bitmap, 0, 0);
        }
        bitmap.close();
      }).catch(() => canvas.replaceWith(note('图片未能显示。')));
    }

    function evidence(item) {
      const card = el('section', prefix + 'evidence');
      card.append(el('h3', '', item.prompt));
      illustration(card, item.image_png_base64, '揭晓配图');
      if (!item.correct) {
        card.append(el('p', '', '你的选择：' + item.chosen));
        illustration(card, item.chosen_png_base64, '你的选择');
      }
      card.append(el('strong', '', '正确答案：' + item.answer));
      illustration(card, item.answer_png_base64, '正确选项');
      card.append(note(item.reveal));
      if (item.trend.length) {
        const chart = el('ol', prefix + 'trend');
        const peak = Math.max(...item.trend);
        item.trend.forEach((n, index) => {
          const cell = el('li');
          const bar = el('i');
          bar.style.width = `${n / peak * 100}%`;
          cell.append(el('span', '', `${index+1} 月`), bar, ui.stat('strong', '', n.toLocaleString('zh-CN')));
          chart.append(cell);
        });
        card.append(chart);
      }
      if (item.clip) card.append(button('回到当时', e => ui.replay(item.clip, e.currentTarget)));
      return card;
    }

    function reveal(result) {
      const latest = reviews.at(-1);
      const next = current ? action('下一题', play) : action('查看成绩与复盘', () => finish(result));
      show(note(`第 ${reviews.length} 题 · ${latest.correct ? '答对了' : '答错了'}`), evidence(latest), next);
    }

    function finish(result) {
      const counts = new Map();
      let hits = 0;
      const list = el('div', prefix + 'review');
      reviews.forEach((item, i) => {
        const totals = counts.get(item.category) || {hits: 0, total: 0};
        totals.total++;
        if (item.correct) { totals.hits++; hits++; }
        counts.set(item.category, totals);
        const details = el('details');
        details.append(el('summary', '', `${i+1} · ${names[item.category]}　${item.correct ? '答对' : '答错'}`),
          evidence({...item, clip: result.review_clips[i]}));
        list.append(details);
      });
      const breakdown = [...counts].map(([key, v]) => `${names[key]} ${v.hits}/${v.total}`).join('　');
      const save = action('保存成绩单', async () => {
        save.disabled = true;
        try {
          await ui.request('/edition');
          if (!signal.aborted && save.isConnected) ui.save(png(result.score_png_base64), '2026-挑战成绩单.png');
        } catch {
          if (!signal.aborted) status.textContent = '保存失败，请在离开前重试。';
        } finally { save.disabled = false; }
      });
      const score = el('h3', '', '答对 ');
      score.append(ui.stat('bdi', '', String(hits)), el('span', '', ` / ${reviews.length} 题 · ${result.title}`));
      show(score, el('p', '', breakdown), save,
        note('成绩和复盘只在这页显示。离开后不能补领成绩单，已保存的图片无法收回。'),
        el('h3', '', '当场复盘'), list, button('再来一局', load), button('继续阅读 · 写在最后', () => ui.go('E01')));
    }

    load();
  }

  window.YearbookViews = window.YearbookViews || {};
  window.YearbookViews.D00 = quiz;
})();
