from odoo import _, api, models
from odoo.exceptions import AccessError


class ReportPersonnelRegister(models.AbstractModel):
    """Le registre du personnel montre les dates de contrat : la route /report
    ne verifie pas les groupes du rapport, on le fait ici."""

    _name = "report.his_hr_lifecycle.report_personnel_register_document"
    _description = "Personnel Register Report"

    @api.model
    def _get_report_values(self, docids, data=None):
        if not self.env.su and not self.env.user.has_group("his_hr_dossier.group_hr_admin"):
            raise AccessError(_("Only HR Administration prints the personnel register."))
        # Vacataires hors registre tant que le juriste ne dit pas le contraire (spec RH academique).
        docs = self.env["hr.employee"].browse(docids).filtered(lambda e: not e.sudo().his_is_vacataire)
        return {"doc_ids": docs.ids, "doc_model": "hr.employee", "docs": docs}
