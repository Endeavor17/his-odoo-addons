import re
import time
from importlib.util import module_from_spec, spec_from_file_location
from unittest.mock import patch

from odoo.tests import HttpCase, tagged
from odoo.tools import file_path

from .common import HisAcadCase

GIVEN = "Donne-Par-HIS-1"
CHOSEN = "Choisi-Par-Moi-1"
LOGIN = "premier@example.dz"


@tagged("post_install", "-at_install")
class TestFirstPassword(HisAcadCase, HttpCase):
    """The password HIS hands over: the teacher is asked for their own before anything else."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["ir.config_parameter"].sudo().set_param("auth_password_policy.minlength", 12)
        cls.user = cls._account("Premier Mot", LOGIN, "enseignant")

    @classmethod
    def _account(cls, name, login, kind):
        person = cls.env["his.person"].sudo().create({"name": name, "type_personne": kind, "email": login})
        return (
            cls.env["res.users"]
            .sudo()
            .with_context(no_reset_password=True)
            .create(
                {
                    "login": login,
                    "password": GIVEN,
                    "partner_id": person.partner_id.id,
                    "group_ids": [(6, 0, cls.env.ref("base.group_portal").ids)],
                }
            )
        )

    def _csrf(self, page):
        return re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)

    def _sign_in(self, login=LOGIN, password=GIVEN, link="/web/login", **fields):
        data = {"login": login, "password": password, "csrf_token": self._csrf(self.url_open(link).text), **fields}
        return self.url_open("/web/login", data=data, allow_redirects=False).headers.get("Location", "")

    def _choose(self, new1=CHOSEN, new2=None, **fields):
        data = {"csrf_token": self._csrf(self.url_open("/my/password").text), "new1": new1}
        data.update(new2=new1 if new2 is None else new2, **fields)
        return self.url_open("/my/password", data=data, allow_redirects=False)

    def _temporary(self):
        self.user.invalidate_recordset()
        return self.user.his_password_temporary

    # --- the note on the account
    def test_given_by_his_is_temporary(self):
        self.assertTrue(self.user.his_password_temporary)
        self.user.with_user(self.user).sudo()._change_password(CHOSEN)
        self.assertFalse(self._temporary(), "chosen by the teacher")
        self.user._change_password(GIVEN)
        self.assertTrue(self._temporary(), "reset by HIS: asked again")

    def test_forgotten_password_link_is_the_teachers_own_choice(self):
        self.user.with_user(self.env.ref("base.public_user")).sudo().write({"password": CHOSEN})
        self.assertFalse(self._temporary())

    def test_upgrade_marks_only_teachers_who_never_logged_in(self):
        seen = self._account("Deja Venu", "venu@example.dz", "enseignant")
        student = self._account("Un Etudiant", "etudiant@example.dz", "etudiant")
        self.env["res.users.log"].with_user(seen).sudo().create({})
        users = self.user | seen | student
        users.his_password_temporary = False
        self.env.flush_all()
        spec = spec_from_file_location(
            "first_password", file_path("his_hr_academic/migrations/19.0.1.14.0/post-migrate.py")
        )
        script = module_from_spec(spec)
        spec.loader.exec_module(script)
        script.migrate(self.env.cr, "19.0.1.13.2")
        users.invalidate_recordset()
        self.assertEqual(users.filtered("his_password_temporary"), self.user)

    # --- the page
    def test_first_login_asks_for_a_password_before_anything_else(self):
        location = self._sign_in()
        self.assertIn("/my/password?redirect=", location)
        page = self.url_open(location).text
        self.assertIn('name="new1"', page)
        self.assertIn('name="new2"', page)
        self.assertNotIn('name="old"', page, "typed a moment ago at login")
        self.assertIn("12", page)
        self.assertIn("later=1", page)

    def test_chosen_then_never_asked_again(self):
        self._sign_in()
        response = self._choose()
        self.assertTrue(response.headers["Location"].endswith("/my/teaching?message=password"), response.headers)
        self.assertIn("Your password is changed", self.url_open("/my/teaching?message=password").text)
        self.assertFalse(self._temporary())
        self.assertTrue(self.url_open("/my/password").url.endswith("/my/teaching"), "the page is closed")
        self.url_open("/web/session/logout")
        self.assertIn('name="password"', self.url_open("/web/login").text)
        self.assertNotIn("/my", self._sign_in(password=GIVEN), "the temporary password is dead")
        self.assertTrue(self._sign_in(password=CHOSEN).endswith("/my/teaching"))

    def test_later_goes_on_and_asks_at_the_next_login(self):
        self._sign_in()
        response = self.url_open("/my/password?later=1&redirect=/my/teaching", allow_redirects=False)
        self.assertTrue(response.headers["Location"].endswith("/my/teaching"))
        again = self.url_open(f"/web/login?login={LOGIN}", allow_redirects=False)
        self.assertTrue(again.headers["Location"].endswith("/my/teaching"), "not twice in the same visit")
        self.assertTrue(self._temporary())
        self.url_open("/web/session/logout")
        self.assertIn("/my/password", self._sign_in())

    def test_link_tapped_again_before_choosing_shows_the_page(self):
        self._sign_in()
        again = self.url_open(f"/web/login?login={LOGIN}&redirect=/my/security", allow_redirects=False)
        self.assertIn("/my/password?redirect=", again.headers["Location"])

    def test_goes_where_the_teacher_was_going(self):
        location = self._sign_in(redirect="/my/teaching/renewal/7?x=1")
        page = self.url_open(location).text
        target = re.search(r'name="redirect" value="([^"]+)"', page).group(1)
        self.assertEqual(target, "/my/teaching/renewal/7?x=1")
        self.assertTrue(self._choose(redirect=target).headers["Location"].endswith("/my/teaching/renewal/7?x=1"))

    def test_the_security_page_and_other_sites_are_no_destination(self):
        self._sign_in()
        for target, end in (
            ("/my/security", "/my/teaching"),
            ("/my/password", "/my/teaching"),
            ("https://evil.example/my", "/my"),
            ("//evil.example/x", "/x"),
        ):
            response = self.url_open(f"/my/password?later=1&redirect={target}", allow_redirects=False)
            self.assertTrue(response.headers["Location"].endswith(end), (target, response.headers["Location"]))
            self.assertNotIn("evil", response.headers["Location"])

    def test_refusals_change_nothing(self):
        self._sign_in()
        for new1, new2, words in (
            ("", "", "Type your new password twice"),
            (CHOSEN, CHOSEN + "x", "The two passwords are different"),
            ("court", "court", "at least 12 characters"),
            (GIVEN, GIVEN, "different from the temporary one"),
        ):
            response = self._choose(new1, new2)
            self.assertEqual(response.status_code, 200, words)
            self.assertIn(words, response.text)
            if new1:
                self.assertNotIn(new1, response.text, "a password is never written back in the page")
        self.assertTrue(self._temporary())

    def test_long_after_the_login_the_temporary_password_is_asked(self):
        self._sign_in()
        later = time.time() + 3600
        with patch("odoo.addons.his_hr_academic.controllers.portal.time", return_value=later):
            self.assertIn('name="old"', self.url_open("/my/password").text)
            response = self._choose(old="Pas-Le-Bon-Mot")
            self.assertEqual(response.status_code, 200)
            self.assertIn("The temporary password is not right", response.text)
            self.assertTrue(self._temporary())
            self.assertIn("/my/teaching", self._choose(old=GIVEN).headers["Location"])
        self.assertFalse(self._temporary())

    def test_time_ran_out_while_the_page_was_open(self):
        self._sign_in()
        csrf = self._csrf(self.url_open("/my/password").text)
        with patch("odoo.addons.his_hr_academic.controllers.portal.time", return_value=time.time() + 3600):
            page = self.url_open("/my/password", data={"csrf_token": csrf, "new1": CHOSEN, "new2": CHOSEN}).text
        self.assertIn("Type the temporary password too", page)
        self.assertIn('name="old"', page)

    def test_second_password_after_back_is_not_dropped_in_silence(self):
        self._sign_in()
        csrf = self._csrf(self.url_open("/my/password").text)
        self._choose()
        for typed, message in ((CHOSEN, "password"), ("Un-Autre-Mot-2", "password_kept")):
            data = {"csrf_token": csrf, "new1": typed, "new2": typed}
            response = self.url_open("/my/password", data=data, allow_redirects=False)
            self.assertTrue(response.headers["Location"].endswith(f"/my/teaching?message={message}"), message)
        page = self.url_open("/my/teaching?message=password_kept").text
        self.assertIn("The last one you typed was not saved", page)

    def test_password_pasted_with_a_space(self):
        self.assertIn("/my/password", self._sign_in(password=f" {GIVEN} "))

    def test_only_teachers(self):
        self._account("Un Etudiant", "etudiant@example.dz", "etudiant")
        self.assertTrue(self._sign_in("etudiant@example.dz").endswith("/my"))
        response = self.url_open("/my/password", allow_redirects=False)
        self.assertTrue(response.headers["Location"].endswith("/my"), response.headers["Location"])
        self.url_open("/web/session/logout")
        response = self.url_open("/my/password", allow_redirects=False)
        self.assertIn("/web/login", response.headers["Location"])

    def test_page_in_arabic(self):
        self.env["res.lang"]._activate_lang("ar_001")
        self.env.ref("base.module_his_hr_academic")._update_translations(["ar_001"])
        if "website" in self.env:
            self.env["website"].get_current_website().language_ids |= self.env.ref("base.lang_ar")
        self.user.lang = "ar_001"
        self._sign_in()
        page = self.url_open("/my/password").text
        self.assertIn("اختاروا كلمة المرور", page)
        self.assertIn("12 رمزاً على الأقل.", page)
