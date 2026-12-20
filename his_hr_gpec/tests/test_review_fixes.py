"""Revue finale (Opus) : chaque constat reproduit avant correction."""

from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisGpecCase


@tagged("post_install", "-at_install")
class TestReviewFixes(HisGpecCase):
    def _setup(self, incentive="financial", renewal="end"):
        self.employee.sudo().contract_date_end = "2027-12-31"
        self._ev(self.employee, incentive=incentive, renewal=renewal)
        self.gpec = self._prepared()
        self.review = self._review(self.gpec, self.employee)
        self.sheet = self.review.sheet_id
        return self.review

    # C1 : les sous-listes passent par l'ecriture du parent (client web).
    def test_c1_talent_adds_action_through_review(self):
        review = self._setup()
        self._as(review, self.talent_user).write({"action_ids": [(0, 0, {"kind": "coaching", "name": "Coach (form)"})]})
        self.assertIn("coaching", review.action_ids.mapped("kind"))

    def test_c1_director_decides_line_through_review(self):
        review = self._setup()
        self._fill(self.gpec)
        self._to_step(self.sheet, "decision")
        line = review.action_ids[:1]
        self._as(review, self.director_user).write({"action_ids": [(1, line.id, {"decision": "rejected"})]})
        self.assertEqual(line.decision, "rejected")

    def test_c1_director_adds_decision_through_sheet(self):
        self._setup()
        self._fill(self.gpec)
        self._to_step(self.sheet, "decision")
        self._as(self.sheet, self.director_user).write(
            {"decision_ids": [(0, 0, {"kind": "other", "name": "Plan (form)"})]}
        )
        self.assertEqual(self.sheet.decision_ids.name, "Plan (form)")

    def test_c1_parent_write_keeps_line_guards(self):
        review = self._setup()
        with self.assertRaises(AccessError):
            self._as(review, self.manager_user).write({"action_ids": [(0, 0, {"kind": "coaching", "name": "x"})]})

    # C2 : la tache de motivation ne se voit pas du responsable.
    def test_c2_incentive_task_hidden_from_manager(self):
        self._setup()
        self._fill(self.gpec)
        self._to_step(self.sheet, "decision")
        self._as(self.sheet, self.director_user).action_approve_all()
        self._as(self.sheet, self.director_user).action_decide()
        acts = self.env["mail.activity"].sudo().search([("summary", "ilike", "incentive")])
        self.assertEqual(acts.user_id, self.head_user)
        self.assertNotEqual(acts.res_model, "his.hr.gpec.sheet")
        self.env.invalidate_all()
        seen = self.env["mail.activity"].with_user(self.manager_user).search([("id", "in", acts.ids)])
        self.assertFalse(seen)
        self.assertFalse(self.sheet.sudo().message_ids.filtered(lambda m: "ncentive" in (m.body or "")))

    # I1 : la decision de non-renouvellement n'est pas lisible du responsable.
    def test_i1_non_renewal_flag_hidden(self):
        self._setup()
        self.sheet.state = "done"
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self.review.with_user(self.manager_user).read(["non_renewal_approved"])

    # I2 : pas de categorie tiree d'une fiche du Directeur.
    def test_i2_previous_category_respects_rules(self):
        head_emp = self._emp_of(self.head_user)
        eval26 = self._campaign(year=2026)
        g26 = self._gpec(year=2026, evaluation_campaign_id=eval26.id)
        hr26 = g26._his_sheet_for("hr", False)
        self.env["his.hr.gpec.review"].sudo().create(
            {
                "campaign_id": g26.id,
                "sheet_id": hr26.id,
                "employee_id": self.employee.id,
                "category_id": self.env.ref("his_hr_gpec.category_solid").id,
            }
        )
        review = self._setup()
        self.assertFalse(self._as(review, self.talent_user).previous_category_id)
        self.assertTrue(self._as(review, self.director_user).previous_category_id)
        self.assertTrue(head_emp)

    def test_i2_mobility_category_respects_rules(self):
        head_emp = self._emp_of(self.head_user)
        self._ev(head_emp)
        gpec = self._prepared()
        review = self._review(gpec, head_emp)
        review.potential = "high"
        review.sheet_id.state = "done"
        req = (
            self.env["his.hr.mobility.request"]
            .sudo()
            .create({"employee_id": head_emp.id, "kind": "transfer", "target_department_id": self.dept_b.id})
        )
        self.assertFalse(self._as(req, self.talent_user).his_gpec_category_id)
        self.assertTrue(self._as(req, self.director_user).his_gpec_category_id)

    # I3 : preparer n'abonne personne.
    def test_i3_prepare_subscribes_nobody(self):
        self._ev(self._emp_of(self.head_user))
        gpec = self._prepared()
        hr = self._sheet(gpec, kind="hr")
        partner = self.talent_user.partner_id
        self.assertNotIn(partner, hr.message_partner_ids)
        self.assertNotIn(partner, gpec.sudo().review_ids.message_partner_ids)

    # I4 : gardes des lignes d'action.
    def test_i4_create_cannot_preset_decision(self):
        review = self._setup()
        with self.assertRaises(AccessError):
            self.env["his.hr.gpec.action"].with_user(self.talent_user).create(
                {"review_id": review.id, "kind": "coaching", "name": "x", "decision": "approved"}
            )

    def test_i4_cannot_move_line_to_another_review(self):
        review = self._setup()
        self._ev(self.other_emp)
        self.gpec.with_user(self.talent_user).action_prepare()
        other = self._review(self.gpec, self.other_emp)
        line = (
            self.env["his.hr.gpec.action"]
            .with_user(self.talent_user)
            .create({"review_id": review.id, "kind": "coaching", "name": "x"})
        )
        with self.assertRaises(AccessError):
            line.write({"review_id": other.id})

    def test_i4_lines_from_evaluation_not_deleted(self):
        review = self._setup()
        line = review.action_ids.filtered("from_evaluation")[:1]
        with self.assertRaises(AccessError):
            self._as(line, self.talent_user).unlink()

    # I5 : une preparation tardive ne touche pas une fiche avancee.
    def test_i5_late_prepare_skips_advanced_sheet(self):
        self._setup()
        self._fill(self.gpec)
        self._to_step(self.sheet, "decision")
        self.other_emp.department_id = self.dept_a
        self._ev(self.other_emp)
        self.gpec.with_user(self.talent_user).action_prepare()
        self.assertFalse(self._review(self.gpec, self.other_emp))

    # I6 : le responsable de plusieurs niveaux, ou rattache ailleurs.
    def test_i6_manager_of_parent_too(self):
        self.manager_emp.department_id = self.dept_a
        self.dept_a.parent_id = self.dept_b
        self.dept_b.manager_id = self.manager_emp
        self._ev(self.manager_emp)
        sheet = self._review(self._prepared(), self.manager_emp).sheet_id
        self.assertEqual(sheet.kind, "management")

    def test_i6_manager_recorded_in_other_department(self):
        self.manager_emp.department_id = self.dept_b
        self._ev(self.manager_emp)
        sheet = self._review(self._prepared(), self.manager_emp).sheet_id
        self.assertEqual(sheet.kind, "management")

    # Mineurs retenus.
    def test_m1_campaign_state_by_buttons_only(self):
        gpec = self._gpec()
        with self.assertRaises(AccessError):
            gpec.with_user(self.talent_user).write({"state": "closed"})
        gpec.with_user(self.talent_user).write({"decision_deadline": "2027-06-30"})

    def test_m4_old_non_renewal_not_shown(self):
        self._setup()
        self.review.non_renewal_approved = True
        self.sheet.state = "done"
        eval28 = self._campaign(year=2028)
        g28 = self._gpec(year=2028, evaluation_campaign_id=eval28.id)
        s28 = g28._his_sheet_for("department", self.dept_a.id)
        s28.state = "done"
        self.env["his.hr.gpec.review"].sudo().create(
            {"campaign_id": g28.id, "sheet_id": s28.id, "employee_id": self.employee.id}
        )
        cr = (
            self.env["his.hr.contract.review"]
            .sudo()
            .create({"employee_id": self.employee.id, "kind": "contract_end", "due_date": "2027-04-30"})
        )
        self.assertFalse(self._as(cr, self.head_user).his_gpec_non_renewal)

    def test_m5_current_job_sheet_not_rewritten(self):
        sheet = self._first_sheet()
        with self.assertRaises(AccessError):
            self._as(sheet, self.talent_user).write({"missions": "<p>rewrite</p>"})

    def test_m6_return_reasons_hidden_from_manager(self):
        self._setup()
        self.sheet.state = "calibration"
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self.sheet.with_user(self.manager_user).read(["return_reasons"])

    def test_m7_deleted_seed_category_does_not_break_the_table(self):
        self._setup()
        at_risk = self.env.ref("his_hr_gpec.category_at_risk")
        self.env["his.hr.gpec.grid"].sudo().search([("category_id", "=", at_risk.id)]).category_id = self.env.ref(
            "his_hr_gpec.category_solid"
        )
        at_risk.sudo().unlink()
        self.gpec.with_user(self.talent_user).action_refresh_table()
        self.assertTrue(self.sheet.table_line_ids)

    def test_m9_forms_load_for_talent_and_manager(self):
        self._ev(self._emp_of(self.head_user))
        self._setup()
        self.env.invalidate_all()
        data = self.gpec.with_user(self.talent_user).web_read({"sheet_ids": {"fields": {"name": {}, "state": {}}}})
        self.assertFalse([s for s in data[0]["sheet_ids"] if s["name"] == "HR Team"])
        self.sheet.state = "decision"
        self.env["his.hr.gpec.decision"].sudo().create({"sheet_id": self.sheet.id, "kind": "other", "name": "Hidden"})
        self.env.invalidate_all()
        data = self.sheet.with_user(self.manager_user).web_read({"decision_ids": {"fields": {"name": {}}}})
        self.assertFalse(data[0]["decision_ids"])

    def test_director_opens_the_evaluation_tab(self):
        review = self._setup()
        self.env.invalidate_all()
        data = review.with_user(self.director_user).web_read(
            {"eval_incentive": {}, "eval_renewal": {}, "previous_category_id": {"fields": {"display_name": {}}}}
        )
        self.assertEqual(data[0]["eval_incentive"], "financial")
