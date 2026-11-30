from odoo import api, fields, models


class HisHrJobDescription(models.Model):
    """Le modele de fiche de poste (W2-06 Δ7-8). Une version par
    enregistrement : on en cree une nouvelle plutot que de reecrire celle
    qu'une demande a deja utilisee."""

    _name = "his.hr.job.description"
    _description = "Job Description Template"
    _order = "version desc"
    _rec_name = "version"

    version = fields.Integer(readonly=True, copy=False)
    body = fields.Html(required=True)
    active = fields.Boolean(default=True)

    @api.model_create_multi
    def create(self, vals_list):
        last = self.with_context(active_test=False).search([], limit=1).version or 0
        for offset, vals in enumerate(vals_list, start=1):
            vals["version"] = last + offset
        return super().create(vals_list)

    @api.depends("version")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = self.env._("Version %s", rec.version)

    @api.model
    def _his_current(self):
        return self.sudo().search([], limit=1)
