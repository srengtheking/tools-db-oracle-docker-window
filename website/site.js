(function () {
  "use strict";
  var root = document.documentElement, body = document.body, text = body.dataset;
  function save(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private window */ } }
  function el(tag, cls, inner) { var e = document.createElement(tag); if (cls) e.className = cls; if (inner) e.textContent = inner; return e; }

  // dark and light
  document.querySelector("[data-act=theme]").addEventListener("click", function () {
    var dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark"; save("theme", root.dataset.theme);
  });
  // menu on small screens
  var menu = document.querySelector("[data-act=menu]"), nav = document.getElementById("nav");
  menu.addEventListener("click", function () { menu.setAttribute("aria-expanded", String(nav.classList.toggle("open"))); });

  // copy buttons
  document.querySelectorAll("pre.code").forEach(function (pre) {
    var b = el("button", "copy", text.copy); b.type = "button";
    b.addEventListener("click", function () {
      navigator.clipboard.writeText(pre.querySelector("code").textContent).then(function () {
        b.textContent = text.copied; setTimeout(function () { b.textContent = text.copy; }, 1500);
      });
    });
    var box = el("div", "codebox"); pre.parentNode.insertBefore(box, pre); box.append(pre, b);
  });

  // steps for Windows or macOS
  var pick = document.querySelectorAll("[data-os-pick]");
  function show(os) {
    root.dataset.os = os;
    pick.forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.osPick === os)); });
  }
  pick.forEach(function (b) { b.addEventListener("click", function () { save("os", b.dataset.osPick); show(b.dataset.osPick); }); });
  show(root.dataset.os || "all");

  // search
  var dialog = document.getElementById("search"), input = dialog.querySelector("input"), list = dialog.querySelector("ul"), none = dialog.querySelector("p"), data = null;
  function open() {
    dialog.showModal(); input.select();
    if (!data) fetch(text.base + text.lang + "search.json").then(function (r) { return r.json(); }).then(function (d) { data = d; find(); });
  }
  document.querySelector("[data-act=search]").addEventListener("click", open);
  dialog.querySelector("[data-act=close]").addEventListener("click", function () { dialog.close(); });
  dialog.addEventListener("click", function (e) { if (e.target === dialog) dialog.close(); });
  document.addEventListener("keydown", function (e) {
    var typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
    if ((e.key === "/" && !typing) || (e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey))) { e.preventDefault(); open(); }
  });
  function count(where, what) { return where.split(what).length - 1; }
  function find() {
    // the same rules as the search inside the program: 'ora 1017' also finds ORA-01017
    var q = input.value.toLowerCase().trim().replace(/\b(ora|lrm)[\s-]*0*(\d{1,5})\b/g, function (_, a, n) { return a + "-" + n.padStart(5, "0"); });
    var words = q.split(/\s+/).filter(Boolean), hits = [];
    list.textContent = "";
    if (data && words.length) data.forEach(function (t) {
      var title = (t.id + " " + t.title).toLowerCase(), extra = t.keys.toLowerCase(), low = t.text.toLowerCase(), score = title.indexOf(q) >= 0 ? 20 : 0;
      for (var i = 0; i < words.length; i++) {
        var p = (title.indexOf(words[i]) >= 0 ? 12 : 0) + (extra.indexOf(words[i]) >= 0 ? 5 : 0) + Math.min(4, count(low, words[i]));
        if (!p) return; score += p;
      }
      hits.push([score, t, Math.max(0, low.indexOf(words[0]) - 50)]);
    });
    hits.sort(function (a, b) { return b[0] - a[0]; });
    hits.slice(0, 12).forEach(function (h) {
      var a = el("a"), li = el("li"); a.href = text.base + text.lang + h[1].url;
      a.append(el("strong", "", h[1].title), el("span", "", (h[2] ? "…" : "") + h[1].text.substr(h[2], 130) + "…")); li.append(a); list.append(li);
    });
    none.hidden = !(data && words.length && !hits.length);
  }
  input.addEventListener("input", find);
  input.addEventListener("keydown", function (e) { if (e.key === "Enter" && list.querySelector("a")) list.querySelector("a").click(); });
})();
