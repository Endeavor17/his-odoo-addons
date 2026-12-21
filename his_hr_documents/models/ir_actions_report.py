from odoo import models


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    def _his_letterhead(self, record):
        # The record's company (spec 9.6: _his_doc_company() on the HR models, else company_id), else the
        # current one.
        if hasattr(record, "_his_doc_company"):
            company = record._his_doc_company()
        else:
            company = "company_id" in record._fields and record.sudo().company_id
        return (company or self.env.company)._his_letterhead_images()
