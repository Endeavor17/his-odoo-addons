from odoo import api, fields, models


class ResPartner(models.Model):
    """Prestataires de formation (ecoles agreees, HTC) et vivier de formateurs
    (W2-07 Δ3). Les identifiants fiscaux restent ceux du dossier fournisseur."""

    _inherit = "res.partner"

    his_training_provider = fields.Selection(
        [("school", "Approved School"), ("htc", "HTC (internal)")],
        string="Training Provider",
        groups="hr.group_hr_user",
    )
    his_is_trainer = fields.Boolean(string="Trainer", groups="hr.group_hr_user")
    his_trainer_theme_ids = fields.Many2many(
        "his.hr.training.theme", string="Trainer Themes", groups="hr.group_hr_user"
    )
    his_trainer_cv = fields.Binary(string="Trainer CV", attachment=True, groups="hr.group_hr_user")
    his_trainer_cv_name = fields.Char(string="Trainer CV File Name", groups="hr.group_hr_user")

    @api.model
    def _his_approval_domain(self, on_date):
        return [
            ("doc_type", "=", "training_approval"),
            ("non_compliant", "=", False),
            "|",
            ("expires_on", "=", False),
            ("expires_on", ">=", on_date),
        ]

    def _his_training_approval_valid(self, on_date):
        """Ecole agreee : un agrement de l'Etat conforme et non echu a cette date."""
        self.ensure_one()
        partner = self.sudo().commercial_partner_id
        if partner.his_training_provider != "school":
            return False
        return bool(
            self.env["his.supplier.document"]
            .sudo()
            .search_count([("partner_id", "=", partner.id), *self._his_approval_domain(on_date)], limit=1)
        )
