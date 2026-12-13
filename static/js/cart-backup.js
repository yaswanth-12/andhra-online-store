// Keeps a copy of a signed-out customer's cart (and their PIN code) in this browser. The server
// already moves the cart into the account at sign-in; this copy is the safety net if the session
// was lost on the way (a new tab, a closed browser, an expired session): after sign-in an empty
// account cart is refilled from it, then the copy is cleared.
(function () {
  "use strict";
  var KEY = "aos-cart-backup", el = document.getElementById("cart-state");
  if (!el || !window.localStorage || !window.fetch) return;
  var state; try { state = JSON.parse(el.textContent); } catch (e) { return; }
  try {
    // A paid order has just been shown: the browser copy of the cart must not refill it later.
    if (document.querySelector("[data-order-paid]")) { localStorage.removeItem(KEY); return; }
    if (!state.auth) {
      if (state.lines.length) {
        localStorage.setItem(KEY, JSON.stringify({ lines: state.lines, pin: state.pin || "", cart: state.cart, at: Date.now() }));
      } else {
        // Empty cart: clear the copy only if this is the same cart, emptied on purpose. A lost
        // session shows no cart at all, and then the copy is kept for after sign-in.
        var old = JSON.parse(localStorage.getItem(KEY) || "null");
        if (old && state.cart && old.cart === state.cart) localStorage.removeItem(KEY);
      }
      return;
    }
    var saved = JSON.parse(localStorage.getItem(KEY) || "null");
    if (!saved || state.count > 0 || !saved.lines || !saved.lines.length || Date.now() - saved.at > 7 * 864e5) {
      localStorage.removeItem(KEY); return;
    }
    var meta = document.querySelector("meta[name=csrf-token]"), m = meta && [null, meta.content]; if (!m || !m[1]) return;
    var post = function (url, body) {
      return fetch(url, { method: "POST", credentials: "same-origin",
        headers: { "X-CSRFToken": m[1], "X-Requested-With": "fetch", "Accept": "application/json",
                   "Content-Type": "application/x-www-form-urlencoded" }, body: body });
    };
    // Items can only be added for a PIN we deliver to, so put the saved PIN back first if needed.
    var ready = (!state.pin && saved.pin) ? post("/pincode/", "pincode=" + encodeURIComponent(saved.pin)) : Promise.resolve();
    ready.then(function () {
      return Promise.all(saved.lines.map(function (l) {
        return post("/cart/add/", "variant=" + encodeURIComponent(l[0]) + "&quantity=" + encodeURIComponent(l[1]))
          .then(function (r) { return r.ok; }, function () { return false; });
      }));
    }).then(function (results) {
      localStorage.removeItem(KEY);
      if (results.some(Boolean)) window.location.reload();
    }).catch(function () {});
  } catch (e) {}
})();
