"""Le monde des tests QVP : celui de la mobilite (fige au 9 mars 2027), les
campagnes allumees, et de quoi repondre au questionnaire comme un salarie."""

from datetime import date

from odoo.addons.his_hr_mobility.tests.common import HisMobilityCase

MARCH = date(2027, 3, 1)


class HisQvpCase(HisMobilityCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write({"his_hr_qvp_enabled": True, "his_hr_retention_enabled": True})
        cls.survey = cls.env.ref("his_hr_qvp.survey_qvp")
        cls.q_intention = cls.env.ref("his_hr_qvp.qvp_q_intention")
        cls.q_comment = cls.env.ref("his_hr_qvp.qvp_q_comment")
        cls.Campaign = cls.env["his.hr.qvp.campaign"]
        cls.Answer = cls.env["his.hr.qvp.answer"]

    def _staff(self, count, department, prefix="Staff"):
        """Des salaries avec compte, sous la responsable du socle."""
        Users = self.env["res.users"].with_context(no_reset_password=True)
        employees = self.env["hr.employee"]
        for i in range(count):
            login = "%s.%s.%s@his.test" % (prefix.lower(), department.id, i)
            user = Users.create(
                {
                    "name": "%s %s" % (prefix, i),
                    "login": login,
                    "email": login,
                    "group_ids": [(6, 0, self.env.ref("his_hr_leave.group_hr_employee").ids)],
                }
            )
            employees |= self.env["hr.employee"].create(
                {
                    "name": user.name,
                    "user_id": user.id,
                    "department_id": department.id,
                    "parent_id": self.manager_emp.id,
                    "contract_date_start": "2025-01-01",
                }
            )
        return employees

    def _campaign(self, employees=None, month=MARCH):
        campaign = self.Campaign._his_create(self.env.company, month, month)
        campaign._his_open(employees)
        return campaign

    def _answer_of(self, campaign, employee):
        return self.Answer.search([("campaign_id", "=", campaign.id), ("employee_id", "=", employee.id)])

    def _reply(self, answer, value=5, intention=None, comment=None):
        inp = answer.sudo().user_input_id
        for question in self.survey.question_ids.filtered(lambda q: q.question_type == "simple_choice"):
            score = intention if (question == self.q_intention and intention) else value
            choice = question.suggested_answer_ids.filtered(lambda a, s=score: a.answer_score == s)
            inp._save_lines(question, choice.id)
        if comment:
            inp._save_lines(self.q_comment, comment)
        inp._mark_done()
        return answer
