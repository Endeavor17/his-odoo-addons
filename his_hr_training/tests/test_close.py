from datetime import datetime

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import PDF64, HisTrainingCase


@tagged("post_install", "-at_install")
class TestClose(HisTrainingCase):
    def _confirmed(self, employees):
        session = self._ready()
        regs = self.env["event.registration"]
        for emp in employees:
            regs |= self._register(session, emp)
        regs.with_user(self.manager_user).action_his_confirm()
        self._confirm_order(self._order(session))
        self.assertEqual(session.his_training_state, "confirmed")
        return session, regs

    def _done(self, attended, absent=()):
        session, regs = self._confirmed(list(attended) + list(absent))
        for reg in regs.filtered(lambda r: r.his_employee_id in attended):
            reg.action_set_done()
        session.with_user(self.training_user).action_his_mark_done()
        return session, regs

    def _notified(self, record, partner):
        return self.env["mail.message"].search_count(
            [
                ("model", "=", record._name),
                ("res_id", "=", record.id),
                ("message_type", "=", "user_notification"),
                ("partner_ids", "in", partner.ids),
            ]
        )

    def _answer(self, reg, score):
        answer = reg.sudo().his_evaluation_input_id
        for question in answer.survey_id.question_ids:
            if question.question_type == "simple_choice":
                choice = question.suggested_answer_ids.filtered(lambda a: a.answer_score == score)
                answer._save_lines(question, choice.id)
            else:
                answer._save_lines(question, "Great trainer %s" % score)
        answer._mark_done()

    def test_attendance_writes_history_and_closes_needs(self):
        session, regs = self._confirmed([self.employee])
        need = self.env["his.hr.training.need"].create({"name": "Excel", "employee_id": self.employee.id})
        regs.his_need_ids = need
        regs.action_set_done()
        line = self.env["hr.resume.line"].search(
            [("employee_id", "=", self.employee.id), ("event_id", "=", session.id)]
        )
        self.assertEqual(len(line), 1)
        self.assertEqual(need.state, "done")

    def test_no_show_flagged_and_manager_told(self):
        session, regs = self._done([self.employee], [self.teacher])
        tarek = regs.filtered(lambda r: r.his_employee_id == self.teacher)
        self.assertEqual(session.his_training_state, "done")
        self.assertTrue(tarek.his_no_show)
        self.assertFalse((regs - tarek).his_no_show)
        self.assertEqual(self._notified(tarek, self.manager_user.partner_id), 1)

    def test_no_show_on_leave_not_reported(self):
        leave_type = self.env["hr.leave.type"].create({"name": "Test leave", "requires_allocation": False})
        leave = self.env["hr.leave"].create(
            {
                "employee_id": self.teacher.id,
                "holiday_status_id": leave_type.id,
                "request_date_from": "2027-03-23",
                "request_date_to": "2027-03-23",
            }
        )
        leave.sudo()._action_validate()
        self.assertEqual(leave.state, "validate")
        _session, regs = self._done([self.employee], [self.teacher])
        tarek = regs.filtered(lambda r: r.his_employee_id == self.teacher)
        self.assertTrue(tarek.his_no_show)
        self.assertEqual(self._notified(tarek, self.manager_user.partner_id), 0)

    def test_evaluation_sent_day_after(self):
        session, regs = self._done([self.employee], [self.teacher])
        Plan = self.env["his.hr.training.plan"]
        Plan._cron_his_training(now=datetime(2027, 3, 23, 18, 0))
        self.assertFalse(session.his_evaluations_sent)
        Plan._cron_his_training(now=datetime(2027, 3, 24, 7, 0))
        self.assertTrue(session.his_evaluations_sent)
        sara = regs.filtered(lambda r: r.his_employee_id == self.employee)
        self.assertTrue(sara.his_evaluation_input_id)
        self.assertEqual(sara.his_evaluation_input_id.survey_id, session.his_evaluation_survey_id)
        self.assertFalse((regs - sara).his_evaluation_input_id)

    def test_report_figures(self):
        session, regs = self._done([self.employee, self.teacher], [self.third_emp()])
        Plan = self.env["his.hr.training.plan"]
        Plan._cron_his_training(now=datetime(2027, 3, 24, 7, 0))
        attended = regs.filtered(lambda r: r.state == "done")
        self._answer(attended[0], 5)
        self._answer(attended[1], 3)
        data = session._his_report_data()
        self.assertAlmostEqual(data["attendance_rate"], 66.67, places=2)
        self.assertEqual(data["response_rate"], 100.0)
        self.assertEqual([round(avg, 2) for _title, avg in data["questions"]], [4.0] * 5)
        self.assertEqual(data["score"], 80.0)
        self.assertEqual(len(data["comments"]), 2)
        Plan._cron_his_training(now=datetime(2027, 3, 24, 8, 0))
        self.assertTrue(session.his_report_file_name)
        # Remarques libres des participants : ni le PDF ni la piece jointe ne sont lisibles d'un salarie.
        self.assertTrue(session.with_user(self.director_user).his_report_file)
        with self.assertRaises(AccessError):
            session.with_user(self.employee_user).read(["his_report_file"])
        self.assertFalse(
            self.env["ir.attachment"]
            .with_user(self.employee_user)
            .search([("res_model", "=", "event.event"), ("res_id", "=", session.id)])
        )
        with self.assertRaisesRegex(AccessError, "not allowed to print"):
            self.env["ir.actions.report"].with_user(self.employee_user)._render_qweb_html(
                "his_hr_training.report_training_evaluation", session.ids
            )
        head_acts = session.sudo().activity_ids.filtered(lambda a: a.user_id == self.head_user)
        self.assertEqual(len(head_acts), 1)
        self.assertEqual(self._notified(session, self.director_user.partner_id), 1)

    def test_report_waits_then_due(self):
        session, _regs = self._done([self.employee])
        Plan = self.env["his.hr.training.plan"]
        Plan._cron_his_training(now=datetime(2027, 3, 24, 7, 0))
        Plan._cron_his_training(now=datetime(2027, 3, 24, 8, 0))
        self.assertFalse(session.his_report_file_name)
        Plan._cron_his_training(now=datetime(2027, 3, 25, 7, 0))
        self.assertTrue(session.his_report_file_name)

    def test_certificate_filed_visible_to_employee(self):
        session, regs = self._done([self.employee])
        regs.write({"his_certificate_file": PDF64, "his_certificate_name": "attestation.pdf"})
        doc = regs.his_certificate_doc_id
        self.assertEqual(doc.type_id, self.env.ref("his_hr_training.doc_type_training_certificate"))
        self.assertEqual(doc.employee_id, self.employee)
        doc.with_user(self.employee_user).read(["file_name"])
        line = self.env["hr.resume.line"].search(
            [("employee_id", "=", self.employee.id), ("event_id", "=", session.id)]
        )
        self.assertEqual(line.his_certificate_doc_id, doc)
        regs.write({"his_certificate_file": PDF64, "his_certificate_name": "attestation-v2.pdf"})
        self.assertEqual(regs.his_certificate_doc_id, doc)
        self.assertEqual(doc.file_name, "attestation-v2.pdf")

    def test_close_requirements_and_cost_share(self):
        session, regs = self._done([self.employee, self.teacher])
        with self.assertRaises(UserError):
            session.with_user(self.training_user).action_his_close()
        Plan = self.env["his.hr.training.plan"]
        Plan._cron_his_training(now=datetime(2027, 3, 24, 7, 0))
        Plan._cron_his_training(now=datetime(2027, 3, 25, 7, 0))
        self.assertTrue(session.his_report_file_name)
        with self.assertRaises(UserError):
            session.with_user(self.training_user).action_his_close()
        regs[0].write({"his_certificate_file": PDF64, "his_certificate_name": "a.pdf"})
        regs[1].his_no_certificate = True
        session.with_user(self.training_user).action_his_close()
        self.assertEqual(session.his_training_state, "closed")
        self.assertTrue(session.his_order_id.his_service_done_on)
        self.assertEqual(regs.mapped("his_cost_share"), [25000.0, 25000.0])

    def test_cron_idempotent(self):
        session, _regs = self._done([self.employee])
        Plan = self.env["his.hr.training.plan"]
        for hour in (7, 8, 9):
            Plan._cron_his_training(now=datetime(2027, 3, 24, hour, 0))
        answers = self.env["survey.user_input"].search([("survey_id", "=", session.his_evaluation_survey_id.id)])
        self.assertEqual(len(answers), 1)
        for hour in (7, 8):
            Plan._cron_his_training(now=datetime(2027, 3, 25, hour, 0))
        reports = self.env["ir.attachment"].search(
            [("res_model", "=", "event.event"), ("res_id", "=", session.id), ("res_field", "=", "his_report_file")]
        )
        self.assertEqual(len(reports), 1)

    def test_attendance_sheet_renders_survey_link(self):
        session, _regs = self._confirmed([self.employee])
        html = self.env["ir.actions.report"]._render_qweb_html(
            "his_hr_training.report_training_attendance_main", session.ids
        )[0]
        self.assertIn(b"Sara", html)
        self.assertIn(session.his_evaluation_survey_id.access_token.encode(), html)

    def third_emp(self):
        return self.env["hr.employee"].create({"name": "Nadia Troisieme", "parent_id": self.manager_emp.id})

    def test_rapport_sans_reponse_n_affiche_pas_zero(self):
        """Audit UX RH, bug 14 : « Satisfaction globale 0.0 % » quand personne n'a repondu."""
        session, _regs = self._done([self.employee])
        Plan = self.env["his.hr.training.plan"]
        Plan._cron_his_training(now=datetime(2027, 3, 24, 7, 0))
        data = session._his_report_data()
        self.assertIsNone(data["score"])
        self.assertTrue(data["questions"])
        self.assertTrue(all(avg is None for _title, avg in data["questions"]))
        html = self.env["ir.actions.report"]._render_qweb_html(
            "his_hr_training.report_training_evaluation_main", session.ids
        )[0]
        self.assertIn(b"No answer", html)
