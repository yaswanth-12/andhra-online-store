/* Back-office page guide: always starts closed on every page load. Earlier versions remembered an
   open guide per page; those saved states are cleared so no page opens its guide by itself. */
(function () {
  try {
    for (var i = localStorage.length - 1; i >= 0; i--) {
      var k = localStorage.key(i);
      if (k && k.indexOf("pagehelp:") === 0) localStorage.removeItem(k);
    }
  } catch (e) {}
  document.querySelectorAll("details.page-help").forEach(function (d) { d.open = false; });
})();
