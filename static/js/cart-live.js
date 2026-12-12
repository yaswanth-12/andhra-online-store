// Add to cart and the − qty + steppers without reloading the page (the page keeps its scroll position).
// Without JavaScript, or if fetch fails, the same forms post normally and come back to the same page.
(function () {
  "use strict";
  if (!window.fetch || !window.FormData) return;

  var toastEl, toastTimer;
  function toast(text, kind) {
    if (!toastEl) {
      toastEl = document.createElement("div");
      toastEl.className = "cart-toast";
      toastEl.setAttribute("role", "status");
      toastEl.setAttribute("aria-live", "polite");
      document.body.appendChild(toastEl);
    }
    toastEl.className = "cart-toast show" + (kind === "error" ? " error" : "");
    toastEl.innerHTML = "";
    var span = document.createElement("span");
    span.textContent = text;
    toastEl.appendChild(span);
    if (kind !== "error") {
      var a = document.createElement("a");
      a.href = "/cart/"; a.textContent = "View cart";
      toastEl.appendChild(a);
    }
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("show"); }, 2800);
  }

  function updateCount(n) {
    if (typeof n !== "number") return;
    document.querySelectorAll(".cart-count").forEach(function (el) {
      el.textContent = n;
      el.classList.remove("bump"); void el.offsetWidth; el.classList.add("bump");
      var link = el.closest("a");
      if (link) link.setAttribute("aria-label", "Cart, " + n + " item" + (n === 1 ? "" : "s"));
    });
  }

  function syncDetail(slot, qty) {
    var row = slot.closest("[data-buy-row]");
    if (!row) return;
    row.classList.toggle("in-cart", qty > 0);
    var note = document.querySelector("[data-in-cart-note]");
    if (note) note.hidden = !(qty > 0);
    var form = row.closest("form");
    var radio = form && form.querySelector("input[name=variant]:checked");
    if (radio) radio.dataset.inCart = qty;
    var sel = row.querySelector("select[name=quantity]");
    if (sel) sel.selectedIndex = 0;
  }

  function refocus(slot, step) {
    var target = slot.querySelector('[data-step="' + step + '"]:not(:disabled)') ||
      slot.querySelector('[data-step]:not(:disabled)');
    if (!target) {
      var row = slot.closest("[data-buy-row]");
      target = row && row.querySelector(".add-btn");
    }
    if (target) target.focus({ preventScroll: true });
  }

  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form.matches || !form.matches("[data-cart-form]")) return;
    var sub = e.submitter;
    if (sub && sub.name === "buy_now") return;            // Buy now goes straight to checkout
    var slot = (sub && sub.closest("[data-cart-slot]")) || form.closest("[data-cart-slot]") ||
      form.querySelector("[data-cart-slot]");
    if (!slot) return;
    e.preventDefault();

    var action = sub && sub.hasAttribute("formaction") ? sub.formAction : form.action;
    var data = new FormData(form);
    if (sub && sub.name) data.append(sub.name, sub.value);
    var step = sub ? sub.dataset.step : "add";
    var buttons = [].slice.call(slot.querySelectorAll("button")).concat(sub ? [sub] : []);
    buttons.forEach(function (b) { b.disabled = true; });
    slot.setAttribute("aria-busy", "true");

    fetch(action, {
      method: "POST", body: data, credentials: "same-origin",
      headers: { "X-Requested-With": "fetch", "Accept": "application/json" }
    }).then(function (r) { return r.json(); }).then(function (d) {
      updateCount(d.cart_count);
      if (!d.ok) { toast(d.message || "Could not update your cart.", "error"); buttons.forEach(function (b) { b.disabled = false; }); return; }
      slot.innerHTML = d.html;
      syncDetail(slot, d.quantity);
      if (step === "add" && d.message) toast(d.message);
      refocus(slot, step === "add" ? "plus" : step);
    }).catch(function () {
      buttons.forEach(function (b) { b.disabled = false; });
      toast("Could not reach the store. Please try again.", "error");
    }).then(function () { slot.removeAttribute("aria-busy"); });
  });

  // Product page: switching pack size shows the stepper if that size is already in the cart.
  var row = document.querySelector("[data-buy-row]");
  if (row) {
    var slot = row.querySelector("[data-cart-slot]");
    row.closest("form").querySelectorAll("input[name=variant]").forEach(function (r) {
      r.addEventListener("change", function () {
        var qty = parseInt(r.dataset.inCart || "0", 10);
        row.classList.remove("in-cart");
        var note = document.querySelector("[data-in-cart-note]");
        if (note) note.hidden = true;
        slot.innerHTML = "";
        if (qty > 0 && r.dataset.available === "1") {
          fetch(row.dataset.widgetUrl + "?widget=detail&variant=" + encodeURIComponent(r.value), {
            credentials: "same-origin", headers: { "X-Requested-With": "fetch", "Accept": "application/json" }
          }).then(function (x) { return x.json(); }).then(function (d) {
            if (!r.checked) return;
            slot.innerHTML = d.html;
            syncDetail(slot, d.quantity);
          }).catch(function () {});
        }
      });
    });
  }
})();
