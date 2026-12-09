# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import HisFinanceCase


@tagged("post_install", "-at_install")
class TestSupplierKinds(HisFinanceCase):
    def _docs(self, partner, types):
        for doc_type in types:
            self.env["his.supplier.document"].create({"partner_id": partner.id, "doc_type": doc_type})

    def _company(self):
        return self.env["res.partner"].create({"name": "SARL Kind Test", "is_company": True})

    def test_kind_follows_company_flag(self):
        self.assertEqual(self._company().his_supplier_kind, "company")
        person = self.env["res.partner"].create({"name": "Ali", "is_company": False})
        self.assertEqual(person.his_supplier_kind, "individual")

    def test_company_with_licence_instead_of_rc_validates(self):
        company = self._company()
        self._docs(company, ["licence", "nif", "nis", "tax_certificate", "rib", "id_card"])
        company.with_user(self.finance).his_supplier_status = "validated"
        self.assertEqual(company.his_supplier_status, "validated")

    def test_company_without_rc_or_licence_blocked(self):
        company = self._company()
        self._docs(company, ["nif", "nis", "tax_certificate", "rib", "id_card"])
        with self.assertRaisesRegex(ValidationError, "Professional Licence"):
            company.with_user(self.finance).his_supplier_status = "validated"

    def test_individual_needs_tax_certificate(self):
        person = self.env["res.partner"].create({"name": "Ali", "is_company": False})
        self._docs(person, ["nif", "nis", "id_card", "rib"])
        self.assertEqual(person._his_missing_documents(), ["Tax Existence Certificate (AI)"])

    def test_auto_entrepreneur_needs_card_not_nis(self):
        person = self.env["res.partner"].create(
            {"name": "Karim Auto", "is_company": False, "his_supplier_kind": "auto_entrepreneur"}
        )
        self._docs(person, ["nif", "id_card", "rib", "tax_certificate"])
        self.assertEqual(person._his_missing_documents(), ["Auto-Entrepreneur or Artisan Card"])
        self._docs(person, ["ae_card"])
        self.assertEqual(person._his_missing_documents(), [])

    def test_kind_change_cannot_weaken_a_validated_file(self):
        company = self._company()
        self._docs(company, ["rc", "nif", "nis", "tax_certificate", "rib", "id_card"])
        company.with_user(self.finance).his_supplier_status = "validated"
        company.his_supplier_document_ids.filtered(lambda d: d.doc_type == "nis").unlink()
        with self.assertRaises(ValidationError):
            company.with_user(self.finance2).his_supplier_kind = "auto_entrepreneur"  # NIS optional there

    def test_auto_entrepreneur_who_becomes_company_needs_rc(self):
        person = self.env["res.partner"].create(
            {"name": "Karim Auto", "is_company": False, "his_supplier_kind": "auto_entrepreneur"}
        )
        person.is_company = True
        self.assertEqual(person.his_supplier_kind, "company")
        self.assertIn("Trade Register (RC) or Professional Licence", person._his_missing_documents())
