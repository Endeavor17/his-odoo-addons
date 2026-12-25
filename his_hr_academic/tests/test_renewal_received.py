from datetime import date
from unittest.mock import patch

from odoo.addons.mail.models.mail_template import MailTemplate
from odoo.exceptions import ConcurrencyError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin
from .test_renewal import RenewalMixin, profile, wishes
from .test_renewal_sheet import TAB

TODAY = date(2027, 6, 1)
LOGGER = "odoo.addons.his_hr_academic.models.his_acad_renewal"


@tagged("post_install", "-at_install")
class TestRenewalReceived(RenewalMixin, ContractMixin, InterviewMixin, HisAcadCase):
    """The mail that confirms an answer (spec 2026-12-25, section 7)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._renewal_setup()
        cls.env.company.email = "office@example.dz"
        cls.next_semester.his_acad_renewal_tab = TAB
        cls.person = cls._person(cls, "Recu Enseignant")
        cls.person.email = "recu@example.dz"
        cls.teacher = (
            cls.env["res.users"]
            .sudo()
            .with_context(no_reset_password=True)
            .create(
                {
                    "login": "recu@example.dz",
                    "partner_id": cls.person.partner_id.id,
                    "group_ids": [(6, 0, cls.env.ref("base.group_portal").ids)],
                }
            )
        )
        cls.renewal = (
            cls.env["his.acad.renewal"]
            .sudo()
            .create(
                {"person_id": cls.person.id, "semester_id": cls.semester.id, "next_semester_id": cls.next_semester.id}
            )
        )
        cls.template = cls.env.ref("his_hr_academic.mail_template_acad_renewal_received", raise_if_not_found=False)

    def _answer(self, user=None, **kw):
        values = {**profile(self.env), "continue_wish": "no", **kw}
        renewal = self.renewal.with_user(user or self.teacher).sudo()
        self.assertEqual(renewal._his_portal_answer(values, today=TODAY), [])

    def _yes(self, module):
        return {
            "continue_wish": "yes",
            "wishes": wishes(module),
            "weekly_hours": 4,
            "faculty_id": self.mod_a.faculty_id.id,
        }

    def _mails(self):
        domain = [("model", "=", "his.acad.renewal"), ("res_id", "=", self.renewal.id)]
        return self.env["mail.mail"].sudo().search(domain, order="id")

    def _rows(self):
        return self.env["his.acad.sheet.row"].sudo().search_count([("renewal_id", "=", self.renewal.id)])

    def test_first_answer_is_confirmed_through_the_queue(self):
        cron = self.env.ref("mail.ir_cron_mail_scheduler_action").sudo()
        triggers = self.env["ir.cron.trigger"].sudo().search_count([("cron_id", "=", cron.id)])
        self._answer()
        mail = self._mails()
        self.assertEqual(len(mail), 1)
        self.assertEqual((mail.state, mail.email_to), ("outgoing", "recu@example.dz"))
        self.assertIn("office@example.dz", mail.email_from)
        self.assertNotIn("recu@example.dz", mail.email_from)
        self.assertIn(self.next_semester.display_name, mail.body_html)
        self.assertIn("06/20/2027", mail.body_html)
        self.assertIn("/my/teaching", mail.body_html)
        self.assertIn("HIS will come back to you after studying your answer.", mail.body_html)
        self.assertNotIn("Faculty Affairs", mail.body_html)
        self.assertGreater(self.env["ir.cron.trigger"].sudo().search_count([("cron_id", "=", cron.id)]), triggers)

    def test_the_mail_says_yes_or_no(self):
        self._answer(**self._yes(self.mod_a))
        self.assertIn("Yes, I wish", self._mails().body_html)
        self._answer()
        self.assertIn("No, I do not wish", self._mails()[1:].body_html)

    def test_same_answer_twice_one_mail_changed_answer_another(self):
        self._answer(**self._yes(self.mod_a))
        self._answer(**self._yes(self.mod_a))
        self.assertEqual(len(self._mails()), 1)
        self._answer(**self._yes(self.mod_b))
        self.assertEqual(len(self._mails()), 2)
        self._answer(**self._yes(self.mod_b), comment="Le matin")
        self.assertEqual(len(self._mails()), 3)

    def test_filled_in_by_faculty_affairs(self):
        self._answer(user=self.users["hr"])
        self.assertIn("Faculty Affairs recorded this answer for you", self._mails().body_html)

    def test_an_officer_who_teaches_answers_for_themselves(self):
        officer = self.users["hr"]
        employee = self.env["hr.employee"].sudo().search([("user_id", "=", officer.id)], limit=1)
        employee = employee or self.env["hr.employee"].sudo().create({"name": "Officer", "user_id": officer.id})
        self.renewal.person_id = employee.person_id
        employee.person_id.sudo().email = "officer@example.dz"
        self._answer(user=officer)
        self.assertNotIn("Faculty Affairs recorded", self._mails().body_html)
        self.assertFalse(self.renewal.his_step_ids.filtered(lambda s: s.step == "Survey answered").reason)

    def test_no_address_no_mail(self):
        self.person.email = False
        self._answer()
        self.assertFalse(self._mails())
        self.assertEqual((self.renewal.state, self._rows()), ("answered", 1))

    def test_never_in_the_teachers_own_name(self):
        self.env.company.write({"email": False, "alias_domain_id": False})
        with self.assertLogs(LOGGER, "WARNING"):
            self._answer()
        self.assertFalse(self._mails())
        self.assertEqual(self.renewal.state, "answered")

    def test_the_sender_written_on_the_template_wins(self):
        self.env.company.write({"email": False, "alias_domain_id": False})
        self.template.email_from = "Academic HR <academic@example.dz>"
        self._answer()
        self.assertIn("academic@example.dz", self._mails().email_from)

    def test_a_mail_problem_never_loses_the_answer(self):

        def broken(template, *args, **kwargs):
            template.env.cr.execute("SELECT * FROM a_table_that_does_not_exist")

        # Une erreur de la base elle-meme : sans point de reprise, tout ce qui suit echouerait.
        with patch.object(MailTemplate, "send_mail_batch", broken), mute_logger(LOGGER, "odoo.sql_db"):
            self._answer()
        self.assertFalse(self._mails())
        self.assertEqual((self.renewal.state, self._rows()), ("answered", 1))
        self.template.unlink()
        with mute_logger(LOGGER):
            self._answer(**self._yes(self.mod_a))
        self.assertEqual((self.renewal.continue_wish, self._rows()), ("yes", 2))

    def test_a_database_conflict_is_left_to_odoo(self):
        with (
            patch.object(MailTemplate, "send_mail_batch", side_effect=ConcurrencyError("conflict")),
            self.assertRaises(ConcurrencyError),
        ):
            self._answer()

    def test_in_the_teachers_language(self):
        languages = {
            "fr_FR": ("après avoir étudié votre réponse", "ltr"),
            "ar_001": ("سيعود إليكم المعهد بعد دراسة ردكم", "rtl"),
        }
        for code in languages:
            self.env["res.lang"]._activate_lang(code)
        self.env.ref("base.module_his_hr_academic")._update_translations(list(languages))
        for number, (code, (words, direction)) in enumerate(languages.items()):
            self.person.partner_id.lang = code
            self._answer(comment=code)
            mail = self._mails()[number:]
            self.assertIn(words, mail.body_html, code)
            self.assertIn(f'<div dir="{direction}"', mail.body_html, code)
            # Sans cela, « 2026-2027 » se lit « 2027-2026 » apres un mot arabe.
            self.assertIn(f'<b dir="auto">{self.next_semester.with_context(lang=code).display_name}', mail.body_html)
            self.assertNotIn("answer", mail.subject.lower(), code)
