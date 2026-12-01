import base64
from datetime import datetime, time, timedelta
from unittest.mock import patch

from .common import PNG, HisHiringCase


class TestInduction(HisHiringCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.induction = cls.env.ref("his_hr_lifecycle.event_type_induction")
        cls.speaker = cls.env["res.partner"].create({"name": "Sami Speaker", "email": "sami@his.test"})

    def _cohort(self, day, seats=0, **kw):
        begin = datetime.combine(day, time(8, 0))
        return self.env["event.event"].create(
            {
                "name": "Induction %s" % day,
                "event_type_id": self.induction.id,
                "date_begin": begin,
                "date_end": begin + timedelta(hours=8),
                "seats_limited": bool(seats),
                "seats_max": seats,
                **kw,
            }
        )

    def _regs(self, hiring):
        return (
            self.env["event.registration"].sudo().search([("his_hiring_id", "=", hiring.id), ("state", "!=", "cancel")])
        )

    def test_signature_enrols_next_cohort(self):
        hiring = self._hiring()
        start = hiring.start_date
        self._cohort(start - timedelta(days=1))
        near = self._cohort(start + timedelta(days=5))
        self._cohort(start + timedelta(days=20))
        self._sign(hiring)
        regs = self._regs(hiring)
        self.assertEqual(regs.event_id, near)
        self.assertEqual(regs.partner_id, hiring.sudo().employee_id.work_contact_id)
        self.assertEqual(regs.his_employee_id, hiring.sudo().employee_id)

    def test_enrolment_never_runs_event_mail_inline(self):
        # Hors test, le mail « apres inscription » d'Event commite au milieu de
        # la transaction et casse le savepoint de la signature (recette 2026-11-30).
        hiring = self._hiring()
        cohort = self._cohort(hiring.start_date + timedelta(days=5))
        # les mails du type sont recalcules au flush : creer le mail apres
        self.env.flush_all()
        self.env["event.mail"].create(
            {
                "event_id": cohort.id,
                "interval_type": "after_sub",
                "interval_unit": "now",
                "template_ref": "mail.template,%s" % self.env.ref("event.event_subscription").id,
            }
        )
        self.env.flush_all()

        calls = []

        def ran_inline(scheduler):
            # Event avale les exceptions de ses planificateurs : on compte les appels
            calls.append(scheduler.ids)

        # une fonction, pas un MagicMock : Odoo prendrait un mock pour un @api.ondelete
        with patch.object(type(self.env["event.mail"]), "execute", ran_inline):
            self._sign(hiring)
        self.assertEqual(calls, [])
        self.assertFalse(hiring.setup_error)
        self.assertEqual(self._regs(hiring).event_id, cohort)

    def test_event_install_keeps_services_a_leaf(self):
        # event_product (installe avec Event) range « Events » sous « Services » ;
        # la regle des categories feuilles (his_stock_mdm) refusait alors tout
        # produit cree dans « Services » (CI 2026-11-30 : tours POS en erreur).
        services = self.env.ref("product.product_category_services")
        self.assertFalse(self.env["product.category"].search_count([("parent_id", "=", services.id)]))
        self.env["product.template"].create({"name": "Service test", "type": "service", "categ_id": services.id})

    def test_objection_is_not_undone(self):
        hiring = self._hiring()
        cohort = self._cohort(hiring.start_date + timedelta(days=5))
        self._sign(hiring)
        self._regs(hiring).action_cancel()
        self.env["his.hr.hiring"]._cron_induction(today=self.today)
        self.assertFalse(self._regs(hiring))
        self.assertTrue(hiring.sudo().activity_ids.filtered(lambda a: a.user_id == self.training_user))
        self.assertEqual(cohort.seats_taken, 0)

    def test_full_cohort_skipped(self):
        hiring = self._hiring()
        full = self._cohort(hiring.start_date + timedelta(days=5), seats=1)
        self.env["event.registration"].create({"event_id": full.id, "name": "Someone", "email": "x@x.test"})
        later = self._cohort(hiring.start_date + timedelta(days=20))
        self._sign(hiring)
        self.assertEqual(self._regs(hiring).event_id, later)

    def test_no_cohort_tells_training_then_enrols_later(self):
        hiring = self._sign(self._hiring())
        self.assertFalse(self._regs(hiring))
        self.assertTrue(hiring.sudo().activity_ids.filtered(lambda a: a.user_id == self.training_user))
        cohort = self._cohort(hiring.start_date + timedelta(days=3))
        Hiring = self.env["his.hr.hiring"]
        Hiring._cron_induction(today=self.today)
        Hiring._cron_induction(today=self.today)
        self.assertEqual(self._regs(hiring).event_id, cohort)
        self.assertEqual(len(self._regs(hiring)), 1)

    def _enrolled(self, days_to_cohort):
        hiring = self._hiring(start_date=self.today + timedelta(days=1))
        cohort = self._cohort(self.today + timedelta(days=days_to_cohort), his_speaker_ids=[(6, 0, [self.speaker.id])])
        self._sign(hiring)
        self.assertEqual(self._regs(hiring).event_id, cohort)
        return hiring, cohort

    def test_list_to_head_once(self):
        hiring, cohort = self._enrolled(10)
        Hiring = self.env["his.hr.hiring"]
        Hiring._cron_induction(today=self.today - timedelta(days=1))
        self.assertFalse(cohort.sudo().activity_ids)
        Hiring._cron_induction(today=self.today)
        acts = cohort.sudo().activity_ids.filtered(lambda a: a.user_id == self.head_user)
        self.assertEqual(len(acts), 1)
        self.assertIn(hiring.name, acts.note or "")
        Hiring._cron_induction(today=self.today)
        self.assertEqual(len(cohort.sudo().activity_ids), 1)

    def test_invitations_and_announcement_once(self):
        channel = self.env["discuss.channel"].create({"name": "Newcomers"})
        self.env.company.his_hr_announcement_channel_id = channel
        hiring, cohort = self._enrolled(7)
        hiring.sudo().employee_id.image_1920 = base64.b64encode(PNG)
        Hiring = self.env["his.hr.hiring"]
        before = len(channel.message_ids)
        Hiring._cron_induction(today=self.today)
        meeting = cohort.sudo().his_calendar_event_id
        self.assertTrue(meeting)
        self.assertIn(self.manager_user.partner_id, meeting.partner_ids)
        self.assertIn(self.speaker, meeting.partner_ids)
        posts = channel.message_ids[: len(channel.message_ids) - before]
        self.assertEqual(len(posts), 1)
        self.assertIn(hiring.name, posts.body)
        self.assertEqual(len(posts.attachment_ids), 1)
        Hiring._cron_induction(today=self.today)
        self.assertEqual(len(channel.message_ids), before + 1)
        self.assertEqual(self.env["calendar.event"].search_count([("name", "=", meeting.name)]), 1)

    def test_empty_cohort_waits_and_late_joiners_are_announced(self):
        # recette 2026-11-30 : le passage a J-7 avant toute inscription envoyait
        # une invitation vide et marquait la session « envoyee » pour toujours.
        channel = self.env["discuss.channel"].create({"name": "Newcomers"})
        self.env.company.his_hr_announcement_channel_id = channel
        cohort = self._cohort(self.today + timedelta(days=7), his_speaker_ids=[(6, 0, [self.speaker.id])])
        Hiring = self.env["his.hr.hiring"]
        posts = lambda: channel.message_ids.filtered(lambda m: m.message_type == "comment")  # noqa: E731
        head_acts = lambda: cohort.sudo().activity_ids.filtered(lambda a: a.user_id == self.head_user)  # noqa: E731
        Hiring._cron_induction(today=self.today)
        self.assertFalse(cohort.sudo().his_calendar_event_id)
        self.assertFalse(posts())
        self.assertFalse(head_acts())
        first = self._sign(self._hiring(start_date=self.today + timedelta(days=1)))
        Hiring._cron_induction(today=self.today)
        meeting = cohort.sudo().his_calendar_event_id
        self.assertIn(self.manager_user.partner_id, meeting.partner_ids)
        self.assertIn(self.speaker, meeting.partner_ids)
        self.assertEqual(len(posts()), 1)
        self.assertEqual(len(head_acts()), 1)
        second = self._sign(
            self._hiring(
                name="Omar Second",
                private_email="omar@perso.test",
                phone=False,
                start_date=self.today + timedelta(days=1),
                manager_id=self.employee.id,
            )
        )
        self.employee.user_id = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create({"name": "Sara Salariee", "login": "sara.manager@his.test", "email": "sara.m@his.test"})
        )
        Hiring._cron_induction(today=self.today)
        self.assertEqual(cohort.sudo().his_calendar_event_id, meeting)
        self.assertIn(self.employee.user_id.partner_id, meeting.partner_ids)
        self.assertEqual(len(posts()), 2)
        self.assertIn(second.name, posts()[0].body)
        self.assertNotIn(first.name, posts()[0].body)
        self.assertEqual(len(head_acts()), 2)
        Hiring._cron_induction(today=self.today)
        self.assertEqual(len(posts()), 2)
        self.assertEqual(len(head_acts()), 2)

    def test_attendance_adds_resume_line_and_consumes_kit(self):
        kit = self.env["product.product"].create({"name": "Welcome kit", "is_storable": True})
        stock = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1).lot_stock_id
        self.env["stock.quant"]._update_available_quantity(kit, stock, 5)
        hiring = self._hiring(start_date=self.today + timedelta(days=1))
        cohort = self._cohort(self.today + timedelta(days=3), his_kit_product_id=kit.id)
        self._sign(hiring)
        reg = self._regs(hiring)
        reg.action_set_done()
        reg.action_set_done()
        emp = hiring.sudo().employee_id
        lines = self.env["hr.resume.line"].search([("employee_id", "=", emp.id), ("event_id", "=", cohort.id)])
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines.course_type, "onsite")
        self.assertEqual(kit.with_context(location=stock.id).qty_available, 4)

    def test_enrolment_closes_no_cohort_task(self):
        hiring = self._sign(self._hiring())
        training = lambda: hiring.sudo().activity_ids.filtered(lambda a: a.user_id == self.training_user)  # noqa: E731
        self.assertTrue(training())
        self._cohort(hiring.start_date + timedelta(days=3))
        self.env["his.hr.hiring"]._cron_induction(today=self.today)
        self.assertFalse(training())

    def test_cohort_of_other_company_skipped(self):
        hiring = self._hiring()
        other = self.env["res.company"].create({"name": "HIS Annexe"})
        self._cohort(hiring.start_date + timedelta(days=1), company_id=other.id)
        mine = self._cohort(hiring.start_date + timedelta(days=5))
        self._sign(hiring)
        self.assertEqual(self._regs(hiring).event_id, mine)
