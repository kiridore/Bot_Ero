(function () {
  "use strict";

  // 共享灯箱：点击时间线事件图片 / 议事厅正文图片 / 活动归档作品图在当前页放大预览。
  // 复用 base.css 中既有的 .lightbox 报纸风样式。
  var overlay = null;

  function close() {
    if (!overlay) return;
    var el = overlay;
    overlay = null;
    if (el.zoom) el.zoom.cancel();
    if (window.Motion) window.Motion.zoom(el.image, el.source, true);
    var finish = function () {
      if (el.parentNode) el.parentNode.removeChild(el);
    };
    var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce || typeof el.ontransitionend === "undefined") {
      finish();
      return;
    }
    el.classList.add("closing");
    if (el.getAnimations && !el.getAnimations().length) {
      finish();
      return;
    }
    var timer = setTimeout(finish, 400); // 兜底：元素不可见/过渡被打断时不致残留
    el.addEventListener("transitionend", function (e) {
      if (e.target !== el) return; // 子元素（img）的 transitionend 不截断关闭
      clearTimeout(timer);
      finish();
    });
  }

  function open(url, caption, source) {
    if (!url) return;
    if (overlay) close();

    var el = document.createElement("div");
    overlay = el;
    el.className = "lightbox is-loading";
    el.setAttribute("role", "dialog");
    el.setAttribute("aria-modal", "true");
    el.source = source;

    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "lightbox-close";
    btn.setAttribute("aria-label", "关闭");
    btn.textContent = "×";

    var figure = document.createElement("figure");
    var img = document.createElement("img");
    img.alt = caption || "";
    el.image = img;
    img.addEventListener("load", function () {
      if (overlay !== el) return;
      el.classList.remove("is-loading");
      if (window.Motion) el.zoom = window.Motion.zoom(img, source, false);
    });
    img.addEventListener("error", function () {
      el.classList.remove("is-loading");
    });
    figure.appendChild(img);
    if (caption) {
      var cap = document.createElement("figcaption");
      cap.textContent = caption;
      figure.appendChild(cap);
    }

    el.append(btn, figure);
    el.addEventListener("click", function (e) {
      if (el === overlay && (e.target === el || e.target === btn)) close();
    });
    document.body.appendChild(el);
    img.src = url;
  }

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && overlay) {
      e.preventDefault();
      close();
    }
  });

  document.addEventListener("click", function (e) {
    var el = e.target.closest(".tl-images a, img.forum-img, img.work-img, img.trpg-img");
    if (!el) return;
    var url = el.tagName === "A" ? el.getAttribute("href") : el.getAttribute("src");
    if (!url || url.startsWith("#")) return;
    e.preventDefault();
    var img = el.tagName === "A" ? el.querySelector("img") : el;
    open(url, img ? img.getAttribute("alt") : "", img);
  });

  window.GalleryLightbox = { open: open, close: close };
})();
