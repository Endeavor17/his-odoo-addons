from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class HisHrJobRequestOpinion(models.Model):
    """Avis prives sur une demande (W2-06 Δ3) : chacun ecrit le sien sans lire
    celui de l'autre, le directeur les lit tous. Un champ a groupes ne suffit
    pas : la Responsable RH herite du groupe Recrutement."""

    _name = "his.hr.job.request.opinion"
    _description = "Job Request Opinion"
    _order = "id"

    request_id = fields.Many2one("his.hr.job.request", required=True, ondelete="cascade", index=True)
    author_id = fields.Many2one("res.users", required=True, readonly=True, default=lambda self: self.env.user)
    role = fields.Selection([("talent", "Talent Acquisition"), ("head", "HR Manager")], readonly=True)
    body = fields.Html(string="Opinion", required=True)

    @api.model_create_multi
    def create(self, vals_list):
        head = self.env.user.has_group("his_hr_dossier.group_hr_head")
        for vals in vals_list:
            vals["author_id"] = self.env.uid
            vals["role"] = "head" if head else "talent"
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and {"author_id", "role"} & vals.keys():
            raise AccessError(_("An opinion keeps its author."))
        return super().write(vals)
