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

    def _job_page(self, **vals):
        job = self.env["hr.job"].create(
            {"name": "Job page test", "website_published": True, "address_id": False, **vals}
        )
        self.assertNotIn("Remote", self._get("/jobs"))
        html = self._get(job.website_url)
        self.assertNotIn("Remote", html)
        self.assertNotIn("TELECOMMUTE", html)
        self.assertIn("Bordj El Kiffan, Algiers", html)
        apply_page = self._get(f"/jobs/apply/{job.id}")
        self.assertNotIn("Remote", apply_page)
        self.assertIn("Bordj El Kiffan, Algiers", apply_page)
        return html

    def test_job_without_text_shows_its_summary_and_one_apply(self):
        html = self._job_page(description="<p>Summary of the job</p>", website_description=False)
        self.assertIn("Summary of the job", html)
        self.assertEqual(html.count('href="/jobs/apply/'), 1)
        self.assertEqual(html.count("<h1"), 1)

    def test_job_with_text_keeps_the_bottom_apply(self):
        html = self._job_page(description="<p>Summary</p>", website_description="<p>The whole text</p>")
        self.assertIn("The whole text", html)
        self.assertEqual(html.count('href="/jobs/apply/'), 2)

    def test_portal_pages_have_one_title_band(self):
        self.authenticate("admin", "admin")
        for url in ("/my", "/my/account", "/my/security"):
            html = self._get(url)
            self.assertEqual(html.count('class="his-web-band"'), 1, url)
            self.assertEqual(html.count("<h1"), 1, url)

    def test_public_page_on_the_portal_layout_has_no_account_band(self):
        view = self.env["ir.ui.view"].create(
            {
                "name": "Public portal page",
                "type": "qweb",
                "key": "his_website.test_public_portal",
                "arch": '<t t-name="his_website.test_public_portal"><t t-call="portal.portal_layout"><p>Public</p></t></t>',
            }
        )
        self.env["website.page"].create({"url": "/his-test-public", "view_id": view.id, "is_published": True})
        html = self._get("/his-test-public")
        self.assertIn("<p>Public</p>", html)
        self.assertNotIn('class="his-web-band"', html)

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
