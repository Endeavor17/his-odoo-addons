from datetime import date

from odoo.tests import tagged

from .common import HisGpecCase


@tagged("post_install", "-at_install")
class TestTable(HisGpecCase):
    def _line(self, gpec, sheet=None):
        sheet = sheet or self._sheet(gpec, self.dept_a)
        return sheet.sudo().table_line_ids.filtered(lambda line: line.job_id == self.job_g)

    def test_counts(self):
        second = self.env["hr.employee"].create(
            {
                "name": "Nadia Second",
                "department_id": self.dept_a.id,
                "job_id": self.job_g.id,
                "birthday": date(1967, 9, 1),
            }
        )
        self.employee.department_id = self.dept_a
        self._give_skills(self.employee, a=60, b=30)
        self.env["his.hr.departure"].sudo().create(
            {"employee_id": second.id, "reason": "other", "effective_date": date(2027, 6, 1)}
        )
        self.env["his.hr.headcount.plan"].sudo().create({"year": 2028, "job_id": self.job_g.id, "planned": 3})
        self._ev(self.employee, rating="4")
        gpec = self._prepared()
        self._review(gpec, self.employee).potential = "high"
        gpec.with_user(self.talent_user).action_refresh_table()
        line = self._line(gpec)
        self.assertEqual(
            (
                line.headcount,
                line.planned_next,
                line.dep_departure,
                line.dep_retirement,
                line.departures,
                line.gaps,
                line.cat_star,
            ),
            (2, 3, 1, 1, 1, 1, 1),
        )

    def test_non_renewal_counted_proposed_then_rejected(self):
        self.employee.sudo().contract_date_end = "2027-12-31"
        self._ev(self.employee, renewal="end")
        gpec = self._prepared()
        gpec.with_user(self.talent_user).action_refresh_table()
        self.assertEqual(self._line(gpec).dep_non_renewal, 1)
        review = self._review(gpec, self.employee)
        review.action_ids.decision = "rejected"
        sheet = review.sheet_id
        sheet.state = "done"
        self.env["his.hr.gpec.table.line"]._his_build(sheet)
        self.assertEqual(self._line(gpec).dep_non_renewal, 0)

    def test_gap_unknown_not_counted(self):
        self.employee.job_id = self.env["hr.job"].create(
            {"name": "No skills (gpec table)", "department_id": self.dept_a.id}
        )
        self._ev(self.employee)
        gpec = self._prepared()
        gpec.with_user(self.talent_user).action_refresh_table()
        line = self._sheet(gpec, self.dept_a).table_line_ids.filtered(lambda line: line.job_id == self.employee.job_id)
        self.assertEqual((line.headcount, line.gaps), (1, 0))
