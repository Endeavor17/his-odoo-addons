import base64
import io
import zipfile

from odoo.exceptions import AccessError

from .common import HisPayCase


class TestPayslips(HisPayCase):
    def _upload(self, files):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        wizard = (
            self.env["his.hr.payslip.upload"]
            .with_user(self.payroll_user)
            .create({"sheet_id": self.sheet.id, "file": base64.b64encode(buffer.getvalue()), "filename": "x.zip"})
        )
        wizard.action_upload()
        return wizard.result

    def setUp(self):
        super().setUp()
        self.sheet, _export = self._exported()
        self.mat_e = self.employee.matricule_institutionnel
        self.mat_t = self.teacher.matricule_institutionnel

    def _payslips(self, employee):
        return (
            self.env["his.hr.document"]
            .sudo()
            .search(
                [("employee_id", "=", employee.id), ("type_id", "=", self.env.ref("his_hr_pay.doc_type_payslip").id)]
            )
        )

    def test_payslips_filed_by_matricule(self):
        result = self._upload({"%s_2027-02.pdf" % self.mat_e: b"%PDF sara", "%s.pdf" % self.mat_t: b"%PDF tarek"})
        self.assertIn("2 payslip(s) filed", result)
        doc = self._payslips(self.employee)
        self.assertEqual(doc.file_name, "Payslip 2027-02.pdf")
        self.assertEqual(base64.b64decode(doc.file), b"%PDF sara")
        self.assertIn(self.employee_user.partner_id, doc.message_ids[0].partner_ids)

    def test_unmatched_and_ambiguous_payslips_listed(self):
        result = self._upload(
            {"unknown_2027-02.pdf": b"%PDF", "%s_%s.pdf" % (self.mat_e, self.mat_t): b"%PDF", "notes.txt": b"x"}
        )
        self.assertIn("0 payslip(s) filed", result)
        self.assertIn("unknown_2027-02.pdf", result)
        self.assertIn("%s_%s.pdf" % (self.mat_e, self.mat_t), result)
        self.assertFalse(self._payslips(self.employee))

    def test_junk_and_duplicates_not_filed(self):
        result = self._upload(
            {
                "__MACOSX/._%s.pdf" % self.mat_e: b"AppleDouble",
                "%s_a.pdf" % self.mat_t: b"%PDF one",
                "%s_b.pdf" % self.mat_t: b"%PDF two",
                "%s.pdf" % self.mat_e: b"not a pdf",
            }
        )
        self.assertIn("0 payslip(s) filed", result)
        self.assertIn("not a PDF", result)
        self.assertIn("several files for one employee", result)
        self.assertNotIn("._", result)

    def test_second_upload_replaces(self):
        self._upload({"%s.pdf" % self.mat_e: b"%PDF first"})
        self._upload({"%s.pdf" % self.mat_e: b"%PDF second"})
        doc = self._payslips(self.employee)
        self.assertEqual(len(doc), 1)
        self.assertEqual(base64.b64decode(doc.file), b"%PDF second")

    def test_payslip_visible_to_owner_only(self):
        self._upload({"%s.pdf" % self.mat_e: b"%PDF sara", "%s.pdf" % self.mat_t: b"%PDF tarek"})
        own, other = self._payslips(self.employee), self._payslips(self.teacher)
        own.with_user(self.employee_user).read(["file"])
        with self.assertRaises(AccessError):
            other.with_user(self.employee_user).read(["file"])
        with self.assertRaises(AccessError):
            own.with_user(self.manager_user).read(["file"])
        own.with_user(self.payroll_user).read(["file"])
        # Un bulletin montre le salaire : ni le recrutement ni la formation.
        for user in (self.talent_user, self.training_user):
            with self.assertRaises(AccessError):
                own.with_user(user).read(["file"])
        with self.assertRaises(AccessError):
            self.env["his.hr.payslip.upload"].with_user(self.attendance_user).create(
                {"sheet_id": self.sheet.id, "file": base64.b64encode(b"x")}
            ).action_upload()

    def test_objet_du_courriel_du_bulletin(self):
        """Audit UX RH, bug 7 : l'objet etait « his.hr.document,7 »."""
        self._upload({"%s_2027-02.pdf" % self.mat_e: b"%PDF sara"})
        doc = self._payslips(self.employee)
        msg = doc.message_ids.filtered(lambda m: self.employee_user.partner_id in m.partner_ids)[:1]
        self.assertEqual(msg.subject, "Your payslip for February 2027")
        self.assertNotIn("his.hr.document", doc.display_name)
