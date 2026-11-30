import base64
from datetime import datetime, time, timedelta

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
