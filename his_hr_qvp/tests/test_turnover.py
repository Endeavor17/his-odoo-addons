from datetime import date, datetime

from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisQvpCase


@tagged("post_install", "-at_install")
class TestTurnover(HisQvpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Une societe a part : un jeu de donnees connu, calculable a la main.
        cls.co = cls.env["res.company"].create({"name": "Turnover (test)"})
        # Les comptes RH du test travaillent dans cette societe (les rapports suivent leur societe).
        for user in (cls.talent_user, cls.director_user, cls.head_user, cls.manager_user, cls.admin_user):
            user.company_ids = [(4, cls.co.id)]
        cls.dept_t = cls.env["hr.department"].create({"name": "Scolarite (test)", "company_id": cls.co.id})
        Employee = cls.env["hr.employee"]
        cls.staff = Employee.browse()
        for i in range(10):
            cls.staff |= Employee.create(
                {
                    "name": "T%s" % i,
                    "company_id": cls.co.id,
                    "department_id": cls.dept_t.id,
                    "contract_date_start": "2026-01-01",
                    "wage": 80000,
                }
            )
        cls.leaver = cls.staff[0]
        Employee.create({"name": "Hire", "company_id": cls.co.id, "contract_date_start": "2027-03-01"})
        cls.departure = cls.env["his.hr.departure"].create(
            {
                "employee_id": cls.leaver.id,
                "reason": "resignation",
                "effective_date": "2027-02-15",
                "resignation_received_on": "2027-01-15",
                "exit_reason_id": cls.env.ref("his_hr_qvp.exit_reason_qvp").id,
            }
        )
        cls.departure.sudo().state = "effective"
        event = cls.env["event.event"].create(
            {"name": "Past training", "date_begin": datetime(2026, 6, 1, 8), "date_end": datetime(2026, 6, 1, 16)}
        )
        reg = cls.env["event.registration"].create(
            {"event_id": event.id, "partner_id": cls.leaver.work_contact_id.id, "his_employee_id": cls.leaver.id}
        )
        reg.sudo().his_cost_share = 30000
        cls.Report = cls.env["his.hr.turnover.report"]

    def _line(self, report, dimension):
        return report.line_ids.filtered(lambda ln: ln.dimension == dimension)

    def test_turnover_known_dataset(self):
        hiring = self._hiring(start=False)
        hiring.sudo().write({"his_recruitment_cost": 50000, "his_replaced_employee_id": self.leaver.id})
        report = self.Report._his_generate(self.co, 2027, 1)
        self.assertEqual(
            (report.headcount_start, report.headcount_end, report.headcount_avg, report.departures, report.rate),
            (10, 10, 10, 1, 10.0),
        )
        self.assertEqual(self._line(report, "reason").label, "Resignation")
        self.assertEqual(self._line(report, "exit_reason").label, "Quality of work life")
        dept = self._line(report, "department")
        self.assertEqual((dept.label, dept.headcount, dept.rate), ("Scolarite (test)", 9.5, 10.53))
        self.assertEqual(self._line(report, "band").label, "1-3 years")
        cost = report.cost_ids
        self.assertEqual(
            (cost.training_cost, cost.recruitment_cost, cost.replacement_estimate, cost.total), (30000, 50000, 0, 80000)
        )
        self.assertTrue(report.factor_missing)
        self.assertTrue(
            self.env["ir.attachment"].search([("res_model", "=", report._name), ("res_id", "=", report.id)])
        )
        self.assertTrue(report.activity_ids.filtered(lambda a: a.user_id == self.director_user))

    def test_factor_set_adds_replacement(self):
        self.env["ir.config_parameter"].sudo().set_param("his_hr.turnover_replacement_factor", "3")
        report = self.Report._his_generate(self.co, 2027, 1)
        self.assertFalse(report.factor_missing)
        self.assertEqual(report.cost_ids.replacement_estimate, 240000)

    def test_generated_once_by_cron(self):
        self.Report._his_cron_generate(date(2027, 4, 2))
        self.Report._his_cron_generate(date(2027, 4, 3))
        self.Report._his_cron_generate(date(2027, 4, 20))
        self.assertEqual(self.Report.search_count([("company_id", "=", self.co.id), ("year", "=", 2027)]), 1)

    def test_q4_year_lines(self):
        report = self.Report._his_generate(self.co, 2026, 4)
        year = self._line(report, "year")
        self.assertEqual((year.label, year.departures), ("2026", 0))
        self.assertFalse(self._line(self.Report._his_generate(self.co, 2027, 1), "year"))

    def test_director_accepts_action_creates_development_action(self):
        report = self.Report._his_generate(self.co, 2027, 1).with_user(self.talent_user)
        report.write(
            {
                "analysis": "<p>One departure for quality of work life.</p>",
                "action_ids": [
                    (
                        0,
                        0,
                        {
                            "description": "Coach the Scolarite manager",
                            "owner_id": self.head_user.id,
                            "employee_id": self.staff[1].id,
                        },
                    ),
                    (0, 0, {"description": "Exit interviews every month", "owner_id": self.talent_user.id}),
                ],
            }
        )
        coach, interviews = report.action_ids.sorted("id")
        with self.assertRaises(AccessError):
            coach.with_user(self.talent_user).action_accept()
        coach.with_user(self.director_user).action_accept()
        interviews.with_user(self.director_user).action_reject()
        self.assertEqual((coach.state, interviews.state), ("accepted", "rejected"))
        self.assertEqual(coach.development_action_id.origin, "quarterly")
        coach.with_user(self.head_user).action_done()
        self.assertEqual(coach.state, "done")

    def test_manager_cannot_read_report(self):
        report = self.Report._his_generate(self.co, 2027, 1)
        with self.assertRaises(AccessError):
            report.with_user(self.manager_user).read(["rate"])
        self.env.invalidate_all()
        self.assertEqual(report.with_user(self.director_user).read(["rate"])[0]["rate"], 10.0)

    def test_vacataire_not_in_headcount(self):
        from datetime import date

        teacher = self.env["hr.employee"].create(
            {
                "name": "Vacataire (turnover)",
                "company_id": self.co.id,
                "contract_date_start": "2026-01-01",
                "contract_type_id": self.env.ref("his_hr_base.contract_type_dz_vacataire").id,
            }
        )
        present = self.Report._his_present(self.co, date(2027, 2, 1))
        self.assertTrue(present, "the staff of the company are counted")
        self.assertNotIn(teacher, present)

    def test_vacataire_departure_not_counted(self):
        teacher = self.env["hr.employee"].create(
            {
                "name": "Vacataire parti (turnover)",
                "company_id": self.co.id,
                "contract_date_start": "2026-01-01",
                "contract_type_id": self.env.ref("his_hr_base.contract_type_dz_vacataire").id,
            }
        )
        departure = self.env["his.hr.departure"].create(
            {
                "employee_id": teacher.id,
                "reason": "resignation",
                "effective_date": "2027-02-20",
                "resignation_received_on": "2027-01-20",
            }
        )
        departure.sudo().state = "effective"
        report = self.Report._his_generate(self.co, 2027, 1)
        self.assertEqual((report.headcount_avg, report.departures), (10, 1))
