/* Back-office page guide: closed by default; each page remembers if the user left its guide open. */
(function () {
  document.querySelectorAll("details.page-help[data-help-key]").forEach(function (d) {
    var k = "pagehelp:" + d.dataset.helpKey;
    try { if (localStorage.getItem(k) === "open") d.open = true; } catch (e) {}
    d.addEventListener("toggle", function () {
      try { localStorage.setItem(k, d.open ? "open" : "closed"); } catch (e) {}
    });
  });
})();
