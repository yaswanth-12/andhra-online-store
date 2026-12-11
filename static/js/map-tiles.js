// Adds the configured background tiles to a Leaflet map (provider chosen in back-office Settings).
(function () {
  "use strict";
  window.storeTiles = function (map) {
    var el = document.getElementById("map-tiles");
    var cfg = el ? JSON.parse(el.textContent) : {
      url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
      attribution: "&copy; OpenStreetMap contributors", maxZoom: 19
    };
    if (cfg.warning && window.console) console.warn(cfg.warning);
    return L.tileLayer(cfg.url, {
      maxZoom: cfg.maxZoom,
      attribution: cfg.attribution,
      // Tile servers (OpenStreetMap in particular) require a Referer; send our origin only.
      referrerPolicy: "strict-origin-when-cross-origin"
    }).addTo(map);
  };
})();
