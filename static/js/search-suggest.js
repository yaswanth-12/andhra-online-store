// Header search: live suggestions as the customer types (ARIA combobox pattern).
// Arrow keys move through the list, Enter opens the highlighted item, Escape closes.
(function () {
  "use strict";
  var input = document.getElementById("site-search");
  var box = document.getElementById("search-suggest");
  if (!input || !box || !window.fetch) return;
  var url = input.dataset.suggestUrl, timer = null, seq = 0, active = -1, items = [];

  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function mark(name, q) {
    var words = q.toLowerCase().split(/\s+/).filter(function (w) { return w.length > 1; });
    var out = esc(name);
    words.forEach(function (w) {
      var re = new RegExp("(^|\\s)(" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "ig");
      out = out.replace(re, "$1<mark>$2</mark>");
    });
    return out;
  }
  function close() {
    box.hidden = true; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant");
    active = -1; items = [];
  }
  function highlight(i) {
    items.forEach(function (el, n) { el.setAttribute("aria-selected", n === i ? "true" : "false"); });
    active = i;
    if (i >= 0) { input.setAttribute("aria-activedescendant", items[i].id); items[i].scrollIntoView({ block: "nearest" }); }
    else input.removeAttribute("aria-activedescendant");
  }
  function render(d) {
    var q = d.q, html = "", n = 0;
    function opt(href, inner, cls) { return '<a id="sg-' + (n++) + '" role="option" aria-selected="false" class="suggest-item ' + (cls || "") + '" href="' + esc(href) + '">' + inner + "</a>"; }
    if (d.spelling) html += '<div class="suggest-spell">Showing matches for <a href="' + esc(input.form.action) + "?q=" + encodeURIComponent(d.spelling) + '"><strong>' + esc(d.spelling) + "</strong></a></div>";
    if (d.products.length) {
      html += '<div class="suggest-head">Products</div>';
      d.products.forEach(function (p) {
        var meta = esc(p.category) + (p.available ? "" : ' · <span class="nd">Not deliverable to ' + esc(d.pin) + "</span>");
        html += opt(p.url, (p.image ? '<img src="' + esc(p.image) + '" alt="">' : "") +
          '<span class="suggest-text"><span class="suggest-name">' + mark(p.name, d.spelling || q) + '</span><span class="suggest-meta">' + meta + "</span></span>" +
          (p.price ? '<span class="suggest-price">' + esc(p.price) + "</span>" : ""));
      });
    }
    if (d.categories.length) {
      html += '<div class="suggest-head">Categories</div>';
      d.categories.forEach(function (c) { html += opt(c.url, '<span class="suggest-cat">' + esc(c.name) + "</span>"); });
    }
    if (!d.products.length && !d.categories.length) html += '<div class="suggest-empty">No products match "' + esc(q) + '". Try another spelling or a shorter word.</div>';
    html += opt(input.form.action + "?q=" + encodeURIComponent(q), 'See all results for "' + esc(q) + '"', "suggest-all");
    box.innerHTML = html;
    items = [].slice.call(box.querySelectorAll("[role=option]"));
    box.hidden = false; input.setAttribute("aria-expanded", "true"); active = -1;
  }
  function fetchSuggest() {
    var q = input.value.trim();
    if (q.length < 2) { close(); return; }
    var mine = ++seq;
    fetch(url + "?q=" + encodeURIComponent(q), { headers: { "Accept": "application/json" } })
      .then(function (r) { return r.json(); })
      .then(function (d) { if (mine === seq && input.value.trim() === d.q) render(d); })
      .catch(function () {});
  }
  input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(fetchSuggest, 160); });
  input.addEventListener("focus", function () { if (input.value.trim().length >= 2 && box.hidden) fetchSuggest(); });
  input.addEventListener("keydown", function (e) {
    if (box.hidden) { if (e.key === "ArrowDown") { fetchSuggest(); e.preventDefault(); } return; }
    if (e.key === "ArrowDown") { highlight(Math.min(active + 1, items.length - 1)); e.preventDefault(); }
    else if (e.key === "ArrowUp") { highlight(Math.max(active - 1, -1)); e.preventDefault(); }
    else if (e.key === "Enter" && active >= 0) { e.preventDefault(); window.location.href = items[active].href; }
    else if (e.key === "Escape") { close(); }
  });
  document.addEventListener("click", function (e) { if (!input.form.contains(e.target)) close(); });
  box.addEventListener("mousedown", function (e) { e.preventDefault(); });  // keep focus in the input while clicking
})();
