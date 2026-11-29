from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    his_document_ids = fields.One2many(
        "his.hr.document", "employee_id", string="HR Documents", groups="hr.group_hr_user"
    )

    def _his_missing_document_types(self, stage):
        """Pieces exigees a cette etape pour le type de contrat courant, moins
        celles deja acceptees."""
        self.ensure_one()
        emp = self.sudo()
        contract_type = emp.current_version_id.contract_type_id
        required = self.env["his.hr.document.type"].search([("stage", "=", stage)])
        required = required.filtered(lambda t: not t.contract_type_ids or contract_type in t.contract_type_ids)
        return required - emp.his_document_ids.filtered(lambda d: d.state == "accepted").type_id
