from odoo import fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang

from .his_hr_doc_mixin import fsi, ltr


class HisHrHiring(models.Model):
    """HR's own contract (D11): sent for signature as before, filled with what the hiring knows."""

    _name = "his.hr.hiring"
    _inherit = ["his.hr.hiring", "his.hr.doc.mixin"]

    his_doc_company_ar = fields.Char(compute="_compute_his_doc_contract")
    his_doc_company_rc = fields.Char(compute="_compute_his_doc_contract")
    his_doc_company_nif = fields.Char(compute="_compute_his_doc_contract")
    his_doc_company_address_ar = fields.Char(compute="_compute_his_doc_contract")
    his_doc_academic_year = fields.Char(compute="_compute_his_doc_contract")
    his_doc_hire_name = fields.Char(compute="_compute_his_doc_contract")
    his_doc_hire_nin = fields.Char(compute="_compute_his_doc_contract", groups="his_hr_dossier.group_hr_admin")
    his_doc_hire_job = fields.Char(compute="_compute_his_doc_contract")
    his_doc_start = fields.Char(compute="_compute_his_doc_contract")
    his_doc_end = fields.Char(compute="_compute_his_doc_contract")
    his_doc_trial_end = fields.Char(compute="_compute_his_doc_contract")

    def _his_doc_company(self):
        return self.sudo().company_id or self.env.company

    def _his_contract_report(self):
        return "his_hr_documents.report_employment_contract"

    def _compute_his_doc_contract(self):
        for hiring in self:
            sudo = hiring.sudo()
            company = sudo.company_id
            person = sudo.person_id
            start = sudo.start_date
            hiring.his_doc_company_ar = fsi(company.his_name_ar or company.name)
            hiring.his_doc_company_rc = ltr(company.his_rc or "")
            hiring.his_doc_company_nif = ltr(company.vat or "")
            hiring.his_doc_company_address_ar = fsi(company.his_address_ar or company.his_doc_address)
            # The academic year the contract starts in (September to August), as HR's file prints it.
            first = (start.year if start.month >= 9 else start.year - 1) if start else False
            hiring.his_doc_academic_year = ltr(f"{first} / {first + 1}") if first else ""
            hiring.his_doc_hire_name = fsi(person.nom_arabe or sudo.name)
            hiring.his_doc_hire_nin = ltr(person.partner_id.his_nin or "")
            ar = sudo.job_id.with_context(lang=his_lang(self.env, "ar_001"))
            hiring.his_doc_hire_job = fsi(ar.name)
            hiring.his_doc_start = ltr(self._his_doc_day(start))
            hiring.his_doc_end = ltr(self._his_doc_day(sudo.contract_end_date))
            hiring.his_doc_trial_end = ltr(self._his_doc_day(sudo.trial_end_date))
