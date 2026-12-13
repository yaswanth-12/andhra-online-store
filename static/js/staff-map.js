// Order map (B4.9) and route building (B4.10).
(function () {
  "use strict";
  var el = document.getElementById("map");
  if (!el || typeof L === "undefined") return;
  var map = L.map(el).setView([parseFloat(el.dataset.storeLat), parseFloat(el.dataset.storeLng)], 12);
  storeTiles(map);
  L.marker([parseFloat(el.dataset.storeLat), parseFloat(el.dataset.storeLng)], {
    icon: L.divIcon({ className: "", html: '<div class="stop-icon" style="background:#2B2B2B;width:26px;height:26px">S</div>', iconSize: [26, 26] })
  }).addTo(map).bindTooltip("Central store");
  var cluster = L.markerClusterGroup({ showCoverageOnHover: false });
  map.addLayer(cluster);
  var panel = document.getElementById("order-panel");
  var selected = {};
  var csrf = document.querySelector("#route-form input[name=csrfmiddlewaretoken]").value;

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }

  function icon(o) {
    return L.divIcon({ className: "", iconSize: [22, 22], iconAnchor: [11, 11],
      html: '<div style="width:22px;height:22px;border-radius:50%;background:' + esc(o.colour) + ';border:3px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.5)"></div>' });
  }

  function showPanel(o) {
    var items = o.items.map(function (i) { return "<li>" + esc(i.name) + " " + esc(i.pack) + " &times; " + Number(i.qty) + "</li>"; }).join("");
    panel.innerHTML =
      '<h2 style="font-size:1.1rem">Order ' + esc(o.number) + '</h2>' +
      '<span class="prio ' + esc(o.priority) + '">' + esc(o.priority_label) + "</span> " +
      '<span class="status-pill ' + esc(o.status) + '">' + esc(o.status_label) + "</span>" + (o.needs_review ? ' <span class="flag">Review</span>' : "") +
      "<dl><dt>Ordered</dt><dd>" + esc(o.placed) + "</dd><dt>Due</dt><dd>" + esc(o.due || "-") + "</dd>" +
      "<dt>Customer</dt><dd>" + esc(o.customer) + '<br><a href="tel:' + esc(o.phone) + '">' + esc(o.phone) + "</a></dd>" +
      "<dt>Address</dt><dd>" + esc(o.address) + "</dd><dt>PIN</dt><dd>" + esc(o.pincode) + " " + esc(o.area) + "</dd>" +
      "<dt>Slot</dt><dd>" + esc(o.slot || "Any time") + "</dd><dt>Notes</dt><dd>" + esc(o.notes || "-") + "</dd>" +
      "<dt>Payment</dt><dd>" + esc(o.payment) + "</dd><dt>Weight</dt><dd>" + o.weight_kg + " kg</dd>" +
      "<dt>Staff</dt><dd>" + esc(o.staff || "Not assigned") + "</dd></dl>" +
      "<strong>Items</strong><ul class='small'>" + items + "</ul>" +
      '<div class="row"><a class="btn btn-sm btn-secondary" href="' + esc(o.url) + '">Open full order</a>' +
      '<button type="button" class="btn btn-sm btn-primary" data-select="' + Number(o.id) + '">' + (selected[o.id] ? "Remove from route" : "Add to route") + "</button></div>" +
      '<form method="post" action="' + esc(o.url) + 'action/" class="stack" style="margin-top:.75rem">' +
      '<input type="hidden" name="csrfmiddlewaretoken" value="' + csrf + '"><input type="hidden" name="next" value="/staff/map/">' +
      '<input type="hidden" name="action" value="assign"><label class="small"><strong>Assign staff</strong></label>' +
      '<select name="staff">' + document.getElementById("mst").innerHTML.replace('value="">All', 'value="">None') + "</select>" +
      '<button class="btn btn-sm btn-secondary">Save assignment</button></form>' +
      (o.next && o.next.length ?
        '<form method="post" action="' + esc(o.url) + 'action/" class="stack" style="margin-top:.75rem">' +
        '<input type="hidden" name="csrfmiddlewaretoken" value="' + csrf + '"><input type="hidden" name="next" value="/staff/map/">' +
        '<input type="hidden" name="action" value="status"><label class="small" for="pst"><strong>Change status</strong></label>' +
        '<select id="pst" name="status">' + o.next.map(function (n) { return '<option value="' + esc(n.value) + '">' + esc(n.label) + "</option>"; }).join("") + "</select>" +
        '<input type="text" name="reason" placeholder="Reason (required for Failed)" aria-label="Reason">' +
        '<button class="btn btn-sm btn-primary">Update status</button></form>' : "");
    var s = panel.querySelector("select[name=staff]");
    if (s && o.staff_id) s.value = String(o.staff_id);
    panel.querySelector("[data-select]").addEventListener("click", function () {
      if (selected[o.id]) delete selected[o.id]; else selected[o.id] = o.number;
      document.querySelector("input[name=method][value=selection]").checked = true;
      syncSelection(); showPanel(o);
    });
  }

  function syncSelection() {
    var box = document.getElementById("sel-inputs");
    box.innerHTML = "";
    Object.keys(selected).forEach(function (id) {
      var i = document.createElement("input"); i.type = "hidden"; i.name = "orders"; i.value = id; box.appendChild(i);
    });
    document.getElementById("sel-count").textContent = Object.keys(selected).length;
  }

  function load() {
    var params = new URLSearchParams(new FormData(document.getElementById("map-filters")));
    fetch(el.dataset.src + "?" + params.toString()).then(function (r) { return r.json(); }).then(function (d) {
      cluster.clearLayers();
      var bounds = [];
      d.orders.forEach(function (o) {
        var m = L.marker([o.lat, o.lng], { icon: icon(o), title: o.number });
        if (o.staff) m.bindTooltip(o.staff, { permanent: true, direction: "top", offset: [0, -10], className: "pin-label" });
        m.on("click", function () { showPanel(o); });
        cluster.addLayer(m);
        bounds.push([o.lat, o.lng]);
      });
      document.getElementById("map-count").textContent = d.orders.length + " order(s) on map" + (d.unlocated.length ? ", " + d.unlocated.length + " without a location" : "");
      if (bounds.length) map.fitBounds(bounds, { padding: [40, 40], maxZoom: 15 });
    });
  }
  document.getElementById("map-filters").addEventListener("submit", function (e) { e.preventDefault(); load(); });
  load();
  setInterval(function () { if (!document.hidden && !drawing) load(); }, 60000);  // priorities re-evaluate on refresh

  // Simple polygon drawing for "draw an area".
  var drawing = false, pts = [], poly = null, btn = document.getElementById("draw-btn");
  btn.addEventListener("click", function () {
    if (!drawing) {
      drawing = true; pts = []; if (poly) map.removeLayer(poly);
      btn.textContent = "Finish area"; document.querySelector("input[name=method][value=area]").checked = true;
      el.style.cursor = "crosshair";
    } else {
      drawing = false; btn.textContent = "Redraw"; el.style.cursor = "";
      document.getElementById("polygon").value = JSON.stringify(pts);
      document.getElementById("draw-help").textContent = pts.length >= 3 ? "Area with " + pts.length + " points ready." : "Draw at least three points.";
    }
  });
  map.on("click", function (e) {
    if (!drawing) return;
    pts.push([e.latlng.lat, e.latlng.lng]);
    if (poly) map.removeLayer(poly);
    poly = L.polygon(pts, { color: "#7A1F1F" }).addTo(map);
  });
})();
