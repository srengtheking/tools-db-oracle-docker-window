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

  // the list of topics: hidden and shown. Remembered on a wide screen, closed at first on a phone
  var side = document.querySelector("[data-act=side]"), small = matchMedia("(max-width: 860px)");
  if (side) {
    var docs = document.querySelector(".docs"), seen = function () { return small.matches ? docs.classList.contains("topics") : root.dataset.side !== "off"; };
    var say = function () { side.setAttribute("aria-expanded", String(seen())); };
    side.addEventListener("click", function () {
      if (small.matches) docs.classList.toggle("topics");
      else { root.dataset.side = seen() ? "off" : "on"; save("side", root.dataset.side); }
      say();
    });
    small.addEventListener("change", say); say();
    var now = document.querySelector(".side [aria-current]"), list0 = document.getElementById("side");
    if (now && !small.matches) list0.scrollTop = Math.max(0, now.offsetTop - list0.offsetTop - 160);
  }

  // pictures: a click shows them in a window, a second click in full size
  var shots = document.querySelectorAll("a.shot");
  if (shots.length) {
    var pic = el("dialog"), big = el("img"), bar = el("p"), name = el("span"), shut = el("button", "tool", text.close);
    pic.id = "picture"; shut.type = "button"; bar.append(name, shut); pic.append(big, bar); body.append(pic);
    shut.addEventListener("click", function () { pic.close(); });
    pic.addEventListener("click", function (e) { if (e.target === pic) pic.close(); });
    big.addEventListener("click", function () { pic.classList.toggle("full"); });
    shots.forEach(function (a) {
      a.addEventListener("click", function (e) {
        if (e.ctrlKey || e.metaKey || e.shiftKey) return;      // the browser opens a new tab
        e.preventDefault(); var small_ = a.querySelector("img");
        big.src = a.href; big.alt = small_.alt; name.textContent = small_.alt; pic.setAttribute("aria-label", small_.alt); pic.classList.remove("full"); pic.showModal();
      });
    });
  }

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
