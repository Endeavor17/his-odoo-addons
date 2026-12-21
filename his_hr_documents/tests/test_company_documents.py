import base64
import io
import zipfile
from datetime import date

from odoo.addons.his_report_templates.letterhead import FILL_IMAGE_RE, _style_name
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger
from odoo.tools.misc import file_open
from psycopg2 import IntegrityError

from ..hooks import post_init_hook


def read(path):
    with file_open(path, "rb") as f:
        return f.read()


def pictures(data):
    with zipfile.ZipFile(io.BytesIO(data)) as odt:
        found = {}
        for tag in FILL_IMAGE_RE.findall(odt.read("styles.xml")):
            name, href = _style_name(tag)
            found[name] = odt.read(href.decode())
        return found


SHIPPED = "his_hr_documents/static/letterhead/%s.jpg"
UPLOADED = b"\xff\xd8 uploaded letterhead"


@tagged("post_install", "-at_install")
class TestCompanyDocuments(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env["res.company"]
        cls.htc = Company.create({"name": "HIS Training Center (test)", "his_doc_code": "HTC"})
        cls.ira = Company.create({"name": "IRA (test)", "his_doc_code": "IRA"})
        cls.bare = Company.create({"name": "No code (test)"})

    def test_main_company_is_his(self):
        main = self.env.ref("base.main_company")
        self.assertEqual(main.his_doc_code, "HIS")
        self.assertEqual(main.his_doc_legal_name, "SARL HIGHER INSTITUTE OF SCIENCES")
        self.assertEqual(main.his_doc_employer_number, "16 447 822 51")
        self.assertEqual(main.his_doc_worker_term_ar, "العامل")
        self.assertEqual(self.htc.his_doc_worker_term_ar, "الموظف")
        main.write({"his_doc_code": False, "his_doc_legal_name": "Kept"})
        self.htc.his_doc_code = "HTC"
        post_init_hook(self.env)
        self.assertEqual(main.his_doc_code, "HIS", "an empty code is filled")
        self.assertEqual(main.his_doc_legal_name, "Kept", "a value typed by an admin stays")
        main.his_doc_code = False
        self.htc.his_doc_code = "HIS"
        post_init_hook(self.env)
        self.assertFalse(main.his_doc_code, "HIS already taken: the hook does not guess")

    def test_code_is_unique(self):
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.cr.savepoint():
            self.env["res.company"].create({"name": "Second HTC", "his_doc_code": "HTC"})
            self.env.flush_all()

    def test_letterhead_images(self):
        self.assertEqual(
            self.htc._his_letterhead_images(),
            {"lh_first": read(SHIPPED % "htc_first"), "lh_next": read(SHIPPED % "htc_next")},
            "the shipped letterhead of the code",
        )
        self.htc.his_letterhead_first = base64.b64encode(UPLOADED)
        self.assertEqual(
            self.htc._his_letterhead_images(),
            {"lh_first": UPLOADED, "lh_next": read(SHIPPED % "htc_next")},
            "an uploaded image wins",
        )
        self.assertEqual(self.bare._his_letterhead_images(), {}, "no code, no image: the template's own")
        # HIS ships the letterhead of the academic templates: HIS documents print as before.
        academic = pictures(read("his_hr_academic/report/acad_attestation.odt"))
        self.assertEqual(self.env.ref("base.main_company")._his_letterhead_images(), academic)

    def test_register_per_company_and_year_without_gap(self):
        self.assertEqual(self.htc._his_doc_next_ref(date(2026, 3, 1)), "N° 0001/RH/HTC/2026")
        self.assertEqual(self.htc._his_doc_next_ref(date(2026, 11, 30)), "N° 0002/RH/HTC/2026")
        self.assertEqual(self.htc._his_doc_next_ref(date(2027, 1, 2)), "N° 0001/RH/HTC/2027", "a new year")
        self.assertEqual(self.htc._his_doc_next_ref(date(2026, 12, 31)), "N° 0003/RH/HTC/2026")
        sequences = self.env["ir.sequence"].sudo().search([("code", "=", "his.hr.document.ref")])
        self.assertEqual(set(sequences.mapped("implementation")), {"no_gap"})
        self.assertEqual(len(sequences.filtered(lambda s: s.company_id == self.htc)), 1)
        with self.assertRaises(UserError):
            self.bare._his_doc_next_ref(date(2026, 3, 1))
        # a code given later creates the register of that company
        self.ira.his_doc_code = False
        self.bare.his_doc_code = "IRA"
        self.assertEqual(self.bare._his_doc_next_ref(date(2026, 3, 1)), "N° 0001/RH/IRA/2026", "its own register")
        self.assertEqual(self.htc._his_doc_next_ref(date(2026, 3, 1)), "N° 0004/RH/HTC/2026")

    def test_print_on_the_company_letterhead_takes_no_number(self):
        designer = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "doc.designer",
                    "login": "doc.designer@his.test",
                    "group_ids": [
                        (
                            6,
                            0,
                            [
                                self.env.ref("base.group_user").id,
                                self.env.ref("his_report_templates.group_template_designer").id,
                            ],
                        )
                    ],
                }
            )
        )
        report = self.env.ref("his_report_templates.report_template_check")
        template = read("his_report_templates/tests/letterhead_check.odt")
        self.env["his.template.upload"].with_user(designer).create(
            {"report_id": report.id, "file": base64.b64encode(template)}
        ).action_upload()
        report.write({"his_company_letterhead": True, "py3o_filetype": "odt"})

        def printed(company):
            partner = self.env["res.partner"].create({"name": "Printed", "company_id": company.id})
            content, _type = self.env["ir.actions.report"]._render_py3o(report, partner.ids)
            return pictures(content)

        self.assertEqual(
            printed(self.htc), {"lh_first": read(SHIPPED % "htc_first"), "lh_next": read(SHIPPED % "htc_next")}
        )
        self.assertEqual(printed(self.bare), pictures(template), "no image: the template's own")
        self.assertEqual(self.htc._his_doc_next_ref(date(2026, 5, 1)), "N° 0001/RH/HTC/2026", "printing took none")
