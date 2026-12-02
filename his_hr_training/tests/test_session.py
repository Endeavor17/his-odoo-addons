from datetime import datetime

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisTrainingCase


@tagged("post_install", "-at_install")
class TestSession(HisTrainingCase):
    def _acts(self, record, user):
        return record.sudo().activity_ids.filtered(lambda a: a.user_id == user)

    def test_documents_gate(self):
        plan = self._approved_plan()
        session = self._session(his_plan_line_id=plan.line_ids.id)
        session.with_user(self.training_user).action_his_collect_documents()
        self.assertEqual(session.his_training_state, "documents")
        self._doc(session, "proforma")
        # CV du formateur et agrement : deja au dossier, coches d'office.
        self.assertEqual(session._his_missing_document_kinds(), ["technical_sheet"])
        self.assertIn("Technical Sheet", session.his_missing_documents)
        with self.assertRaises(UserError):
            session.with_user(self.training_user).action_his_check()
        self._doc(session, "technical_sheet")
        late = self._session(
            his_plan_line_id=plan.line_ids.id,
            date_begin=datetime(2028, 1, 10, 8, 0),
            date_end=datetime(2028, 1, 10, 16, 0),
        )
        self.assertIn("approval", late._his_missing_document_kinds())
        session.with_user(self.training_user).action_his_check()
        self.assertEqual(session.his_training_state, "ready")

    def test_in_plan_goes_ready(self):
        self.assertEqual(self._ready().his_training_state, "ready")

    def test_exception_reasons(self):
        plan = self._approved_plan(budget=100000, cost=60000)
        outside = self._session()
        self.assertTrue(outside._his_exception_list())
        over_line = self._session(
            his_plan_line_id=plan.line_ids.id,
            his_cost=70000,
            date_begin=datetime(2027, 3, 24, 8, 0),
            date_end=datetime(2027, 3, 24, 16, 0),
        )
        self.assertEqual(len(over_line._his_exception_list()), 1)
        self.env["ir.config_parameter"].sudo().set_param("his_hr.training_cost_tolerance", "20")
        self.assertFalse(over_line._his_exception_list())
        # Budget : 100 000, dont 50 000 deja engages par une autre session.
        other = self._ready(date_begin=datetime(2027, 3, 25, 8, 0), date_end=datetime(2027, 3, 25, 16, 0))
        order = self._order(other)
        self._confirm_order(order)
        plan2 = other.his_plan_line_id.plan_id
        over_budget = self._session(
            his_plan_line_id=plan2.line_ids.id,
            his_cost=160000,
            date_begin=datetime(2027, 3, 26, 8, 0),
            date_end=datetime(2027, 3, 26, 16, 0),
        )
        self.assertTrue(any("budget" in r for r in over_budget._his_exception_list()))
        inhouse = self._session(
            his_provider_kind="inhouse",
            his_provider_id=False,
            his_cost=0,
            his_plan_line_id=plan.line_ids.id,
            date_begin=datetime(2027, 3, 29, 8, 0),
            date_end=datetime(2027, 3, 29, 16, 0),
        )
        self.assertFalse(inhouse._his_exception_list())

    def test_exception_needs_both_and_deadline(self):
        session = self._session()
        session.with_user(self.training_user).action_his_collect_documents()
        for kind in ("proforma", "technical_sheet"):
            self._doc(session, kind)
        session.with_user(self.training_user).action_his_check()
        self.assertEqual(session.his_training_state, "exception")
        self.assertEqual(session.his_exception_due, datetime(2027, 3, 12, 10, 0))
        with self.assertRaises(AccessError):
            session.with_user(self.training_user).action_his_approve_exception()
        session.with_user(self.head_user).action_his_approve_exception()
        self.assertEqual(session.his_training_state, "exception")
        Plan = self.env["his.hr.training.plan"]
        before = len(self._acts(session, self.director_user))
        Plan._cron_his_training(now=datetime(2027, 3, 12, 11, 0))
        self.assertEqual(len(self._acts(session, self.director_user)), before + 1)
        Plan._cron_his_training(now=datetime(2027, 3, 13, 11, 0))
        self.assertEqual(len(self._acts(session, self.director_user)), before + 2)
        Plan._cron_his_training(now=datetime(2027, 3, 13, 12, 0))
        self.assertEqual(len(self._acts(session, self.director_user)), before + 2)
        session.with_user(self.director_user).action_his_approve_exception()
        self.assertEqual(session.his_training_state, "ready")

    def test_refuse_needs_reason_and_frees_needs(self):
        session = self._session()
        session.with_user(self.training_user).action_his_collect_documents()
        for kind in ("proforma", "technical_sheet"):
            self._doc(session, kind)
        session.with_user(self.training_user).action_his_check()
        need = self.env["his.hr.training.need"].create({"name": "Excel", "employee_id": self.employee.id})
        reg = self._register(session, self.employee)
        reg.his_need_ids = need
        with self.assertRaises(UserError):
            session.with_user(self.director_user).action_his_refuse("")
        session.with_user(self.director_user).action_his_refuse("Not now")
        self.assertEqual(session.his_training_state, "refused")
        self.assertEqual(reg.state, "cancel")
        self.assertEqual(need.state, "open")

    def test_state_only_by_methods(self):
        session = self._session()
        with self.assertRaises(UserError):
            session.with_user(self.training_user).his_training_state = "ready"
        session.with_user(self.training_user).action_his_cancel()
        self.assertEqual(session.his_training_state, "cancelled")
        self.assertEqual(session.kanban_state, "cancel")
