/* 站点导航条：全站共享。点击跳转导航主页与各功能分区（同源路径），当前分区高亮。
   部署时修改 NAV_HOME_URL（导航主页地址）。 */
const NAV_HOME_URL = "https://littlero.tech";
const NAV_HOME_LABEL = "小埃中继站";
const NAV_ITEMS = [
  { label: "图库", path: "/gallery" },
  { label: "议事厅", path: "/forum" },
  { label: "个人中心", path: "/profile" },
  { label: "跑团", path: "/trpg" },
  { label: "留言簿", path: "/guestbook" },
  { label: "日程", path: "/profile/schedule" },
  { label: "活动", path: "/activities" },
  { label: "直播", path: "/live" },
  { label: "工具箱", path: "/tools" },
];

(function () {
  const current = location.pathname;
  // 最长前缀匹配：/trpg/records 仍点亮「跑团」，页内用「车卡 / 跑团记录」页签切换
  const active = NAV_ITEMS
    .filter((it) => current === it.path || current.startsWith(it.path + "/"))
    .sort((a, b) => b.path.length - a.path.length)[0];
  const links = NAV_ITEMS.map(
    (it) =>
      `<a href="${it.path}"${it === active ? ' class="active"' : ""}>${it.label}</a>`
  ).join("");

  const nav = document.createElement("nav");
  nav.className = "site-nav";
  nav.setAttribute("aria-label", "站点导航");
  nav.innerHTML =
    `<a class="site-nav-brand" href="${NAV_HOME_URL}">${NAV_HOME_LABEL}</a>` +
    `<span class="site-nav-sep"></span>` +
    links;
  document.body.insertBefore(nav, document.body.firstChild);
})();
