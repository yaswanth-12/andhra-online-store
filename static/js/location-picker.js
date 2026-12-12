// "Use my current location" for address forms: browser location (with permission), a draggable
// pin, and the area, city and PIN code filled in from the pin. Typing the address still works
// without any of this, and the pin is optional.
(function () {
  "use strict";
  document.querySelectorAll("[data-locate]").forEach(function (box) {
    var form = box.closest("form");
    if (!form || !window.L) return;
    var latIn = form.querySelector("[name=latitude]"), lngIn = form.querySelector("[name=longitude]");
    var status = box.querySelector("[data-locate-status]"), panel = box.querySelector("[data-locate-panel]");
    var coords = box.querySelector("[data-locate-coords]"), meBtn = box.querySelector("[data-locate-me]");
    var map = null, marker = null, timer = null;

    function say(msg, kind) { status.textContent = msg; status.className = "small locate-status" + (kind ? " is-" + kind : " muted"); }

    function setField(name, value) {
      var el = form.querySelector("[name=" + name + "]");
      if (!el || !value) return;
      // Fill empty fields, and fields we filled earlier; never overwrite what the customer typed.
      if (el.value && el.dataset.autofilled !== "1") return;
      if (el.tagName === "SELECT" && ![].some.call(el.options, function (o) { return o.value === value; })) return;
      el.value = value; el.dataset.autofilled = "1";
      el.dispatchEvent(new Event("input", { bubbles: true })); el.dispatchEvent(new Event("change", { bubbles: true }));
    }
    form.addEventListener("input", function (e) { if (e.isTrusted && e.target.dataset) delete e.target.dataset.autofilled; });

    // Map mode: the area, city, state and PIN code show as one line; "Edit" opens the fields.
    var summary = form.querySelector("[data-map-summary-text]"), filled = form.querySelector("[data-map-filled]");
    function val(n) { var el = form.querySelector("[name=" + n + "]"); return el ? el.value.trim() : ""; }
    function updateSummary() {
      if (!summary) return;
      var parts = [val("line2"), val("city"), [val("state"), val("pincode")].filter(Boolean).join(" ")].filter(Boolean);
      summary.textContent = parts.length && val("pincode") ? parts.join(", ") : "Share your location or drop the pin to fill these in.";
    }
    if (summary) {
      ["line2", "city", "state", "pincode"].forEach(function (n) {
        var el = form.querySelector("[name=" + n + "]");
        if (el) { el.addEventListener("input", updateSummary); el.addEventListener("change", updateSummary); }
      });
      var edit = form.querySelector("[data-map-edit]");
      if (edit && filled) edit.addEventListener("click", function () {
        var open = filled.classList.toggle("editing");
        edit.textContent = open ? "Done" : "Edit";
        if (open) { var f = filled.querySelector("input, select"); if (f) f.focus(); }
      });
      updateSummary();
    }

    function lookup(lat, lng) {
      clearTimeout(timer);
      timer = setTimeout(function () {
        fetch(box.dataset.reverseUrl + "?lat=" + lat + "&lng=" + lng, { headers: { "Accept": "application/json" } })
          .then(function (r) { return r.json(); })
          .then(function (d) {
            if (d.error) { say(d.error, "warn"); return; }
            setField("line2", d.line2); setField("city", d.city); setField("state", d.state); setField("pincode", d.pincode);
            updateSummary();
            if (!d.pincode) { say("Pin saved. We could not work out the PIN code here, so please type it below.", "warn"); if (filled) filled.classList.add("editing"); }
            else if (d.serviceable) say("Pin saved. We deliver to PIN code " + d.pincode + ". Add your house or flat number below.", "ok");
            else say("Pin saved. PIN code " + d.pincode + " is not taking orders yet (" + d.pin_status + ").", "warn");
          })
          .catch(function () { say("Pin saved. Please type the rest of your address below."); });
      }, 350);
    }

    // confirmed = false shows the map without saving a pin, until the customer moves it.
    function place(lat, lng, zoom, confirmed) {
      lat = +(+lat).toFixed(6); lng = +(+lng).toFixed(6);
      if (confirmed !== false) {
        latIn.value = lat; lngIn.value = lng;
        coords.textContent = "Pin at " + lat.toFixed(5) + ", " + lng.toFixed(5) + ". Drag it to your exact building.";
      } else {
        coords.textContent = "No pin saved yet. Drag the pin or tap the map.";
      }
      if (!map) {
        panel.hidden = false;
        map = L.map(box.querySelector("[data-locate-canvas]"), { scrollWheelZoom: false }).setView([lat, lng], zoom || 17);
        if (window.storeTiles) window.storeTiles(map);
        marker = L.marker([lat, lng], { draggable: true, autoPan: true, title: "Your delivery location" }).addTo(map);
        marker.on("dragend", function () { var p = marker.getLatLng(); place(p.lat, p.lng); });
        map.on("click", function (e) { marker.setLatLng(e.latlng); place(e.latlng.lat, e.latlng.lng); });
      } else {
        panel.hidden = false; marker.setLatLng([lat, lng]);
        if (zoom) map.setView([lat, lng], zoom);
        map.invalidateSize();
      }
      if (confirmed !== false) lookup(lat, lng);
    }

    function openMapOnly(msg) {
      var lat = parseFloat(latIn.value) || parseFloat(box.dataset.defaultLat), lng = parseFloat(lngIn.value) || parseFloat(box.dataset.defaultLng);
      place(lat, lng, latIn.value ? 17 : 12, !!latIn.value);
      say(msg || "Drag the pin, or tap the map, to mark your building.", msg ? "warn" : "");
    }

    meBtn.addEventListener("click", function () {
      if (!("geolocation" in navigator) || !window.isSecureContext) {
        openMapOnly("This browser cannot share your location here. Drag the pin to your building, or type your address below.");
        return;
      }
      meBtn.disabled = true; say("Finding you... allow location access if your browser asks.");
      navigator.geolocation.getCurrentPosition(function (pos) {
        meBtn.disabled = false;
        meBtn.lastChild.textContent = " Find my location again";
        place(pos.coords.latitude, pos.coords.longitude, 17);
        if (pos.coords.accuracy > 150) say("Location found, but only to about " + Math.round(pos.coords.accuracy) + " m. Drag the pin to your building.", "warn");
      }, function (err) {
        meBtn.disabled = false;
        openMapOnly(err.code === 1
          ? "Location access is off. You can drag the pin to your building, or just type your address below."
          : "We could not get your location. Drag the pin to your building, or type your address below.");
      }, { enableHighAccuracy: true, timeout: 12000, maximumAge: 60000 });
    });
    box.querySelector("[data-locate-map]").addEventListener("click", function () { openMapOnly(); });
    box.querySelector("[data-locate-clear]").addEventListener("click", function () {
      latIn.value = ""; lngIn.value = ""; panel.hidden = true;
      say("Pin removed. We will use the typed address.");
    });
    // Editing a saved address that already has a pin: show it.
    if (latIn.value && lngIn.value) { place(latIn.value, lngIn.value, 17); say("This address has a map pin. Drag it if it is not right.", ""); }
  });
})();

// Checkout: the customer chooses "Type my full address" or "Use my current location".
(function () {
  "use strict";
  document.querySelectorAll("[data-address-mode]").forEach(function (wrap) {
    var form = wrap.closest("form");
    var radios = wrap.querySelectorAll("input[name=address_mode]");
    function apply(start) {
      var chosen = wrap.querySelector("input[name=address_mode]:checked");
      var mode = chosen ? chosen.value : "type";
      wrap.dataset.addressMode = mode;
      var lat = form.querySelector("[name=latitude]"), lng = form.querySelector("[name=longitude]");
      if (mode === "type") {
        // A typed address is delivered by its text, so forget any pin.
        if (lat) lat.value = ""; if (lng) lng.value = "";
      } else if (!start && lat && !lat.value) {
        var me = wrap.querySelector("[data-locate-me]");
        if (me) me.click();
      }
    }
    radios.forEach(function (r) { r.addEventListener("change", function () { apply(false); }); });
    apply(true);
  });
})();
