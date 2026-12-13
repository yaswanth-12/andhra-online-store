// Asks "Sign out of your account?" before any sign-out button submits, so a stray tap does not log anyone out.
// Works on any page that has <form data-signout>; the dialog styles itself, so it also works in the back office.
(function () {
  "use strict";
  if (window.__signoutConfirm) return;
  window.__signoutConfirm = true;

  var css = document.createElement("style");
  css.textContent =
    "dialog.so-dialog{border:0;border-radius:18px;padding:0;width:min(400px,100% - 2rem);box-shadow:0 20px 60px rgba(0,0,0,.35);color:#3a2418;background:#fff8ec;font-family:inherit}" +
    "dialog.so-dialog::backdrop{background:rgba(43,23,15,.55)}" +
    ".so-body{padding:1.4rem 1.4rem 1.2rem}.so-body h2{margin:0 0 .4rem;font-size:1.35rem;color:#3a2418}.so-body p{margin:0 0 1.2rem;line-height:1.45}" +
    ".so-actions{display:flex;gap:.6rem;flex-wrap:wrap}.so-actions button{flex:1 1 140px;min-height:44px;border-radius:10px;font:inherit;font-weight:700;cursor:pointer;border:2px solid #7a1f1f}" +
    ".so-cancel{background:transparent;color:#7a1f1f}.so-go{background:#7a1f1f;color:#fff8ec}" +
    ".so-actions button:focus-visible{outline:3px solid #dca700;outline-offset:2px}";
  document.head.appendChild(css);

  var dlg = document.createElement("dialog");
  dlg.className = "so-dialog";
  dlg.setAttribute("aria-labelledby", "so-title");
  dlg.innerHTML =
    '<div class="so-body"><h2 id="so-title">Sign out of your account?</h2>' +
    "<p>You will need to sign in again to see your orders and check out.</p>" +
    '<div class="so-actions"><button type="button" class="so-cancel">Stay signed in</button>' +
    '<button type="button" class="so-go">Sign out</button></div></div>';
  document.body.appendChild(dlg);

  var pending = null, opener = null;
  function close() { if (dlg.open) dlg.close(); }
  dlg.querySelector(".so-cancel").addEventListener("click", close);
  dlg.querySelector(".so-go").addEventListener("click", function () {
    var f = pending; pending = null; close();
    if (f) { f.dataset.confirmed = "1"; f.submit(); }
  });
  dlg.addEventListener("click", function (e) { if (e.target === dlg) close(); }); // tap outside
  dlg.addEventListener("close", function () { pending = null; if (opener && opener.focus) opener.focus(); });

  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (!f.matches || !f.matches("form[data-signout]") || f.dataset.confirmed) return;
    e.preventDefault();
    if (!dlg.showModal) { if (window.confirm("Sign out of your account?")) { f.dataset.confirmed = "1"; f.submit(); } return; }
    pending = f; opener = document.activeElement;
    dlg.showModal();
    dlg.querySelector(".so-cancel").focus();  // the safe choice is the default
  });
})();
