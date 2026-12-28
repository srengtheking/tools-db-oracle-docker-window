// Runs before the page is drawn, so that it never flashes in the wrong colours.
(function () {
  var d = document.documentElement, get = function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } };
  var t = get("theme"); if (t === "dark" || t === "light") d.dataset.theme = t;
  var os = get("os"); if (!os) os = /Mac/.test(navigator.platform) ? "macos" : /Win/.test(navigator.platform) ? "windows" : "all";
  if (get("side") === "off") d.dataset.side = "off";
  d.dataset.os = os; d.classList.add("js");
})();
