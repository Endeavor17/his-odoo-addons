"""Le monde des tests GPEC : celui de l'evaluation annuelle (fige au 9 mars 2027)
plus un poste tenu par Sara, avec une competence exigee."""

from odoo.addons.his_hr_evaluation.tests.common import HisEvaluationCase


class HisGpecCase(HisEvaluationCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.job_g = cls.env["hr.job"].create({"name": "Analyst (gpec test)", "department_id": cls.dept_a.id})
        cls.job_g.job_skill_ids = [
            (0, 0, {"skill_type_id": cls.stype.id, "skill_id": cls.skill_a.id, "skill_level_id": cls.levels[80].id})
        ]
        cls.employee.job_id = cls.job_g
        cls.Sheet = cls.env["his.hr.job.sheet"]

    def _first_sheet(self, **kw):
        vals = {"job_id": self.job_g.id, "missions": "<p>Count things</p>", "autonomy": "own_tasks"}
        vals.update(kw)
        return self.Sheet.with_user(self.talent_user).create(vals)

    # --- Campagne GPEC -----------------------------------------------------------

    def _ev(self, employee, rating="3", incentive=None, renewal=None, state="shared", comment=None):
        """Une evaluation validee montee a la main (2027), avec sa partie confidentielle."""
        evaluator = self.director_user if employee.user_id == self.head_user else None
        ev = self._evaluation(state, employee=employee, evaluator=evaluator)
        ev.sudo().overall_rating = rating
        ev.private_id.sudo().write(
            {
                "incentive": incentive,
                "incentive_comment": comment,
                "renewal": renewal,
                "renewal_comment": comment,
            }
        )
        return ev

    def _gpec(self, **kw):
        eval_campaign = self.Campaign.sudo().search([("year", "=", 2027)], limit=1) or self._campaign()
        vals = {
            "year": 2027,
            "evaluation_campaign_id": eval_campaign.id,
            "calibration_deadline": "2027-05-15",
            "validation_deadline": "2027-05-31",
            "decision_deadline": "2027-06-15",
        }
        vals.update(kw)
        return self.env["his.hr.gpec.campaign"].sudo().create(vals)

    def _prepared(self, **kw):
        gpec = self._gpec(**kw)
        gpec.with_user(self.talent_user).action_prepare()
        return gpec

    def _review(self, gpec, employee):
        return gpec.sudo().review_ids.filtered(lambda r: r.employee_id == employee)

    def _emp_of(self, user):
        return self.env["hr.employee"].sudo().search([("user_id", "=", user.id)], limit=1)

    def _fill(self, gpec, potential="medium"):
        for review in gpec.sudo().review_ids:
            review.potential = potential

    def _sheet(self, gpec, dept=None, kind="department"):
        return gpec.sudo().sheet_ids.filtered(lambda s: s.kind == kind and (not dept or s.department_id == dept))

    def _to_step(self, sheet, step):
        """Fait avancer une fiche par ses boutons, avec les bons acteurs."""
        talent = self.director_user if sheet.director_run else self.talent_user
        head = self.director_user if sheet.director_run else self.head_user
        if sheet.state == "prepare" and step != "prepare":
            self._as(sheet, talent).action_ready()
        if sheet.state == "calibration" and step not in ("prepare", "calibration"):
            sheet.sudo().calibration_date = "2027-05-10"
            self._as(sheet, talent).action_submit()
        if sheet.state == "validation" and step in ("decision", "done"):
            self._as(sheet, head).action_validate()
        return sheet
