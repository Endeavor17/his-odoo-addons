from datetime import datetime

from odoo.exceptions import AccessError
from odoo.tests import Form, tagged

from .common import HisTrainingCase


@tagged("post_install", "-at_install")
class TestParticipants(HisTrainingCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Employee = cls.env["hr.employee"]
        cls.third = Employee.create({"name": "Nadia Troisieme", "parent_id": cls.manager_emp.id})
        head_emp = cls.head_user.employee_ids[:1]
        cls.outsider = Employee.create({"name": "Omar Ailleurs", "parent_id": head_emp.id})

    def _reg_acts(self, session, user):
        return session.sudo().registration_ids.activity_ids.filtered(lambda a: a.user_id == user)

    def _notifications(self, reg):
        return self.env["mail.message"].search_count(
            [("model", "=", "event.registration"), ("res_id", "=", reg.id), ("message_type", "=", "user_notification")]
        )

    def _confirmed_session(self):
        session = self._ready()
        reg = self._register(session, self.employee)
        reg.with_user(self.manager_user).action_his_confirm()
        self._confirm_order(self._order(session))
        self.assertEqual(session.his_training_state, "confirmed")
        return session, reg

    def test_ready_asks_each_manager_once(self):
        plan = self._approved_plan()
        session = self._session(his_plan_line_id=plan.line_ids.id)
        session.with_user(self.training_user).action_his_collect_documents()
        for kind in ("proforma", "technical_sheet"):
            self._doc(session, kind)
        regs = self._register(session, self.employee) | self._register(session, self.teacher)
        self.assertFalse(regs.filtered("his_confirm_state"))
        session.with_user(self.training_user).action_his_check()
        self.assertEqual(set(regs.mapped("his_confirm_state")), {"pending"})
        self.assertEqual(regs[0].his_confirm_due, datetime(2027, 3, 11, 10, 0))
        self.assertEqual(len(self._reg_acts(session, self.manager_user)), 1)
        late = self._register(session, self.third)
        self.assertEqual(late.his_confirm_state, "pending")
        self.assertEqual(len(self._reg_acts(session, self.manager_user)), 1)

    def test_manager_confirms_and_replaces(self):
        session = self._ready()
        sara = self._register(session, self.employee)
        tarek = self._register(session, self.teacher)
        sara.with_user(self.manager_user).action_his_confirm()
        self.assertEqual((sara.his_confirm_state, sara.his_confirmed_by_id), ("confirmed", self.manager_user))
        tarek.with_user(self.manager_user).action_his_replace(self.third)
        self.assertEqual(tarek.state, "cancel")
        new = session.registration_ids.filtered(lambda r: r.his_employee_id == self.third)
        self.assertEqual(new.his_confirm_state, "confirmed")
        self.assertFalse(self._reg_acts(session, self.manager_user))

    def test_manager_limited_to_team(self):
        session = self._ready()
        sara = self._register(session, self.employee)
        omar = self._register(session, self.outsider)
        with self.assertRaises(AccessError):
            omar.with_user(self.manager_user).action_his_confirm()
        with self.assertRaises(AccessError):
            omar.with_user(self.manager_user).read(["name"])
        sara.with_user(self.manager_user).read(["name", "his_confirm_state"])
        with self.assertRaises(AccessError):
            sara.with_user(self.manager_user).action_his_replace(self.outsider)

    def test_confirmation_reminder_then_training_holder(self):
        session = self._ready()
        self._register(session, self.employee)
        Plan = self.env["his.hr.training.plan"]
        Plan._cron_his_training(now=datetime(2027, 3, 11, 9, 0))
        self.assertEqual(len(self._reg_acts(session, self.manager_user)), 1)
        Plan._cron_his_training(now=datetime(2027, 3, 11, 11, 0))
        self.assertEqual(len(self._reg_acts(session, self.manager_user)), 2)
        self.assertFalse(session.sudo().activity_ids.filtered(lambda a: a.user_id == self.training_user))
        Plan._cron_his_training(now=datetime(2027, 3, 12, 11, 0))
        Plan._cron_his_training(now=datetime(2027, 3, 12, 12, 0))
        self.assertEqual(len(session.sudo().activity_ids.filtered(lambda a: a.user_id == self.training_user)), 1)

    def test_invitation_on_confirmed(self):
        session, reg = self._confirmed_session()
        meeting = session.his_calendar_event_id
        self.assertTrue(meeting)
        self.assertIn(reg.partner_id, meeting.partner_ids)
        self.assertEqual(session.his_invited_on, datetime(2027, 3, 9, 10, 0))
        late = self._register(session, self.teacher)
        self.assertIn(late.partner_id, meeting.partner_ids)

    def test_ack_reminder_after_48h_once(self):
        session, reg = self._confirmed_session()
        self.assertEqual(reg.his_ack, "needsAction")
        Plan = self.env["his.hr.training.plan"]
        before = self._notifications(reg)
        Plan._cron_his_training(now=datetime(2027, 3, 11, 9, 0))
        self.assertEqual(self._notifications(reg), before)
        Plan._cron_his_training(now=datetime(2027, 3, 11, 11, 0))
        Plan._cron_his_training(now=datetime(2027, 3, 11, 12, 0))
        self.assertEqual(self._notifications(reg), before + 1)
        attendee = session.his_calendar_event_id.attendee_ids.filtered(lambda a: a.partner_id == reg.partner_id)
        attendee.do_accept()
        reg.invalidate_recordset(["his_ack"])
        self.assertEqual(reg.his_ack, "accepted")

    def test_decline_keeps_registration_and_alerts_manager(self):
        session, reg = self._confirmed_session()
        attendee = session.his_calendar_event_id.attendee_ids.filtered(lambda a: a.partner_id == reg.partner_id)
        attendee.do_decline()
        self.assertEqual(reg.state, "open")
        acts = reg.sudo().activity_ids.filtered(lambda a: a.user_id == self.manager_user)
        self.assertTrue(acts)
        self.assertIn("declined", acts[-1].summary)

    def test_j1_reminder_once(self):
        session, reg = self._confirmed_session()
        attendee = session.his_calendar_event_id.attendee_ids.filtered(lambda a: a.partner_id == reg.partner_id)
        attendee.do_accept()
        Plan = self.env["his.hr.training.plan"]
        before = self._notifications(reg)
        Plan._cron_his_training(now=datetime(2027, 3, 21, 20, 0))
        self.assertEqual(self._notifications(reg), before)
        Plan._cron_his_training(now=datetime(2027, 3, 22, 8, 0))
        Plan._cron_his_training(now=datetime(2027, 3, 22, 9, 0))
        self.assertTrue(session.his_j1_sent)
        self.assertEqual(self._notifications(reg), before + 1)

    def test_employee_reads_own_registration_only(self):
        session = self._ready()
        sara = self._register(session, self.employee)
        tarek = self._register(session, self.teacher)
        sara.with_user(self.employee_user).read(["name", "event_id"])
        # La fiche du salarie montre la salle et le programme, et se titre par la session.
        sara.with_user(self.employee_user).read(["his_room_id", "his_programme", "his_trainer_id"])
        titled = sara.with_user(self.employee_user).with_context(his_training_title=1)
        self.assertEqual(titled.display_name, "%s · %s" % (session.name, sara.name))
        # Une session de formation ne recoit pas le texte de demonstration des evenements,
        # et celui d'une ancienne session n'est pas montre comme programme.
        self.assertFalse(session.description)
        self.assertFalse(sara.his_programme)
        session.description = self.env["event.event"]._default_description()
        sara.invalidate_recordset(["his_programme"])
        self.assertFalse(sara.his_programme)
        session.description = "<p>Atelier courriels</p>"
        sara.invalidate_recordset(["his_programme"])
        self.assertIn("Atelier courriels", sara.his_programme)
        session.with_user(self.employee_user).read(["name", "date_begin"])
        with self.assertRaises(AccessError):
            tarek.with_user(self.employee_user).read(["name"])

    def test_register_from_needs(self):
        session = self._ready()
        need = self.env["his.hr.training.need"].create({"name": "Excel", "employee_id": self.employee.id})
        session.with_user(self.training_user).action_his_register_needs(need)
        reg = session.registration_ids.filtered(lambda r: r.his_employee_id == self.employee)
        self.assertEqual(reg.his_need_ids, need)
        self.assertEqual(reg.partner_id, self.employee_user.partner_id)

    def test_manager_opens_team_form(self):
        session = self._ready()
        sara = self._register(session, self.employee)
        view = self.env.ref("his_hr_training.event_registration_view_form_his_team")
        self.assertEqual(sara.with_user(self.manager_user).get_formview_id(), view.id)
        form = Form(sara.with_user(self.manager_user), view=view)
        self.assertEqual(form.his_confirm_state, "pending")
