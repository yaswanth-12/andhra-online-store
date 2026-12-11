/* Back-office page guide: remember whether each page's guide was left open or closed. */
(function () {
  document.querySelectorAll("details.page-help[data-help-key]").forEach(function (d) {
    var k = "pagehelp:" + d.dataset.helpKey;
    try { if (localStorage.getItem(k) === "closed") d.open = false; } catch (e) {}
    d.addEventListener("toggle", function () {
      try { localStorage.setItem(k, d.open ? "open" : "closed"); } catch (e) {}
    });
  });
})();
