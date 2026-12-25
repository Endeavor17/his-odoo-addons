from lxml import html
from odoo.exceptions import AccessError
from odoo.tests import HttpCase, tagged

from ..controllers.portal import whatsapp_number
from .common import HisAcadCase

FIELDS = ("name", "phone", "whatsapp", "email")
# Un contact invente, jamais un vrai : le depot est public.
CONTACT = {
    "name": "Fictional Contact",
    "phone": "0555 00 00 00",
    "whatsapp": "0555 00 00 01",
    "email": "contact@example.dz",
}


@tagged("post_install", "-at_install")
class TestTeacherContact(HisAcadCase, HttpCase):
    """The contact box of the teacher space, from the settings only (spec 2026-12-25, section 6)."""

    def setUp(self):
        super().setUp()
        self._set(**dict.fromkeys(FIELDS, False))

    def _set(self, **values):
        settings = self.env["res.config.settings"].create(
            {f"his_teacher_contact_{key}": value for key, value in values.items()}
        )
        settings.set_values()

    def _login(self, kind="enseignant", group="base.group_portal"):
        login = f"contact.{kind}.{group}@example.dz"
        user = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Contact Reader",
                    "login": login,
                    "password": "Contact-Box-2027",
                    "group_ids": [(6, 0, self.env.ref(group).ids)],
                }
            )
        )
        if kind:
            self.env["his.person"].sudo().create({"partner_id": user.partner_id.id, "type_personne": kind})
        self.authenticate(login, "Contact-Box-2027")

    def test_nothing_set_nothing_shown(self):
        self._login()
        self.assertNotIn("o_his_contact", self.url_open("/my/teaching").text)

    def test_an_empty_field_shows_nothing(self):
        self._set(email=CONTACT["email"])
        self._login()
        (box,) = html.fromstring(self.url_open("/my/teaching").text).find_class("o_his_contact")
        self.assertEqual([a.get("href") for a in box.iter("a")], [f"mailto:{CONTACT['email']}"])

    def test_phone_in_arabic_digits(self):
        self._set(phone="٠٥٥٥ ٠٠")
        self._login()
        self.assertIn('href="tel:055500"', self.url_open("/my/teaching").text)

    def test_every_page_of_a_teacher(self):
        self._set(**CONTACT)
        self._login()
        for url in ("/my/teaching", "/my/home", "/my/security", "/my/account"):
            page = self.url_open(url).text
            self.assertEqual(page.count("o_his_contact"), 1, url)
            self.assertIn(CONTACT["name"], page)
            self.assertIn('href="tel:0555000000"', page)
            self.assertIn('href="https://wa.me/213555000001"', page)

    def test_not_for_a_student(self):
        self._set(**CONTACT)
        self._login("etudiant")
        # Le pied de page du site mene tout le monde a /my/teaching.
        for url in ("/my/home", "/my/teaching"):
            page = self.url_open(url).text
            self.assertNotIn("o_his_contact", page, url)
            self.assertNotIn("o_his_expect", page, url)

    def test_not_for_an_account_that_is_nobodys(self):
        self._set(**CONTACT)
        self._login(None)
        self.assertNotIn("o_his_contact", self.url_open("/my/teaching").text)

    def test_staff_on_the_teaching_page_only(self):
        self._set(**CONTACT)
        self._login("employe", "base.group_user")
        self.assertNotIn("o_his_contact", self.url_open("/my/home").text)
        self.assertIn("o_his_contact", self.url_open("/my/teaching").text)

    def test_whatsapp_number(self):
        for typed in (
            "0555 00 00 01",
            "555000001",
            "٠٥٥٥٠٠٠٠٠١",
            "+213 555 00 00 01",
            "00213555000001",
            "+213 (0)555-00-00-01",
        ):
            self.assertEqual(whatsapp_number(typed), "213555000001", typed)
        self.assertEqual(whatsapp_number("+33 6 00 00 00 01"), "33600000001")
        for nothing in ("", False, "none"):
            self.assertEqual(whatsapp_number(nothing), "")

    def test_hr_admin_neither_reads_nor_writes_it(self):
        self._set(**CONTACT)
        user = self.env["res.users"].create(
            {
                "name": "HR Admin (contact)",
                "login": "hr.admin.contact",
                "group_ids": [(6, 0, self.env.ref("his_hr_dossier.group_hr_admin").ids)],
            }
        )
        Settings = self.env["res.config.settings"].with_user(user)
        self.assertNotIn("his_teacher_contact_phone", Settings.default_get(["his_teacher_contact_phone"]))
        settings = Settings.create({"his_teacher_contact_phone": "0999"})
        settings.execute()
        with self.assertRaises(AccessError):
            settings.read(["his_teacher_contact_phone"])
        get = self.env["ir.config_parameter"].sudo().get_param
        self.assertEqual(get("his_hr_academic.contact_phone"), CONTACT["phone"])
