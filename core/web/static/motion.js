/* 全站动效助手：揭示、图片淡入与灯箱缩放都是渐进增强，不阻塞内容或交互。 */
(function () {
  "use strict";

  var preference = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (preference.matches) return;

  var rootStyle = window.getComputedStyle(document.documentElement);
  var fast = parseFloat(rootStyle.getPropertyValue("--motion-fast"));
  var base = parseFloat(rootStyle.getPropertyValue("--motion-base"));
  var slow = parseFloat(rootStyle.getPropertyValue("--motion-slow"));
  var ease = rootStyle.getPropertyValue("--ease").trim();
  var step = parseFloat(rootStyle.getPropertyValue("--reveal-step"));
  var cap = parseFloat(rootStyle.getPropertyValue("--reveal-cap"));

  var observed = new WeakSet();
  var pendingImages = new WeakSet();
  var observer;
  var selector = "[data-reveal], img";

  function register(el, index) {
    if (el.tagName === "IMG" && !el.complete && el.animate && !el.closest(".lightbox")) pendingImages.add(el);
    if (!el.hasAttribute("data-reveal") || observed.has(el) || el.classList.contains("revealed")) return index;
    observed.add(el);
    var delay = el.getAttribute("data-reveal-delay");
    el.style.setProperty("--reveal-delay", (delay || Math.min(index * step, cap)) + "ms");
    observer.observe(el);
    return index + 1;
  }

  function scan(root, index) {
    var children = root.querySelectorAll(selector);
    for (var i = 0; i < children.length; i++) index = register(children[i], index);
    return index;
  }

  function reveal(root) {
    if (observer) scan(root || document, 0);
  }

  // 必须能接管后续插入的卡片才隐藏待揭示内容，否则保留静态页面。
  if (window.IntersectionObserver && window.MutationObserver) {
    observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("revealed");
        observer.unobserve(entry.target);
      });
    }, { rootMargin: "0px 0px 25% 0px", threshold: 0 });

    // 新增父容器和它的子项可能同批送达。只扫描最外层的新子树。
    var mutations = new MutationObserver(function (records) {
      var roots = new Set();
      records.forEach(function (record) {
        record.addedNodes.forEach(function (node) {
          if (node.nodeType === 1 && node.isConnected) roots.add(node);
        });
      });
      var index = 0;
      roots.forEach(function (node) {
        for (var parent = node.parentElement; parent; parent = parent.parentElement) {
          if (roots.has(parent)) return;
        }
        index = scan(node, register(node, index));
      });
    });
    mutations.observe(document.body, { childList: true, subtree: true });
    reveal();
    document.documentElement.classList.add("js-motion");
  }

  // load 回调时 complete 已经为真；是否命中缓存要在接管节点时判断。
  document.addEventListener("error", function (e) { pendingImages.delete(e.target); }, true);
  document.addEventListener("load", function (e) {
    var img = e.target;
    if (!pendingImages.delete(img) || preference.matches || img.closest(".lightbox") || !img.animate) return;
    img.animate([{ opacity: 0 }, { opacity: 1 }], { duration: fast, easing: ease });
  }, true);

  // 使用最终图片的比例。不同裁剪只对齐中心，不改变图片尺寸或请求地址。
  function zoom(img, source, closing) {
    if (preference.matches || !source || !source.isConnected || !img.animate || !img.naturalWidth) return;
    var from = source.getBoundingClientRect();
    var to = img.getBoundingClientRect();
    if (!from.width || !from.height || !to.width || !to.height ||
        from.bottom <= 0 || from.right <= 0 || from.top >= window.innerHeight || from.left >= window.innerWidth) return;
    var x = from.left - to.left + (from.width - to.width) / 2;
    var y = from.top - to.top + (from.height - to.height) / 2;
    var scale = Math.min(from.width / to.width, from.height / to.height);
    var small = { transform: "translate(" + x + "px," + y + "px) scale(" + scale + ")" };
    var full = { transform: "none" };
    return img.animate(closing ? [full, small] : [small, full], { duration: base, easing: ease });
  }

  function loading(el, on) {
    if (!el) return;
    el.classList.toggle("motion-loading", !!on && !preference.matches);
  }

  function animateNumber(el, to, opts) {
    if (!el) return;
    var opt = opts || {};
    var duration = opt.duration || slow;
    var decimals = opt.decimals || 0;
    var from = opt.from !== undefined
      ? opt.from
      : parseFloat(el.dataset.value !== undefined ? el.dataset.value : el.textContent);
    if (!isFinite(from)) from = 0;
    var start = null;
    function frame(now) {
      if (start === null) start = now;
      var p = preference.matches ? 1 : Math.min(1, (now - start) / duration);
      var eased = 1 - Math.pow(1 - p, 3); // easeOutCubic
      var v = from + (to - from) * eased;
      var text = (p === 1 ? to : v).toFixed(decimals);
      if (opt.render) opt.render(text, p === 1);
      else el.textContent = text;
      if (p < 1) requestAnimationFrame(frame);
      else el.dataset.value = String(to);
    }
    requestAnimationFrame(frame);
  }

  window.Motion = {
    reveal: reveal,
    loading: loading,
    animateNumber: animateNumber,
    zoom: zoom,
    reduced: false
  };
})();
