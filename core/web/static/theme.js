// 全站配色主题（缺省报纸风 / mono 上班摸鱼 / dark 夜间）：
// 选择存本浏览器 localStorage（键 botero_theme），<head> 内同步加载并在
// 首帧前设置 <html data-theme>，避免夜间用户加载闪白。设置页经
// window.BoteroTheme 读写；主题为浏览器本地偏好，不入服务端个人设置。
(function () {
  const KEY = "botero_theme";
  const VALID = ["", "mono", "dark"];

  function get() {
    const v = localStorage.getItem(KEY);
    return VALID.includes(v) ? v : "";
  }

  function apply(v) {
    if (!VALID.includes(v)) v = "";
    if (v) document.documentElement.dataset.theme = v;
    else delete document.documentElement.dataset.theme;
  }

  apply(get());

  // 主题切换圆形扩散的圆心：记录最后一次指针按下位置（键盘/无指针时用视口中心）
  let pointer = null;
  if (typeof document.addEventListener === "function") {
    document.addEventListener(
      "pointerdown",
      function (e) {
        pointer = { x: e.clientX, y: e.clientY };
      },
      true
    );
  }

  function prefersReduced() {
    return (
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
  }

  // 支持 View Transitions 且未开启减少动效 → 圆形扩散；否则同步应用（行为与旧版一致）
  function applyWithTransition(run) {
    if (typeof document.startViewTransition !== "function" || prefersReduced()) {
      run();
      return;
    }
    const w = window.innerWidth || 0;
    const h = window.innerHeight || 0;
    const x = pointer ? pointer.x : w / 2;
    const y = pointer ? pointer.y : h / 2;
    const r = Math.hypot(Math.max(x, w - x), Math.max(y, h - y));
    const root = document.documentElement;
    root.style.setProperty("--vt-x", x + "px");
    root.style.setProperty("--vt-y", y + "px");
    root.style.setProperty("--vt-r", r + "px");
    root.classList.add("theme-vt");
    const done = function () {
      root.classList.remove("theme-vt");
      root.style.removeProperty("--vt-x");
      root.style.removeProperty("--vt-y");
      root.style.removeProperty("--vt-r");
    };
    const transition = document.startViewTransition(run);
    if (transition && transition.finished && transition.finished.then) {
      transition.finished.then(done, done);
    } else {
      setTimeout(done, 450);
    }
  }

  window.BoteroTheme = {
    get,
    set(v) {
      v = VALID.includes(v) ? v : "";
      const run = function () {
        apply(v);
        if (v) localStorage.setItem(KEY, v);
        else localStorage.removeItem(KEY);
      };
      applyWithTransition(run);
    },
  };
})();
