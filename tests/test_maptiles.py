from django.core.cache import cache
from django.test import TestCase, override_settings

from core.maptiles import tile_config
from core.models import SiteSettings


class MapTilesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.site = SiteSettings.get()

    def test_default_is_openstreetmap_with_attribution(self):
        cfg = tile_config(self.site)
        self.assertIn("tile.openstreetmap.org", cfg["url"])
        self.assertIn("OpenStreetMap", cfg["attribution"])
        self.assertEqual(cfg["warning"], "")

    @override_settings(MAP_TILES_API_KEY="")
    def test_keyed_provider_without_key_falls_back(self):
        self.site.map_tiles = "carto_voyager"
        cfg = tile_config(self.site)
        self.assertIn("openstreetmap", cfg["url"])
        self.assertTrue(cfg["warning"])

    @override_settings(MAP_TILES_API_KEY="abc123")
    def test_keyed_provider_gets_key(self):
        self.site.map_tiles = "carto_voyager"
        cfg = tile_config(self.site)
        self.assertIn("cartocdn.com", cfg["url"])
        self.assertIn("key=abc123", cfg["url"])
        self.assertIn("CARTO", cfg["attribution"])

    @override_settings(MAP_TILES_API_KEY="k9")
    def test_custom_url(self):
        self.site.map_tiles = "custom"
        self.site.map_tiles_url = "https://tiles.example.com/{z}/{x}/{y}.png?api_key={key}"
        self.site.map_tiles_attribution = "&copy; Example"
        cfg = tile_config(self.site)
        self.assertEqual(cfg["url"], "https://tiles.example.com/{z}/{x}/{y}.png?api_key=k9")
        self.assertEqual(cfg["attribution"], "&copy; Example")

    def test_pages_send_origin_referrer_policy(self):
        r = self.client.get("/")
        self.assertEqual(r["Referrer-Policy"], "strict-origin-when-cross-origin")
