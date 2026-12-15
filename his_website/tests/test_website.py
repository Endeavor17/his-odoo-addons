from odoo.tests import HttpCase, tagged

# Contenus fictifs du theme par defaut d'Odoo : aucun ne doit rester visible.
PLACEHOLDERS = (
    "555-555-5556",
    "yourcompany.example.com",
    "passionate people",
    "Company name",
    "Fake Buena Vista",
    "free website",
)


@tagged("post_install", "-at_install")
class TestHisWebsite(HttpCase):
    def _get(self, url):
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200, url)
        return response.text

    def test_pages_show_his_and_no_placeholder(self):
        for url in ("/", "/contactus", "/contactus-thank-you", "/jobs"):
            html = self._get(url)
            for placeholder in PLACEHOLDERS:
                self.assertNotIn(placeholder, html, f"{url} shows {placeholder!r}")
            self.assertIn("+213 23 87 74 10", html, url)
            self.assertIn("https://www.his.edu.dz", html, url)
            self.assertIn('href="/my/teaching"', html, url)
        home = self._get("/")
        self.assertIn("his-web-hero", home)
        self.assertIn("1951", home)
        self.assertIn("Route 114 Bordj El-Bahri", self._get("/contactus"))

    def test_arabic_home_is_right_to_left_and_translated(self):
        arabic = self.env["res.lang"]._activate_lang("ar_001")
        self.env.ref("website.default_website").language_ids |= arabic
        self.env["ir.module.module"]._load_module_terms(["his_website"], ["ar_001"], overwrite=True)
        html = self._get(f"/{arabic.url_code}/")
        self.assertIn('dir="rtl"', html)
        self.assertIn("التدريس في HIS", html)
        self.assertNotIn("Teach at HIS", html)
        for url in ("/jobs", "/contactus"):
            html = self._get(f"/{arabic.url_code}{url}")
            self.assertIn("الجزائر", html, url)
            self.assertNotIn("a private multidisciplinary university", html, url)

    def test_style_bundles_compile(self):
        # La palette entre dans web._assets_primary_variables : une erreur SCSS casserait aussi
        # le back-office et la caisse, pas seulement le site.
        for bundle in ("web.assets_frontend", "web.assets_backend"):
            asset = self.env["ir.qweb"]._get_asset_bundle(bundle, js=False)
            asset.css()
            self.assertEqual(asset.css_errors, [], bundle)
