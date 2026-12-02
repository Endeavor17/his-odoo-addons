from datetime import datetime
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, tagged

from .common import HisTrainingCase


@tagged("post_install", "-at_install")
class TestReviewFixes(HisTrainingCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.loner = cls.env["hr.employee"].create({"name": "Lina Sans-Responsable"})

    def _confirmed(self, employees):
        session = self._ready()
        regs = self.env["event.registration"]
        for emp in employees:
            regs |= self._register(session, emp)
        regs.with_user(self.manager_user).action_his_confirm()
        self._confirm_order(self._order(session))
        self.assertEqual(session.his_training_state, "confirmed")
        return session, regs

    # C1 : la regle « salarie » ne restreint pas la RH formation
    def test_c1_training_user_with_self_service_sees_everything(self):
        self.training_user.group_ids = [(4, self.env.ref("his_hr_leave.group_hr_employee").id)]
        induction = self.env["event.event"].create(
            {
                "name": "Induction (c1)",
                "event_type_id": self.induction_type.id,
                "date_begin": datetime(2027, 4, 1, 8, 0),
                "date_end": datetime(2027, 4, 1, 16, 0),
            }
        )
        session = self._ready()
        sara = self._register(session, self.employee)
        Event = self.env["event.event"].with_user(self.training_user)
        self.assertIn(induction, Event.search([]))
        sara.with_user(self.training_user).read(["name"])

    # C2 : inscrire depuis l'ecran
    def test_c2_register_participants_wizard(self):
        session = self._ready()
        need = self.env["his.hr.training.need"].create({"name": "Excel", "employee_id": self.employee.id})
        wizard = (
            self.env["his.hr.training.register"]
            .with_user(self.training_user)
            .create(
                {"event_id": session.id, "need_ids": [(6, 0, need.ids)], "employee_ids": [(6, 0, self.teacher.ids)]}
            )
        )
        wizard.action_confirm()
        regs = session.registration_ids
        self.assertEqual(regs.his_employee_id, self.employee | self.teacher)
        self.assertEqual(set(regs.mapped("his_confirm_state")), {"pending"})
        arch = self.env.ref("his_hr_training.his_hr_training_need_view_form").arch
        self.assertIn('name="plan_line_id"', arch)

    # C3 : le directeur ouvre la session
    def test_c3_director_opens_session(self):
        session = self._session()
        session.with_user(self.training_user).action_his_collect_documents()
        for kind in ("proforma", "technical_sheet"):
            self._doc(session, kind)
        session.with_user(self.training_user).action_his_check()
        view = self.env.ref("his_hr_training.event_event_view_form_his_session")
        self.assertEqual(session.with_user(self.director_user).get_formview_id(), view.id)
        form = Form(session.with_user(self.director_user), view=view)
        self.assertEqual(form.his_training_state, "exception")

    # I1 : participant sans responsable
    def test_i1_participant_without_manager(self):
        session = self._ready()
        sara = self._register(session, self.employee)
        lina = self._register(session, self.loner)
        lina.with_user(self.training_user).action_his_confirm()
        self.assertEqual(lina.his_confirm_state, "confirmed")
        mounia = session.sudo().registration_ids.activity_ids.filtered(lambda a: a.user_id == self.manager_user)
        self.assertTrue(mounia, "the manager's own task must stay open")
        sara.with_user(self.manager_user).action_his_confirm()
        self.assertFalse(session.sudo().registration_ids.activity_ids)

    # I2 : chiffres approuves figes
    def test_i2_cost_and_plan_locked(self):
        session = self._ready()
        with self.assertRaises(UserError):
            session.with_user(self.training_user).his_cost = 500000
        with self.assertRaises(UserError):
            session.with_user(self.training_user).his_plan_line_id = False
        plan = session.his_plan_line_id.plan_id
        with self.assertRaises(UserError):
            plan.line_ids.with_user(self.training_user).estimated_cost = 900000
        with self.assertRaises(UserError):
            plan.with_user(self.training_user).budget = 10
        with self.assertRaises(UserError):
            plan.line_ids.with_user(self.training_user).unlink()

    # I3 : commande renvoyee ou annulee
    def test_i3_returned_order_resent_and_cancelled_replaced(self):
        session = self._ready()
        order = self._order(session)
        order.with_user(self.finance_user)._his_return("Wrong amount")
        self.assertTrue(session.his_order_resend)
        Plan = self.env["his.hr.training.plan"]
        Plan._cron_his_training(now=datetime(2027, 3, 12, 11, 0))
        Plan._cron_his_training(now=datetime(2027, 3, 13, 11, 0))
        self.assertFalse(session.sudo().activity_ids.filtered(lambda a: a.user_id == self.head_user))
        self.assertEqual(self._order(session), order)
        self.assertTrue(order.his_sent_to_finance_on)
        order.sudo().button_cancel()
        self.assertTrue(session.his_order_resend)
        new = self._order(session)
        self.assertNotEqual(new, order)
        self.assertTrue(new.his_sent_to_finance_on)

    # I4 : une session refusee libere la salle
    def test_i4_refused_session_frees_room(self):
        session = self._session()
        session.with_user(self.training_user).action_his_collect_documents()
        for kind in ("proforma", "technical_sheet"):
            self._doc(session, kind)
        session.with_user(self.training_user).action_his_check()
        session.with_user(self.director_user).action_his_refuse("No")
        self._session(name="Autre session")

    # I5 : session interne avec un cout residuel
    def test_i5_inhouse_with_leftover_cost(self):
        plan = self._approved_plan()
        session = self._session(his_plan_line_id=plan.line_ids.id, his_provider_kind="inhouse", his_provider_id=False)
        self.assertEqual(session.his_cost, 0)
        session.with_user(self.training_user).action_his_collect_documents()
        self._doc(session, "technical_sheet")
        session.with_user(self.training_user).action_his_check()
        self._register(session, self.employee).with_user(self.manager_user).action_his_confirm()
        self.assertEqual(session.his_training_state, "confirmed")

    # I6 : le statut et les champs de circuit ne se forcent pas par RPC
    def test_i6_workflow_fields_not_writable(self):
        session = self._session()
        with self.assertRaises(UserError):
            session.with_user(self.training_user).with_context(his_training_state=True).write(
                {"his_training_state": "confirmed"}
            )
        with self.assertRaises(UserError):
            session.with_user(self.training_user).write({"his_exception_director_by_id": self.director_user.id})
        with self.assertRaises(UserError):
            session.with_user(self.training_user).write(
                {"his_order_id": self.env["purchase.order"].search([], limit=1).id or 1}
            )

    # I7 : pas de remplacement apres la session
    def test_i7_no_answer_after_done(self):
        session, regs = self._confirmed([self.employee])
        late = self._register(session, self.teacher)
        self.assertEqual(late.his_confirm_state, "pending")
        regs.action_set_done()
        session.with_user(self.training_user).action_his_mark_done()
        self.assertFalse(
            session.sudo().registration_ids.activity_ids.filtered(lambda a: a.user_id == self.manager_user)
        )
        with self.assertRaises(UserError):
            regs.with_user(self.manager_user).action_his_replace(self.third_emp())
        with self.assertRaises(UserError):
            late.with_user(self.manager_user).action_his_confirm()

    # I8 : un participant annule quitte l'invitation
    def test_i8_cancelled_participant_leaves_invitation(self):
        session, regs = self._confirmed([self.employee, self.teacher])
        tarek = regs.filtered(lambda r: r.his_employee_id == self.teacher)
        meeting = session.his_calendar_event_id
        self.assertIn(tarek.partner_id, meeting.partner_ids)
        tarek.action_cancel()
        self.assertNotIn(tarek.partner_id, meeting.partner_ids)

    # I9 : pas de courriels d'evenement standard
    def test_i9_no_default_event_mails(self):
        self.assertFalse(self.training_type.event_type_mail_ids)
        self.assertFalse(self._session().event_mail_ids)

    # M7 (releve) : evaluations lues par la formation et la Responsable RH seulement
    def test_m7_evaluations_restricted(self):
        session, regs = self._confirmed([self.employee])
        survey = session.his_evaluation_survey_id
        self.assertIn(self.training_user, survey.restrict_user_ids)
        regs.action_set_done()
        session.with_user(self.training_user).action_his_mark_done()
        self.env["his.hr.training.plan"]._cron_his_training(now=datetime(2027, 3, 24, 7, 0))
        answer = regs.his_evaluation_input_id
        answer.with_user(self.training_user).read(["state"])
        answer.with_user(self.head_user).read(["state"])
        with self.assertRaises(AccessError):
            answer.with_user(self.talent_user).read(["state"])

    # M2 (releve) : messages dans la langue du participant
    def test_m2_participant_messages_in_their_language(self):
        self.env["res.lang"]._activate_lang("fr_FR")
        self.env["ir.module.module"]._load_module_terms(["his_hr_training"], ["fr_FR"], overwrite=True)
        self.employee_user.lang = "fr_FR"
        session, regs = self._confirmed([self.employee])
        attendee = session.his_calendar_event_id.attendee_ids.filtered(lambda a: a.partner_id == regs.partner_id)
        attendee.do_accept()
        self.env["his.hr.training.plan"]._cron_his_training(now=datetime(2027, 3, 22, 8, 0))
        msg = self.env["mail.message"].search(
            [
                ("model", "=", "event.registration"),
                ("res_id", "=", regs.id),
                ("message_type", "=", "user_notification"),
            ],
            order="id desc",
            limit=1,
        )
        self.assertIn("commence demain", msg.body)

    # M3 (releve) : un refus alerte aussi la formation, une seule fois
    def test_m3_decline_alerts_training_once(self):
        session, regs = self._confirmed([self.employee])
        attendee = session.his_calendar_event_id.attendee_ids.filtered(lambda a: a.partner_id == regs.partner_id)
        attendee.do_decline()
        attendee.do_decline()
        acts = regs.sudo().activity_ids.filtered(lambda a: a.user_id == self.manager_user)
        self.assertEqual(len(acts), 1)
        notified = self.env["mail.message"].search_count(
            [
                ("model", "=", "event.registration"),
                ("res_id", "=", regs.id),
                ("message_type", "=", "user_notification"),
                ("partner_ids", "in", self.training_user.partner_id.ids),
            ]
        )
        self.assertEqual(notified, 1)

    # M10 (releve) : un rapport en echec ne bloque pas les autres
    def test_m10_failing_report_does_not_block_others(self):
        first, regs1 = self._confirmed([self.employee])
        second = self._ready(
            date_begin=datetime(2027, 3, 23, 8, 0), date_end=datetime(2027, 3, 23, 16, 0), his_room_id=False
        )
        reg2 = self._register(second, self.teacher)
        reg2.with_user(self.manager_user).action_his_confirm()
        second.his_room_id = self.env["his.hr.training.room"].create({"name": "Salle B"})
        self._confirm_order(self._order(second))
        for session, regs in ((first, regs1), (second, reg2)):
            regs.action_set_done()
            session.with_user(self.training_user).action_his_mark_done()
        Report = type(self.env["ir.actions.report"])
        original = Report._render_qweb_pdf

        def render(report, report_ref, res_ids=None, data=None):
            if res_ids and first.id in res_ids:
                raise OSError("wkhtmltopdf down")
            return original(report, report_ref, res_ids=res_ids, data=data)

        Plan = self.env["his.hr.training.plan"]
        Plan._cron_his_training(now=datetime(2027, 3, 24, 7, 0))
        with patch.object(Report, "_render_qweb_pdf", render):
            Plan._cron_his_training(now=datetime(2027, 3, 25, 7, 0))
        self.assertFalse(first.his_report_attachment_id)
        self.assertTrue(second.his_report_attachment_id)

    def third_emp(self):
        return self.env["hr.employee"].create({"name": "Nadia Troisieme", "parent_id": self.manager_emp.id})
