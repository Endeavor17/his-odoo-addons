from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.misc import format_date

SCORES = [("1", "1"), ("2", "2"), ("3", "3"), ("4", "4"), ("5", "5")]


class HisHrQvpRating(models.Model):
    """La satisfaction du responsable pour un salarie, un mois (W2-10 Δ1, Rec. 39).
    Le salarie ne la voit jamais ; Talent et la Responsable RH la lisent."""

    _name = "his.hr.qvp.rating"
    _description = "Manager Satisfaction Rating"
    _order = "campaign_id desc, employee_id"
    _rec_name = "employee_id"

    campaign_id = fields.Many2one("his.hr.qvp.campaign", required=True, ondelete="cascade", index=True, readonly=True)
    month = fields.Date(related="campaign_id.month", store=True)
    employee_id = fields.Many2one("hr.employee", required=True, ondelete="cascade", index=True, readonly=True)
    manager_id = fields.Many2one("res.users", string="Manager", required=True, index=True, readonly=True)
    score = fields.Selection(SCORES, string="Satisfaction (1-5)")
    example = fields.Text(string="Concrete Example")
    locked = fields.Boolean(compute="_compute_locked")
    his_month_label = fields.Char(string="Month Name", compute="_compute_his_month_label")

    _campaign_employee_uniq = models.Constraint(
        "unique(campaign_id, employee_id)", "One rating per employee and month."
    )

    @api.depends("month")
    @api.depends_context("lang")
    def _compute_his_month_label(self):
        for rating in self:
            # « decembre 2026 » : le widget date n'affiche que le jour et le mois.
            rating.his_month_label = format_date(self.env, rating.month, date_format="MMMM y") if rating.month else ""

    @api.depends("campaign_id.state")
    def _compute_locked(self):
        for rating in self:
            rating.locked = rating.sudo().campaign_id.state != "open"

    @api.constrains("score", "example")
    def _check_example(self):
        for rating in self:
            if rating.score and not (rating.example or "").strip():
                raise ValidationError(_("Give a concrete example with the score of %s.", rating.employee_id.name))

    def write(self, vals):
        if not self.env.su:
            if set(vals) - {"score", "example"}:
                raise AccessError(_("A manager only writes the score and the example."))
            for rating in self:
                if rating.manager_id != self.env.user:
                    raise AccessError(_("You only rate your own team."))
                if rating.locked:
                    raise UserError(_("The month is closed: the rating of %s is locked.", rating.employee_id.name))
        return super().write(vals)
