import re
from datetime import datetime, timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import HttpCase, tagged

from .common import HisRecruitmentCase


@tagged("post_install", "-at_install")
class TestSlots(HttpCase, HisRecruitmentCase):
    def setUp(self):
        super().setUp()
        self.app = self._apply()
        self.app.with_user(self.manager_user).action_his_keep()
        self.url = "/his/hr/candidate/%s" % self.app.sudo().his_token
        self.Slot = self.env["his.hr.interview.slot"]
        soon = fields.Datetime.now().replace(microsecond=0) + timedelta(days=3)
        self.slot = self._slot(soon)

    def _slot(self, start, job=None, user=None, **kw):
        vals = {
            "job_id": (job or self.job_open).id,
            "start": start,
            "interviewer_ids": [(6, 0, [self.manager_user.id])],
        }
        vals.update(kw)
        return self.Slot.with_user(user or self.manager_user).create(vals)

    def _book(self, slot, **extra):
        page = self.url_open(self.url)
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        data = {"csrf_token": csrf, "slot_id": slot.id}
        data.update(extra)
        return self.url_open(self.url + "/book", data=data)

    def test_booking_page_lists_free_future_slots_of_job(self):
        past = self._slot(fields.Datetime.now() - timedelta(days=1))
        other_job = self.env["hr.job"].create({"name": "Other staff job", "his_staff": True})
        foreign = self._slot(self.slot.start + timedelta(hours=1), job=other_job, user=self.talent_user)
        taken = self._slot(self.slot.start + timedelta(hours=2), state="booked")
        page = self.url_open(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertIn('id="slot_%s"' % self.slot.id, page.text)
        for hidden in (past, foreign, taken):
            self.assertNotIn('id="slot_%s"' % hidden.id, page.text)

    def test_book_creates_meeting_and_moves_state(self):
        degree = self.env["hr.recruitment.degree"].search([], limit=1)
        page = self._book(
            self.slot,
            degree_id=degree.id,
            availability="2027-01-04",
            birthdate="1995-05-20",
            address="12 rue Didouche Mourad, Alger",
        )
        self.assertEqual(page.status_code, 200)
        self.assertEqual(self.slot.state, "booked")
        self.assertEqual(self.slot.applicant_id, self.app)
        self.assertEqual(self.app.his_state, "interview")
        meeting = self.slot.calendar_event_id
        self.assertEqual(meeting.applicant_id, self.app)
        self.assertIn(self.manager_user.partner_id, meeting.partner_ids)
        app = self.app.sudo()
        self.assertEqual(app.type_id, degree)
        self.assertEqual(str(app.availability), "2027-01-04")
        self.assertEqual(str(app.his_birthdate), "1995-05-20")
        confirmed = self._mails_to("nadia@cand.test").filtered(lambda m: "confirmed" in (m.subject or "").lower())
        self.assertEqual(len(confirmed), 1)

    def test_slot_taken_twice(self):
        # Review Focus 2 : deux candidats, un seul creneau
        other = self._apply(partner_name="Omar Second", email_from="omar@cand.test")
        other.with_user(self.manager_user).action_his_keep()
        self.assertTrue(self.slot._his_book(other))
        page = self._book(self.slot)
        self.assertEqual(page.status_code, 200)
        self.assertIn("just taken", page.text)
        self.assertEqual(self.app.his_state, "kept")
        self.assertEqual(self.slot.applicant_id, other)

    def test_no_show_reopens_booking(self):
        self.slot._his_book(self.app)
        meeting = self.slot.calendar_event_id
        token = self.app.sudo().his_token
        self.slot.with_user(self.talent_user).action_no_show()
        self.assertEqual(self.slot.state, "no_show")
        self.assertFalse(meeting.active)
        self.assertEqual(self.app.his_state, "kept")
        self.assertNotEqual(self.app.sudo().his_token, token)

    def test_reminder_once_day_before(self):
        self.slot._his_book(self.app)
        reminders = lambda: self._mails_to("nadia@cand.test").filtered(  # noqa: E731
            lambda m: (m.subject or "").startswith("Reminder")
        )
        Slot = self.env["his.hr.interview.slot"]
        Slot._cron_interview_reminders(now=self.slot.start - timedelta(hours=30))
        self.assertFalse(reminders())
        Slot._cron_interview_reminders(now=self.slot.start - timedelta(hours=20))
        Slot._cron_interview_reminders(now=self.slot.start - timedelta(hours=10))
        self.assertEqual(len(reminders()), 1)
        self.assertIn(self.manager_user.email, reminders().email_to)

    def test_unknown_and_expired_token(self):
        self.assertEqual(self.url_open("/his/hr/candidate/nope").status_code, 404)
        self.app.sudo().his_token_expires_on = fields.Date.today() - timedelta(days=1)
        page = self.url_open(self.url)
        self.assertIn("expired", page.text)
        self.assertNotIn('id="slot_%s"' % self.slot.id, page.text)

    def test_page_shows_first_name_only(self):
        page = self.url_open(self.url)
        self.assertIn("Nadia", page.text)
        self.assertNotIn("Nadia Candidate", page.text)
        self.assertIn(self.job_open.name, page.text)

    def test_manager_creates_slots_only_for_own_jobs(self):
        other_job = self.env["hr.job"].create({"name": "Someone else's job", "his_staff": True})
        with self.assertRaises(AccessError):
            self._slot(datetime.now() + timedelta(days=5), job=other_job)
