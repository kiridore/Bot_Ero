/* ============================================================
   全站动效助手（零依赖）
   - 注入 <html>.js-motion 后 CSS 揭示层才生效（JS 失败内容可见）
   - 暴露 window.Motion：
       reveal(root?)          扫描并观察 [data-reveal]
       loading(el, on)        加载态脉动开关（.motion-loading）
       animateNumber(el,to,o) 数字滚动（easeOutCubic，duration/decimals 可配）
   - 图片加载淡入：捕获 load 事件，对未缓存图片用 WAAPI 播一次 opacity 淡入
   - prefers-reduced-motion 下整体禁用
   ============================================================ */
(function () {
  "use strict";

  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduced) return;

  document.documentElement.classList.add("js-motion");

  // 时长/曲线运行时读 :root token（唯一来源 base.css，不写死字面量）
  var rootStyle = window.getComputedStyle(document.documentElement);
  var FADE_DURATION = parseFloat(rootStyle.getPropertyValue("--motion-fast")) || 150;
  var FADE_EASING = rootStyle.getPropertyValue("--ease").trim() || "ease-out";

  // 视口下方 25% 为预揭示区：卡片还在折叠线下就开始进场动画，
  // 滚动到时已完整可见，避免"滚到空白板面等卡片出现"
  var observer = "IntersectionObserver" in window
    ? new IntersectionObserver(onIntersect, {
        rootMargin: "0px 0px 25% 0px",
        threshold: 0
      })
    : null;

  function onIntersect(entries) {
    for (var i = 0; i < entries.length; i++) {
      if (entries[i].isIntersecting) revealNow(entries[i].target);
    }
  }

  function revealNow(el) {
    el.classList.add("revealed");
    if (observer) observer.unobserve(el);
  }

  function applyDelay(el) {
    var d = el.getAttribute("data-reveal-delay");
    if (d) el.style.setProperty("--reveal-delay", d + "ms");
  }

  function reveal(root) {
    var els = (root || document).querySelectorAll("[data-reveal]:not(.revealed)");
    if (!observer) {
      for (var i = 0; i < els.length; i++) revealNow(els[i]);
      return;
    }
    for (var j = 0; j < els.length; j++) {
      applyDelay(els[j]);
      observer.observe(els[j]);
    }
  }

  function loading(el, on) {
    if (!el) return;
    el.classList.toggle("motion-loading", !!on);
  }

  function animateNumber(el, to, opts) {
    if (!el) return;
    var opt = opts || {};
    var duration = opt.duration || 600;
    var decimals = opt.decimals || 0;
    var from = opt.from !== undefined
      ? opt.from
      : parseFloat(el.dataset.value !== undefined ? el.dataset.value : el.textContent);
    if (!isFinite(from)) from = 0;
    var start = null;
    function frame(now) {
      if (start === null) start = now;
      var p = Math.min(1, (now - start) / duration);
      var eased = 1 - Math.pow(1 - p, 3); // easeOutCubic
      var v = from + (to - from) * eased;
      el.textContent = v.toFixed(decimals);
      if (p < 1) {
        requestAnimationFrame(frame);
      } else {
        el.textContent = to.toFixed(decimals);
        el.dataset.value = String(to);
      }
    }
    requestAnimationFrame(frame);
  }

  // —— 图片加载淡入：load 不冒泡但捕获可拿到；缓存命中（complete）直接跳过避免闪，
  //    灯箱内图片跳过（保留 is-loading 的 .25 占位语义）；WAAPI 无 fill，结束无残留状态 ——
  var faded = typeof WeakSet === "function" ? new WeakSet() : null;

  function fadeInImage(img) {
    if (!img || typeof img.animate !== "function") return;
    if (faded && faded.has(img)) return;
    if (img.closest && img.closest(".lightbox")) return;
    if (img.complete) return; // 已加载完（缓存命中/首帧前已解码）：不闪
    if (faded) faded.add(img);
    img.animate(
      [{ opacity: 0 }, { opacity: 1 }],
      { duration: FADE_DURATION, easing: FADE_EASING }
    );
  }

  document.addEventListener(
    "load",
    function (e) {
      var t = e.target;
      if (t && t.tagName === "IMG") fadeInImage(t);
    },
    true
  );

  // 动态插入的内容自动接管：同一批新增的 [data-reveal] 元素自动交错揭示
  if ("MutationObserver" in window) {
    var pending = false;
    var newEls = [];
    var mo = new MutationObserver(function (mutations) {
      for (var i = 0; i < mutations.length; i++) {
        var nodes = mutations[i].addedNodes;
        for (var j = 0; j < nodes.length; j++) {
          var node = nodes[j];
          if (node.nodeType !== 1) continue;
          if (node.hasAttribute("data-reveal") && !node.classList.contains("revealed")) {
            newEls.push(node);
          }
          var inner = node.querySelectorAll("[data-reveal]:not(.revealed)");
          for (var k = 0; k < inner.length; k++) newEls.push(inner[k]);
        }
      }
      if (pending) return;
      pending = true;
      requestAnimationFrame(function () {
        pending = false;
        var batch = newEls;
        newEls = [];
        for (var i = 0; i < batch.length; i++) {
          batch[i].style.setProperty("--reveal-delay", Math.min(i * 40, 300) + "ms");
          if (observer) observer.observe(batch[i]);
          else revealNow(batch[i]);
        }
      });
    });
    mo.observe(document.body, { childList: true, subtree: true });
  }

  reveal(document);

  window.Motion = {
    reveal: reveal,
    loading: loading,
    animateNumber: animateNumber,
    reduced: reduced
  };
})();
