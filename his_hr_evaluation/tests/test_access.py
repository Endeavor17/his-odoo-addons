from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged

from .common import HisEvaluationCase


@tagged("post_install", "-at_install")
class TestEvaluationAccess(HisEvaluationCase):
    def _reads(self, record, user, field="state"):
        try:
            self._as(record, user).read([field])
            return True
        except AccessError:
            return False

    def test_employee_reads_own_only_in_self_shared_done(self):
        for state, expected in (
            ("self", True),
            ("manager", False),
            ("hr", False),
            ("validation", False),
            ("shared", True),
            ("done", True),
        ):
            ev = self._evaluation(state)
            self.assertEqual(self._reads(ev, self.employee_user), expected, state)
            ev.sudo().unlink()
        other = self._evaluation("self", employee=self.other_emp)
        self.assertFalse(self._reads(other, self.employee_user))
        self.assertEqual(self._as(self.Evaluation, self.employee_user).search_count([]), 0)

    def test_evaluator_not_before_manager(self):
        ev = self._evaluation("self")
        self.assertFalse(self._reads(ev, self.manager_user))
        ev.sudo().state = "manager"
        self.assertTrue(self._reads(ev, self.manager_user))
        self.assertEqual(len(self._as(ev, self.manager_user).line_ids.mapped("name")), 2)

    def test_employee_never_reads_private_or_review(self):
        ev = self._evaluation("shared")
        ev.private_id.sudo().write({"renewal": "end", "renewal_comment": "Secret"})
        ev.review_id.sudo().opinion = "HR secret"
        mine = self._as(ev, self.employee_user)
        mine.read(["private_id", "review_id", "line_ids", "recommendation_ids"])
        with self.assertRaises(AccessError):
            mine.private_id.read(["renewal"])
        with self.assertRaises(AccessError):
            mine.review_id.read(["opinion"])

    def test_evaluator_reads_private_not_review(self):
        ev = self._evaluation("hr")
        mgr = self._as(ev, self.manager_user)
        mgr.private_id.read(["renewal", "return_reasons"])
        with self.assertRaises(AccessError):
            mgr.review_id.read(["opinion"])

    def test_head_own_evaluation_hidden_parts(self):
        head_emp = self.env["hr.employee"].search([("user_id", "=", self.head_user.id)])
        ev = self._evaluation("manager", employee=head_emp, evaluator=self.director_user)
        self.assertFalse(self._reads(ev, self.head_user))
        with self.assertRaises(AccessError):
            self._as(ev.private_id, self.head_user).read(["renewal"])
        with self.assertRaises(AccessError):
            self._as(ev.review_id, self.head_user).read(["opinion"])
        ev.sudo().state = "shared"
        self.assertTrue(self._reads(ev, self.head_user))
        with self.assertRaises(AccessError):
            self._as(ev.review_id, self.head_user).read(["opinion"])
        self.assertTrue(self._reads(ev, self.director_user))
        self._as(ev.review_id, self.director_user).read(["opinion"])

    def test_payroll_training_read_nothing(self):
        self._evaluation("done")
        self._evaluation("manager", employee=self.other_emp)
        # Sans droit d'acces au modele (AccessError) ou sans fiche lisible : rien dans les deux cas.
        for user in (self.payroll_user, self.training_user, self.it_user):
            try:
                count = self._as(self.Evaluation, user).search_count([])
            except AccessError:
                count = 0
            self.assertEqual(count, 0, user.name)

    def test_admin_reads_shared_done_only(self):
        ev = self._evaluation("validation")
        self.assertFalse(self._reads(ev, self.admin_user))
        ev.sudo().state = "shared"
        self.assertTrue(self._reads(ev, self.admin_user))
        with self.assertRaises(AccessError):
            self._as(ev.private_id, self.admin_user).read(["renewal"])

    def test_talent_reads_all_but_own(self):
        ev = self._evaluation("self")
        self.assertTrue(self._reads(ev, self.talent_user))
        self._as(ev.review_id, self.talent_user).read(["opinion"])
        # Sans compte, user_id est vide : la regle « pas la sienne » doit la laisser visible.
        no_account = self._evaluation("manager", employee=self.teacher)
        self.assertTrue(self._reads(no_account, self.talent_user))
        self.assertTrue(self._reads(no_account, self.director_user))

    def test_employee_writes_only_self_columns(self):
        ev = self._evaluation("self")
        line = self._as(ev.line_ids[0], self.employee_user)
        line.self_rating = "3"
        self._as(ev, self.employee_user).achievements = "Closed the year"
        with self.assertRaises(AccessError):
            self._as(ev.line_ids[0], self.employee_user).manager_rating = "4"
        with self.assertRaises(AccessError):
            self._as(ev, self.employee_user).overall_rating = "4"
        with self.assertRaises(AccessError):
            self._as(ev, self.employee_user).state = "manager"
        with self.assertRaises(AccessError):
            self._as(ev.line_ids[0], self.employee_user).unlink()
        with self.assertRaises(AccessError):
            self._as(ev.objective_ids, self.employee_user).name = "Something easier"
        ev.sudo().state = "shared"
        with self.assertRaises(AccessError):
            self._as(ev.line_ids[0], self.employee_user).self_rating = "4"
        self._as(ev, self.employee_user).write({"employee_agrees": "agree", "employee_comment": "Fair."})

    def test_evaluator_writes_only_in_manager(self):
        ev = self._evaluation("manager")
        mgr = self._as(ev, self.manager_user)
        mgr.line_ids[0].manager_rating = "3"
        mgr.overall_rating = "3"
        mgr.private_id.renewal = "renew"
        Objective = self.env["his.hr.evaluation.objective"].with_user(self.manager_user)
        Objective.create({"evaluation_id": ev.id, "kind": "next", "name": "Automate reports"})
        Rec = self.env["his.hr.evaluation.recommendation"].with_user(self.manager_user)
        rec = Rec.create({"evaluation_id": ev.id, "kind": "coaching", "name": "Public speaking"})
        with self.assertRaises(AccessError):
            mgr.line_ids[0].self_rating = "1"
        with self.assertRaises(AccessError):
            rec.hr_status = "kept"
        with self.assertRaises(AccessError):
            Objective.create({"evaluation_id": ev.id, "kind": "review", "name": "Rewrite history"})
        ev.sudo().state = "hr"
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            mgr.line_ids[0].manager_rating = "4"
        with self.assertRaises(AccessError):
            mgr.private_id.renewal = "end"
        with self.assertRaises(AccessError):
            Rec.create({"evaluation_id": ev.id, "kind": "coaching", "name": "Late idea"})

    def test_hr_writes_kept_only(self):
        ev = self._evaluation("manager")
        rec = (
            self.env["his.hr.evaluation.recommendation"]
            .sudo()
            .create({"evaluation_id": ev.id, "kind": "coaching", "name": "Public speaking"})
        )
        ev.sudo().state = "hr"
        self._as(rec, self.talent_user).hr_status = "kept"
        self._as(ev.review_id, self.talent_user).opinion = "Agreed with the manager."
        with self.assertRaises(AccessError):
            self._as(ev.line_ids[0], self.talent_user).manager_rating = "1"
        with self.assertRaises(AccessError):
            self._as(ev, self.talent_user).overall_rating = "1"
        ev.sudo().state = "validation"
        with self.assertRaises(AccessError):
            self._as(rec, self.talent_user).hr_status = "dropped"
        self._as(rec, self.head_user).hr_status = "dropped"

    def test_training_recommendation_needs_theme(self):
        ev = self._evaluation("manager")
        with self.assertRaises(ValidationError):
            self.env["his.hr.evaluation.recommendation"].with_user(self.manager_user).create(
                {"evaluation_id": ev.id, "kind": "training", "name": "Excel"}
            )
