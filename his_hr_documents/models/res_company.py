import base64

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import file_open

DOC_CODES = [("HIS", "HIS"), ("HTC", "HTC"), ("IRA", "IRA")]
REF_CODE = "his.hr.document.ref"
# HR's forms: HIS writes «العامل», HTC and IRA «الموظف» (spec, section 9.3).
WORKER_TERM = {"HIS": "العامل"}
DEFAULT_WORKER_TERM = "الموظف"


class ResCompany(models.Model):
    _inherit = "res.company"

    his_doc_code = fields.Selection(
        DOC_CODES,
        string="Document Code",
        copy=False,
        help="Printed in the register numbers (N° 0001/RH/HIS/2026) and picks the shipped letterhead.",
    )
    his_doc_legal_name = fields.Char(string="Legal Name (French)", help="e.g. SARL HIGHER INSTITUTE OF SCIENCES")
    his_doc_address = fields.Char(string="Address (French)")
    his_doc_employer_number = fields.Char(
        string="Employer Number", help="Employer registration number printed on the French forms."
    )
    his_doc_worker_term_ar = fields.Char(
        string="Word for the Employee (Arabic)",
        compute="_compute_his_doc_worker_term_ar",
        store=True,
        readonly=False,
    )
    his_letterhead_first = fields.Binary(string="Letterhead, First Page", attachment=True)
    his_letterhead_next = fields.Binary(string="Letterhead, Next Pages", attachment=True)

    _his_doc_code_unique = models.Constraint("UNIQUE(his_doc_code)", "Each company has its own document code.")

    @api.depends("his_doc_code")
    def _compute_his_doc_worker_term_ar(self):
        for company in self:
            company.his_doc_worker_term_ar = WORKER_TERM.get(company.his_doc_code, DEFAULT_WORKER_TERM)

    @api.model_create_multi
    def create(self, vals_list):
        companies = super().create(vals_list)
        companies.filtered("his_doc_code")._his_doc_sync_sequence()
        return companies

    def write(self, vals):
        res = super().write(vals)
        if "his_doc_code" in vals:
            self.filtered("his_doc_code")._his_doc_sync_sequence()
        return res

    def _his_doc_sync_sequence(self):
        """One register per company, numbers without gap, restarting each year: N° 0001/RH/<CODE>/<YEAR>."""
        Sequence = self.env["ir.sequence"].sudo()
        for company in self:
            vals = {"suffix": f"/RH/{company.his_doc_code}/%(range_year)s"}
            sequence = Sequence.search([("code", "=", REF_CODE), ("company_id", "=", company.id)], limit=1)
            if sequence:
                sequence.write(vals)
                continue
            Sequence.create(
                dict(
                    vals,
                    name=f"HR Documents Register ({company.his_doc_code})",
                    code=REF_CODE,
                    company_id=company.id,
                    implementation="no_gap",
                    prefix="N° ",
                    padding=4,
                    use_date_range=True,
                )
            )

    def _his_doc_next_ref(self, date):
        """Take the next register number of this company for a document decided on `date`.
        Called by the business action (approval, generation), never at print."""
        self.ensure_one()
        if not self.his_doc_code:
            raise UserError(self.env._("Set the Document Code of %s (Settings > Companies > HR Documents).", self.name))
        ref = self.env["ir.sequence"].sudo().with_company(self).next_by_code(REF_CODE, sequence_date=date)
        if not ref:
            # registre archive ou supprime : jamais de document sans numero
            raise UserError(
                self.env._("The HR documents register of %s is missing: set its Document Code again.", self.name)
            )
        return ref

    def _his_letterhead_images(self):
        """{"lh_first": bytes, "lh_next": bytes}: the uploaded image, else the shipped one of the code."""
        self.ensure_one()
        company = self.sudo()
        images = {}
        for name, field, kind in (
            ("lh_first", "his_letterhead_first", "first"),
            ("lh_next", "his_letterhead_next", "next"),
        ):
            if company[field]:
                images[name] = base64.b64decode(company.with_context(bin_size=False)[field])
            elif company.his_doc_code:
                with file_open(
                    f"his_hr_documents/static/letterhead/{company.his_doc_code.lower()}_{kind}.jpg", "rb"
                ) as f:
                    images[name] = f.read()
        return images
