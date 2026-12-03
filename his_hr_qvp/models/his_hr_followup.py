from odoo import _, models


class HisHrFollowup(models.Model):
    _inherit = "his.hr.followup"

    def action_his_add_development_action(self):
        """Ecart vu au suivi 1/3/6 mois → une action du plan de developpement (W2-10 Δ6)."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Development Action"),
            "res_model": "his.hr.development.action",
            "view_mode": "form",
            "target": "new",
            "context": {"default_employee_id": self.employee_id.id, "default_origin": "followup"},
        }
