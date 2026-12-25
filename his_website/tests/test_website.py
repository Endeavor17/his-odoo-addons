from odoo.exceptions import AccessError, UserError
from odoo.http import Request
from odoo.tests import HttpCase, new_test_user, tagged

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

    def _portal_user(self):
        return new_test_user(self.env, "his_portal_teacher", groups="base.group_portal")

    def test_account_home_has_no_invoice_tiles(self):
        self._portal_user()
        for login in ("his_portal_teacher", "admin"):
            self.authenticate(login, login)
            html = self._get("/my/home")
            self.assertNotIn("/my/invoices", html, login)
            self.assertNotIn("invoice_count", html, login)

    def test_portal_account_cannot_log_out_all_devices_nor_delete_itself(self):
        teacher = self._portal_user()
        self.authenticate("his_portal_teacher", "his_portal_teacher")
        html = self._get("/my/security")
        self.assertIn("Change Password", html)
        self.assertNotIn("portal_revoke_all_sessions_popup", html)
        self.assertNotIn("portal_deactivate_account", html)
        # la page cachee ne suffit pas : la route et la methode refusent aussi
        response = self.url_open(
            "/my/deactivate_account",
            data={
                "validation": teacher.login,
                "password": "his_portal_teacher",
                "csrf_token": Request.csrf_token(self),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(teacher.active)
        with self.assertRaises(UserError):
            teacher.sudo()._deactivate_portal_user()
        with self.assertRaises(AccessError):
            teacher.with_user(teacher).action_revoke_all_devices()

    def test_portal_account_gets_no_two_factor_nor_passkey(self):
        # HIS tient la securite des comptes enseignants : un telephone perdu ne doit pas fermer l'espace.
        teacher = self._portal_user()
        self.authenticate("his_portal_teacher", "his_portal_teacher")
        html = self._get("/my/security")
        self.assertIn("Change Password", html)
        for marker in ("totp_wizard_view", "auth_totp_portal_enable", "portal_passkey_management"):
            self.assertNotIn(marker, html)
        with self.assertRaises(AccessError):
            teacher.with_user(teacher)._totp_try_setting("AAAA", "000000")
        self.assertFalse(teacher.totp_enabled)
        key = self.env["auth.passkey.key.create"].with_user(teacher).sudo().create({"name": "phone"})
        with self.assertRaises(AccessError):
            key.make_key(registration={"id": "x"})

    def test_staff_keep_two_factor_and_passkey(self):
        self.authenticate("admin", "admin")
        html = self._get("/my/security")
        self.assertIn("auth_totp_portal_enable", html)
        self.assertIn("portal_passkey_management", html)

    def test_login_forgives_capitals_and_spaces(self):
        # Un telephone met une majuscule au debut, un copier-coller laisse une espace.
        user = new_test_user(self.env, "teacher_one@example.dz", groups="base.group_portal")
        new_test_user(self.env, "teacherXone@example.dz", groups="base.group_portal")
        for typed in ("teacher_one@example.dz", "Teacher_one@example.dz", " TEACHER_ONE@EXAMPLE.DZ "):
            self.assertEqual(self.env["res.users"].search(self.env["res.users"]._get_login_domain(typed)), user, typed)
        self.assertFalse(self.env["res.users"].search(self.env["res.users"]._get_login_domain("%@example.dz")))

    def test_staff_keep_log_out_all_devices(self):
        self.authenticate("admin", "admin")
        self.assertIn("portal_revoke_all_sessions_popup", self._get("/my/security"))
