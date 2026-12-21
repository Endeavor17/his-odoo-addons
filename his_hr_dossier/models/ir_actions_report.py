from odoo import SUPERUSER_ID, api, models


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    @api.model
    def _his_render_pdf(self, report_ref, res_ids):
        """A PDF printed by Odoo itself (acknowledgement, certificate), whichever engine the report uses."""
        report = self._get_report(report_ref)
        if report.report_type == "py3o":
            # Spec 9.2: the print check of LibreOffice templates tests the real user, so a print made by a business
            # action runs as the system (sudo keeps the user).
            return self.with_user(SUPERUSER_ID)._render_py3o(report, res_ids)[0]
        return self.sudo()._render_qweb_pdf(report, res_ids)[0]
