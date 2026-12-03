"""Constats de la relecture finale de la PR 3 (C1, I1-I3, M1-M6)."""

from datetime import date
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from .common import HisQvpCase


@tagged("post_install", "-at_install")
class TestReviewFixes(HisQvpCase):
    def _red_team(self, department, value=2, month=None):
        team = self._staff(5, department, prefix="Red%s" % department.id)
        campaign = self._campaign(team, month=month or date(2027, 3, 1))
        for emp in team:
            self._reply(self._answer_of(campaign, emp), value=value)
        campaign._his_close()
        return campaign

    def test_c1_survey_type_cannot_be_flipped(self):
        """C1 : changer le type du questionnaire QVP ouvrirait toutes les reponses aux equipes Sondages."""
        for groups in ("survey.group_survey_user", "survey.group_survey_manager"):
            user = new_test_user(self.env, login="flip.%s" % groups, groups="base.group_user," + groups)
            survey = self.survey.with_user(user)
            with self.assertRaises(AccessError):
                survey.write({"survey_type": "custom"})
            with self.assertRaises(AccessError):
                survey.unlink()
        self.assertEqual(self.survey.survey_type, "his_qvp")

    def test_i1_red_team_task_on_the_result(self):
        """I1 : la tache de formation managériale ne s'affiche pas sur le departement, lu par tous."""
        campaign = self._red_team(self.dept_b)
        self.assertFalse(self.dept_b.activity_ids)
        result = self.env["his.hr.qvp.team.result"].search([("campaign_id", "=", campaign.id)])
        self.assertTrue(result.activity_ids.filtered(lambda a: a.user_id == self.training_user))
        self.env.invalidate_all()
        self.assertEqual(result.with_user(self.training_user).read(["colour"])[0]["colour"], "red")
        green = self._red_team(self.dept_a, value=5, month=date(2027, 4, 1))
        green_result = self.env["his.hr.qvp.team.result"].search(
            [("campaign_id", "=", green.id), ("department_id", "=", self.dept_a.id)]
        )
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            green_result.with_user(self.training_user).read(["score"])
        # La Responsable RH (qui a aussi la formation) garde toute la vue.
        self.assertEqual(green_result.with_user(self.head_user).read(["colour"])[0]["colour"], "green")

    def test_i2_reports_check_access(self):
        """I2 : un PDF demande par son identifiant ne lit pas en sudo ce que l'appelant ne lit pas."""
        Report = self.env["ir.actions.report"]
        turnover = self.env["his.hr.turnover.report"]._his_generate(self.env.company, 2026, 4)
        with self.assertRaises(AccessError):
            Report.with_user(self.employee_user)._render_qweb_pdf("his_hr_qvp.report_turnover", turnover.ids)
        mobility = self._approved()
        outsider = new_test_user(self.env, login="outsider.qvp", groups="base.group_user")
        with self.assertRaises(AccessError):
            Report.with_user(outsider)._render_qweb_pdf("his_hr_mobility.report_mobility_amendment", mobility.ids)

    def test_i3_turnover_cron_per_company(self):
        """I3 : une societe en erreur ne bloque pas les autres ; une societe vide n'a pas de rapport ;
        le rapport manquant est rattrape pendant le premier mois du trimestre."""
        Report = self.env["his.hr.turnover.report"]
        bad = self.env["res.company"].create({"name": "Broken (test)"})
        self.env["hr.employee"].create({"name": "B", "company_id": bad.id, "contract_date_start": "2026-01-01"})
        empty = self.env["res.company"].create({"name": "Empty (test)"})
        original = type(Report)._his_generate

        def flaky(self, company, year, quarter):
            if company == bad:
                raise ValueError("wkhtmltopdf")
            return original(self, company, year, quarter)

        with patch.object(type(Report), "_his_generate", flaky):
            Report._his_cron_generate(date(2027, 4, 20))
        self.assertTrue(
            Report.search([("company_id", "=", self.env.company.id), ("year", "=", 2027), ("quarter", "=", 1)])
        )
        self.assertFalse(Report.search([("company_id", "in", (bad | empty).ids)]))
        Report._his_cron_generate(date(2027, 5, 10))
        self.assertFalse(Report.search([("company_id", "=", bad.id)]), "past the first month: no late backfill")

    def test_m1_no_participation_notice(self):
        """M1 : un abonne au questionnaire n'apprend pas qui a repondu."""
        follower = new_test_user(self.env, login="follower.qvp", groups="base.group_user,survey.group_survey_manager")
        self.survey.message_subscribe(
            partner_ids=follower.partner_id.ids,
            subtype_ids=self.env.ref("survey.mt_survey_survey_user_input_completed").ids,
        )
        campaign = self._campaign(self.employee)
        answer = self._answer_of(campaign, self.employee)
        self._reply(answer)
        notices = self.env["mail.message"].search(
            [("model", "=", "survey.user_input"), ("res_id", "=", answer.sudo().user_input_id.id)]
        )
        self.assertFalse(notices.filtered(lambda m: "participated" in (m.body or "")))

    def test_m2_archived_without_departure_not_counted(self):
        co = self.env["res.company"].create({"name": "Archive (test)"})
        Employee = self.env["hr.employee"]
        kept = Employee.create({"name": "K", "company_id": co.id, "contract_date_start": "2026-01-01"})
        gone = Employee.create({"name": "G", "company_id": co.id, "contract_date_start": "2026-01-01"})
        gone.action_archive()
        present = self.env["his.hr.turnover.report"]._his_present(co, date(2027, 1, 1))
        self.assertEqual(present, kept)

    def test_m3_frozen_fields(self):
        case = self.env["his.hr.retention.case"].with_user(self.talent_user).create({"employee_id": self.employee.id})
        with self.assertRaises(UserError):
            case.write({"employee_id": self.teacher.id})
        case.write(
            {
                "interview_date": date(2027, 3, 10),
                "summary": "Fine.",
                "solution_ids": [(0, 0, {"kind": "coaching", "description": "Coaching"})],
            }
        )
        done = self.env["his.hr.development.action"].create(
            {"employee_id": self.employee.id, "kind": "other", "name": "Old", "owner_id": self.talent_user.id}
        )
        done.action_done()
        with self.assertRaises(UserError):
            case.solution_ids.write({"development_action_id": done.id})
        report = self.env["his.hr.turnover.report"]._his_generate(self.env.company, 2026, 4).with_user(self.talent_user)
        report.write({"action_ids": [(0, 0, {"description": "Exit interviews", "owner_id": self.talent_user.id})]})
        report.action_ids.with_user(self.director_user).action_accept()
        with self.assertRaises(UserError):
            report.action_ids.with_user(self.talent_user).unlink()

    def test_m4_factor_with_decimal_comma(self):
        self.env["ir.config_parameter"].sudo().set_param("his_hr.turnover_replacement_factor", "1,5")
        self.assertEqual(self.env["his.hr.turnover.report"]._his_factor(), 1.5)

    def test_m6_no_reminder_after_close(self):
        campaign = self.Campaign._his_create(self.env.company, date(2027, 3, 1), date(2027, 3, 28))
        campaign._his_open(self.employee)
        self.Campaign._cron_his_qvp(today=date(2027, 4, 5))
        self.assertEqual((campaign.state, campaign.reminded), ("closed", False))
        reminders = self.env["mail.message"].search(
            [("model", "=", campaign._name), ("res_id", "=", campaign.id), ("subject", "ilike", "Reminder")]
        )
        self.assertFalse(reminders)
