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

    def write(self, vals):
        res = super().write(vals)
        if "active" in vals:
            self._his_sync_contract_deadlines()
        return res

    def _his_sync_contract_deadlines(self):
        """Fin d'essai et fin de CDD, lues sur la version courante. Un salarie
        archive n'a plus d'echeance de contrat ouverte ; ses autres echeances
        (declaration de sortie CNAS...) survivent : elles naissent du depart."""
        Deadline = self.env["his.hr.deadline"]
        for emp in self.sudo().with_context(active_test=False):
            if not emp.active:
                Deadline.sudo().search(
                    [
                        ("employee_id", "=", emp.id),
                        ("res_model", "=", "hr.employee"),
                        ("state", "in", ("open", "alerted", "reminded", "escalated")),
                    ]
                ).action_cancel()
                continue
            version = emp.current_version_id
            Deadline._his_sync(emp, "trial_end", version.trial_date_end, emp, skip_past=True)
            Deadline._his_sync(emp, "contract_end", version.contract_date_end, emp, skip_past=True)
