from dateutil.relativedelta import relativedelta
from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tools import mute_logger
from psycopg2.errors import UniqueViolation

from .common import HisHrCase


class TestDocuments(HisHrCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Type = cls.env["his.hr.document.type"]
        cdi = cls.env.ref("his_hr_base.contract_type_dz_cdi")

        def typ(name, confidentiality="hr", **kw):
            return Type.create({"name": name, "stage": "contract", "confidentiality": confidentiality, **kw})

        cls.t_all = typ("ID card")
        cls.t_cdi = typ("CDI only", contract_type_ids=[(6, 0, [cdi.id])])
        cls.t_public = typ("Photo", "public", retention_months=12)
        cls.t_restricted = typ("Bank details", "hr_restricted")
        cls.t_medical = typ("Medical aptitude", "sensitive", medical=True)
        cls.t_sensitive = typ("Exit interview", "sensitive")
        cls.outsider = cls.env["hr.employee"].create({"name": "Omar Outsider"})
        cls.hr_officer = (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Olivia Officer",
                    "login": "officer.hr@his.test",
                    "group_ids": [(6, 0, [cls.env.ref("hr.group_hr_user").id])],
                }
            )
        )
        Doc = cls.env["his.hr.document"]
        cls.docs = {
            t: Doc.create({"employee_id": cls.employee.id, "type_id": t.id})
            for t in (cls.t_public, cls.t_all, cls.t_restricted, cls.t_medical, cls.t_sensitive)
        }
        cls.outsider_public = Doc.create({"employee_id": cls.outsider.id, "type_id": cls.t_public.id})

    def test_missing_types_follow_contract_type(self):
        missing = self.employee._his_missing_document_types("contract")
        self.assertIn(self.t_all, missing)
        self.assertNotIn(self.t_cdi, missing)

    def test_required_types_helper(self):
        Type = self.env["his.hr.document.type"]
        cdd = self.env.ref("his_hr_base.contract_type_dz_cdd")
        cdi = self.env.ref("his_hr_base.contract_type_dz_cdi")
        self.assertIn(self.t_all, Type._his_required("contract", cdd))
        self.assertNotIn(self.t_cdi, Type._his_required("contract", cdd))
        self.assertIn(self.t_cdi, Type._his_required("contract", cdi))
        self.assertNotIn(self.t_all, Type._his_required("hiring", cdd))

    def test_accepted_document_is_not_missing(self):
        self.docs[self.t_all].action_accept()
        self.assertNotIn(self.t_all, self.employee._his_missing_document_types("contract"))
        self.assertEqual(self.docs[self.t_all].checked_by_id, self.env.user)

    def test_reject_needs_reason(self):
        with self.assertRaises(UserError):
            self.docs[self.t_all].action_reject("  ")
        self.docs[self.t_all].action_reject("Blurred scan")
        self.assertEqual(self.docs[self.t_all].state, "rejected")

    def test_retention_review_flags_once(self):
        doc = self.docs[self.t_public]
        doc.checked_on = fields.Date.today() - relativedelta(months=13)
        Doc = self.env["his.hr.document"]
        Doc._cron_retention_review()
        Doc._cron_retention_review()
        activities = self.env["mail.activity"].search([("res_model", "=", "his.hr.document"), ("res_id", "=", doc.id)])
        self.assertEqual(len(activities), 1)
        self.assertEqual(activities.user_id, self.admin_user)
        self.assertTrue(doc.exists())

    def _visible(self, user):
        return self.env["his.hr.document"].with_user(user).search([("employee_id", "=", self.employee.id)]).type_id

    def test_confidentiality_rules(self):
        self.assertEqual(self._visible(self.hr_officer), self.t_public | self.t_all)
        self.assertEqual(
            self._visible(self.admin_user), self.t_public | self.t_all | self.t_restricted | self.t_medical
        )
        self.assertEqual(len(self._visible(self.head_user)), 5)
        self.assertEqual(self._visible(self.manager_user), self.t_public)
        outsider_docs = (
            self.env["his.hr.document"].with_user(self.manager_user).search([("employee_id", "=", self.outsider.id)])
        )
        self.assertFalse(outsider_docs)

    def test_team_manager_cannot_write(self):
        with self.assertRaises(AccessError):
            self.docs[self.t_public].with_user(self.manager_user).write({"state": "accepted"})

    def test_talent_cannot_accept_document(self):
        doc = self.docs[self.t_all]
        with self.assertRaises(AccessError):
            doc.with_user(self.talent_user).action_accept()
        doc.with_user(self.admin_user).action_accept()
        self.assertEqual(doc.state, "accepted")

    # --- Plusieurs pieces d'un meme type (vague 2 : titres, justificatifs, bulletins)

    def test_multiple_type_allows_several_documents(self):
        payslip = self.env["his.hr.document.type"].create(
            {"name": "Payslip", "stage": "contract", "confidentiality": "hr_restricted", "multiple": True}
        )
        Doc = self.env["his.hr.document"]
        first = Doc.create({"employee_id": self.employee.id, "type_id": payslip.id})
        second = Doc.create({"employee_id": self.employee.id, "type_id": payslip.id})
        self.assertEqual(len(first | second), 2)

    def test_single_type_still_unique(self):
        with mute_logger("odoo.sql_db"), self.assertRaises(UniqueViolation), self.cr.savepoint():
            self.env["his.hr.document"].create({"employee_id": self.employee.id, "type_id": self.t_all.id})

    def test_only_hr_administration_accepts_by_any_door(self):
        doc = self.docs[self.t_all]
        with self.assertRaisesRegex(AccessError, "Only HR Administration"):
            doc.with_user(self.talent_user).write({"state": "accepted"})
        doc.with_user(self.admin_user).action_accept()
        self.assertEqual(doc.state, "accepted")
