from datetime import date

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import freeze_time

from .common import EFFECTIVE, HisMobilityCase


@tagged("post_install", "-at_install")
class TestApply(HisMobilityCase):
    def _promotion(self):
        return dict(kind="promotion", target_job_id=self.target_job.id)

    def _run_effective_day(self):
        # Le jour d'effet pour de vrai : la version datee de ce jour devient la courante.
        with freeze_time("2027-04-01 05:00:00"):
            self.env["his.hr.mobility.request"]._cron_his_mobility()

    def test_signature_moves_to_signed(self):
        req = self._signed()
        self.assertEqual(req.state, "signed")
        self.assertEqual(self.employee.job_id, self.staff_job)

    def test_unsigned_amendment_blocks_change(self):
        req = self._approved(**self._promotion())
        self._cron(EFFECTIVE)
        self.assertEqual(req.state, "approved")
        self.assertEqual(self.employee.job_id, self.staff_job)
        self.assertEqual(len(self._acts(req, self.talent_user)), 1)
        self.assertEqual(len(self._acts(req, self.head_user)), 1)
        self._cron(EFFECTIVE)
        self.assertEqual(len(self._acts(req, self.talent_user)), 1)

    def test_change_date_reissues_amendment(self):
        req = self._approved()
        old_ack = req.sudo().ack_id
        self._cron(EFFECTIVE)
        talent = req.with_user(self.talent_user)
        with self.assertRaises(UserError):
            talent.action_change_date(date(2027, 3, 9))
        talent.action_change_date(date(2027, 5, 3))
        new_ack = req.sudo().ack_id
        self.assertNotEqual(new_ack, old_ack)
        self.assertEqual(old_ack.state, "cancelled")
        self.assertEqual((new_ack.expires_on, req.effective_date), (date(2027, 5, 2), date(2027, 5, 3)))
        self.assertFalse(req.late_alerted)

    def test_apply_swaps_roles(self):
        old_group = self.env.ref("purchase.group_purchase_user")
        new_group = self.env.ref("stock.group_stock_user")
        Role = self.env["his.role"]
        self.staff_job.role_ids = [(6, 0, Role.create({"name": "Old role", "group_ids": [(6, 0, old_group.ids)]}).ids)]
        self.target_job.role_ids = [(6, 0, Role.create({"name": "New role", "group_ids": [(6, 0, new_group.ids)]}).ids)]
        user = self.employee_user
        self.assertIn(old_group, user.group_ids)
        self.assertNotIn(new_group, user.group_ids)
        req = self._signed(**self._promotion())
        self._run_effective_day()
        self.assertEqual(req.state, "done")
        self.assertNotIn(old_group, user.group_ids)
        self.assertIn(new_group, user.group_ids)

    def test_apply_version_manager_history_document(self):
        req = self._signed(**self._promotion())
        self._run_effective_day()
        self.assertEqual(req.state, "done")
        emp = self.employee
        version = emp.version_ids.filtered(lambda v: v.date_version == EFFECTIVE)
        self.assertEqual((version.job_id, version.department_id, version.wage), (self.target_job, self.dept_b, 85000))
        self.assertEqual(emp.parent_id, self.receiving_emp)
        line = emp.resume_line_ids.filtered(lambda r: r.date_start == EFFECTIVE)
        self.assertEqual(line.name, "Promotion: Officer (leave test) → Coordinator (mobility test)")
        doc = emp.sudo().his_document_ids.filtered(
            lambda d: d.type_id == self.env.ref("his_hr_mobility.doc_type_mobility_amendment")
        )
        self.assertTrue(doc.file)
        self.assertEqual(doc.confidentiality, "hr_restricted")

    def test_vacated_position_draft_request(self):
        req = self._signed()
        self._run_effective_day()
        job_request = req.sudo().job_request_id
        self.assertEqual(
            (job_request.state, job_request.reason, job_request.job_id, job_request.requester_id),
            ("draft", "replacement", self.staff_job, self.manager_user),
        )
        self.assertTrue(self._acts(job_request, self.manager_user))

    def test_apply_idempotent(self):
        req = self._signed(**self._promotion())
        self._run_effective_day()
        self._run_effective_day()
        emp = self.employee
        self.assertEqual(len(emp.version_ids.filtered(lambda v: v.date_version == EFFECTIVE)), 1)
        self.assertEqual(len(emp.resume_line_ids.filtered(lambda r: r.date_start == EFFECTIVE)), 1)
        self.assertEqual(self.env["his.hr.job.request"].search_count([("job_id", "=", self.staff_job.id)]), 1)
        self.assertEqual(req.state, "done")
