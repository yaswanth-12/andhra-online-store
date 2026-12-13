// Asks before a destructive form submits, for example deleting a saved address.
// Use on any <form data-confirm> with optional data-confirm-title, -body, -ok and -cancel.
// Text is set with textContent, so values from the page are never parsed as HTML.
(function () {
  "use strict";
  if (window.__confirmSubmit) return;
  window.__confirmSubmit = true;

  var dlg = document.createElement("dialog");
  dlg.className = "confirm-dialog";
  dlg.setAttribute("aria-labelledby", "confirm-title");
  dlg.setAttribute("aria-describedby", "confirm-body");
  var body = document.createElement("div");
  body.className = "confirm-inner";
  var h = document.createElement("h2"); h.id = "confirm-title";
  var p = document.createElement("p"); p.id = "confirm-body";
  var actions = document.createElement("div"); actions.className = "confirm-actions";
  var cancel = document.createElement("button"); cancel.type = "button"; cancel.className = "btn btn-secondary";
  var ok = document.createElement("button"); ok.type = "button"; ok.className = "btn btn-danger-solid";
  actions.appendChild(cancel); actions.appendChild(ok);
  body.appendChild(h); body.appendChild(p); body.appendChild(actions);
  dlg.appendChild(body);
  document.body.appendChild(dlg);

  var pending = null, opener = null;
  function close() { if (dlg.open) dlg.close(); }
  cancel.addEventListener("click", close);
  ok.addEventListener("click", function () {
    var f = pending; pending = null; close();
    if (f) { f.dataset.confirmed = "1"; f.submit(); }
  });
  dlg.addEventListener("click", function (e) { if (e.target === dlg) close(); });
  dlg.addEventListener("close", function () { pending = null; if (opener && opener.focus) opener.focus(); });

  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (!f.matches || !f.matches("form[data-confirm]") || f.dataset.confirmed) return;
    e.preventDefault();
    var title = f.dataset.confirmTitle || "Are you sure?";
    if (!dlg.showModal) { if (window.confirm(title)) { f.dataset.confirmed = "1"; f.submit(); } return; }
    h.textContent = title;
    p.textContent = f.dataset.confirmBody || "";
    p.hidden = !f.dataset.confirmBody;
    ok.textContent = f.dataset.confirmOk || "Delete";
    cancel.textContent = f.dataset.confirmCancel || "Cancel";
    pending = f; opener = document.activeElement;
    dlg.showModal();
    cancel.focus(); // the safe choice is the default
  });
})();
