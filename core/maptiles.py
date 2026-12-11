"""Map background tile providers (SRS B4.9-B4.11, open item 8).

Every provider requires its attribution to stay visible on the map. OpenStreetMap's own
servers also require a Referer header (see SECURE_REFERRER_POLICY) and allow light use only.
"""
from django.conf import settings

OSM = "&copy; <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a> contributors"

PROVIDERS = {
    "osm": {
        "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "attribution": OSM,
        "max_zoom": 19,
    },
    "carto_voyager": {
        "url": "https://basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png?key={key}",
        "attribution": OSM + " &copy; <a href=\"https://carto.com/attributions\">CARTO</a>",
        "max_zoom": 20, "needs_key": True,
    },
    "carto_light": {
        "url": "https://basemaps.cartocdn.com/rastertiles/light_all/{z}/{x}/{y}{r}.png?key={key}",
        "attribution": OSM + " &copy; <a href=\"https://carto.com/attributions\">CARTO</a>",
        "max_zoom": 20, "needs_key": True,
    },
    "maptiler_streets": {
        "url": "https://api.maptiler.com/maps/streets-v2/256/{z}/{x}/{y}.png?key={key}",
        "attribution": "<a href=\"https://www.maptiler.com/copyright/\">&copy; MapTiler</a> " + OSM,
        "max_zoom": 20, "needs_key": True,
    },
    "esri_street": {
        "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
        "attribution": "Tiles &copy; Esri &mdash; Source: Esri, HERE, Garmin, USGS, NGA, EPA, USDA, NPS",
        "max_zoom": 19,
    },
}


def tile_config(site):
    """The tile layer the browser should use, as a small JSON-safe dict."""
    key = settings.MAP_TILES_API_KEY
    choice = site.map_tiles
    warning = ""
    if choice == "custom":
        p = {"url": site.map_tiles_url, "attribution": site.map_tiles_attribution or OSM, "max_zoom": 19,
             "needs_key": "{key}" in site.map_tiles_url}
        if not site.map_tiles_url:
            p, warning = PROVIDERS["osm"], "No custom tile URL is set, so OpenStreetMap is shown."
    else:
        p = PROVIDERS.get(choice, PROVIDERS["osm"])
    if p.get("needs_key") and not key:
        warning = "The chosen map background needs MAP_TILES_API_KEY, so OpenStreetMap is shown until it is set."
        p = PROVIDERS["osm"]
    return {
        "url": p["url"].replace("{key}", key),
        "attribution": p["attribution"],
        "maxZoom": p["max_zoom"],
        "warning": warning,
    }
