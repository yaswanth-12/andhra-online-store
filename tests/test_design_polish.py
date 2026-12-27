"""Checks for the design rules that can be tested without a browser."""
import re
from pathlib import Path

from django.test import TestCase

from .factories import make_world

CSS = Path(__file__).resolve().parent.parent / "static" / "css"


class DesignPolish(TestCase):
    def test_product_cards_show_a_short_preview(self):
        w = make_world()
        w["product"].short_description = "Crisp rice crackers with curry leaves."
        w["product"].save()
        self.assertContains(self.client.get("/shop/"), 'class="preview"')

    def test_stylesheets_use_one_set_of_greys_and_no_tiny_text(self):
        for name in ("site.css", "admin-brand.css"):
            css = (CSS / name).read_text()
            # Plain neutral greys such as #eee, #aaa, #555 are not part of the palette.
            self.assertFalse(re.findall(r"#([0-9a-e])\1\1(?![0-9a-f])", css, re.I), name)
            sizes = [float(x) for x in re.findall(r"font-size: ?(\.\d+)rem", css)]
            self.assertTrue(all(s >= .8125 for s in sizes), (name, [s for s in sizes if s < .8125]))

    def test_box_shadows_are_not_black(self):
        for name in ("site.css", "admin-brand.css"):
            for decl in re.findall(r"box-shadow:[^;}]*", (CSS / name).read_text()):
                self.assertNotRegex(decl, r"rgba\(0, ?0, ?0")
