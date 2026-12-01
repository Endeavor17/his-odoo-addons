from odoo.exceptions import AccessError

from .common import HisLeaveCase


class TestAccess(HisLeaveCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Type = cls.env["his.hr.document.type"]
        cls.t_visible = Type.create(
            {"name": "Visible", "stage": "contract", "confidentiality": "hr_restricted", "employee_visible": True}
        )
        cls.t_hidden = Type.create({"name": "Hidden", "stage": "contract", "confidentiality": "hr"})
        cls.t_cert = Type.create(
            {
                "name": "Certificate",
                "stage": "contract",
                "confidentiality": "sensitive",
                "medical": True,
                "payroll_visible": True,
            }
        )
        cls.t_hiring_medical = Type.create(
            {"name": "Hiring aptitude", "stage": "hiring", "confidentiality": "sensitive", "medical": True}
        )
        cls.other = cls.env["hr.employee"].create({"name": "Other Person"})
        Doc = cls.env["his.hr.document"]
        cls.own_visible = Doc.create({"employee_id": cls.employee.id, "type_id": cls.t_visible.id})
        cls.own_hidden = Doc.create({"employee_id": cls.employee.id, "type_id": cls.t_hidden.id})
        cls.other_visible = Doc.create({"employee_id": cls.other.id, "type_id": cls.t_visible.id})
        cls.cert = Doc.create({"employee_id": cls.employee.id, "type_id": cls.t_cert.id})
        cls.aptitude = Doc.create({"employee_id": cls.employee.id, "type_id": cls.t_hiring_medical.id})

    def test_every_position_grants_self_service(self):
        group = self.env.ref("his_hr_leave.group_hr_employee")
        self.assertIn(group, self.employee_user.group_ids)
        self.employee.job_id = self.env["hr.job"].create({"name": "Another job"})
        self.assertIn(group, self.employee_user.group_ids)

    def test_employee_reads_only_own_visible_documents(self):
        Doc = self.env["his.hr.document"].with_user(self.employee_user)
        self.assertEqual(Doc.search([]), self.own_visible)
        self.own_visible.with_user(self.employee_user).read(["file_name"])
        for doc in (self.own_hidden, self.other_visible):
            with self.assertRaises(AccessError):
                doc.with_user(self.employee_user).read(["file_name"])

    def test_payroll_reads_payroll_visible_medical(self):
        self.cert.with_user(self.payroll_user).read(["file_name"])
        with self.assertRaises(AccessError):
            self.aptitude.with_user(self.payroll_user).read(["file_name"])

    def test_new_employee_fields_are_grouped(self):
        """La lecon pos_hr : un champ ajoute a hr.employee sans groups= casse la
        caisse des caissiers sans droits RH."""
        public = self.env["hr.employee.public"]._fields
        for name, field in self.env["hr.employee"]._fields.items():
            if field._module == "his_hr_leave":
                self.assertTrue(field.groups or name in public, "%s has no groups=" % name)
