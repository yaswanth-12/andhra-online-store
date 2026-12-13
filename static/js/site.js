// Small progressive enhancements. Every feature works without JavaScript.
(function () {
  "use strict";

  // PIN code dialog (A3.1): opens on first visit and from the header chip.
  var dialog = document.getElementById("pin-dialog");
  function openPin() {
    if (!dialog) return;
    if (typeof dialog.showModal === "function") { dialog.showModal(); } else { dialog.setAttribute("open", ""); }
    var input = document.getElementById("pin-input");
    if (input) { input.focus(); input.select(); }
  }
  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-open-pin]")) { e.preventDefault(); openPin(); }
  });
  if (dialog) {
    dialog.addEventListener("click", function (e) { if (e.target === dialog) dialog.close(); });
    if (dialog.hasAttribute("data-auto-open")) { openPin(); }
  }
  var pinInput = document.getElementById("pin-input");
  if (pinInput) pinInput.addEventListener("input", function () { pinInput.value = pinInput.value.replace(/\D/g, "").slice(0, 6); });

  // Auto-submit selects (sort, cart quantity).
  document.querySelectorAll("select[data-autosubmit]").forEach(function (s) {
    s.addEventListener("change", function () { s.form.submit(); });
  });

  // Collapse filters on small screens.
  var filters = document.querySelector("[data-filters]");
  if (filters && window.matchMedia("(max-width: 959px)").matches) filters.removeAttribute("open");

  // Product gallery.
  document.querySelectorAll("[data-gallery]").forEach(function (g) {
    var main = g.querySelector("[data-main]");
    g.querySelectorAll(".thumbs button").forEach(function (b) {
      b.addEventListener("click", function () {
        main.src = b.dataset.src; main.alt = b.dataset.alt;
        g.querySelectorAll(".thumbs button").forEach(function (o) { o.setAttribute("aria-pressed", "false"); });
        b.setAttribute("aria-pressed", "true");
      });
    });
  });

  // Pack size selection updates price, stock and the Add to Cart state.
  var buy = document.querySelector("[data-buy-form]");
  if (buy) {
    var priceOut = buy.querySelector("[data-price-out]");
    var mrpOut = buy.querySelector("[data-mrp-out]");
    var stockOut = buy.querySelector("[data-stock-out]");
    var reasonOut = buy.querySelector("[data-reason-out]");
    buy.querySelectorAll("input[name=variant]").forEach(function (r) {
      r.addEventListener("change", function () {
        var ok = r.dataset.available === "1";
        if (priceOut && r.dataset.price) priceOut.textContent = r.dataset.price;
        if (mrpOut) mrpOut.textContent = r.dataset.mrp || "";
        if (stockOut) {
          var n = parseInt(r.dataset.stock, 10);
          stockOut.innerHTML = ok ? (n <= 10 ? '<span class="stock-low">Only ' + n + " left</span>" : '<span class="stock-ok">In stock</span>') : "";
        }
        if (reasonOut) { reasonOut.textContent = r.dataset.reason || ""; reasonOut.hidden = ok || !r.dataset.reason; }
        buy.querySelectorAll("[data-buy-btn]").forEach(function (b) {
          b.disabled = !ok; b.setAttribute("aria-disabled", ok ? "false" : "true");
        });
      });
    });
  }

  // Checkout: show the new-address fields only when "Use a new address" is chosen.
  var checkout = document.querySelector("[data-checkout]");
  if (checkout) {
    var block = checkout.querySelector("[data-new-address]");
    var radios = checkout.querySelectorAll("input[name=saved_address]");
    function syncAddress() {
      var chosen = checkout.querySelector("input[name=saved_address]:checked");
      if (block) block.hidden = radios.length > 0 && chosen && chosen.value !== "new";
    }
    radios.forEach(function (r) { r.addEventListener("change", syncAddress); });
    syncAddress();
  }

  // Order page: poll until the webhook confirms the payment.
  var poll = document.querySelector("[data-poll]");
  if (poll) {
    var tries = 0;
    var timer = setInterval(function () {
      tries += 1;
      fetch(poll.dataset.poll, { headers: { "Accept": "application/json" } })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          if (d.payment_status !== "pending" || d.status !== "placed") { clearInterval(timer); window.location.reload(); }
        })
        .catch(function () {});
      if (tries > 60) clearInterval(timer);
    }, 3000);
  }
})();

// Back office: reload a list when any order changes (delivery updates appear in near real time, B5).
(function () {
  var el = document.querySelector("[data-live]");
  if (!el) return;
  var latest = el.dataset.latest;
  setInterval(function () {
    if (document.hidden) return;
    fetch(el.dataset.live, { headers: { "Accept": "application/json" } }).then(function (r) { return r.json(); }).then(function (d) {
      if (d.latest && latest && d.latest !== latest) window.location.reload();
      latest = latest || d.latest;
    }).catch(function () {});
  }, 15000);
})();



// Print buttons (inline onclick handlers are not allowed by the Content-Security-Policy).
document.addEventListener("click", function (e) {
  if (e.target.closest && e.target.closest("[data-print]")) window.print();
});
