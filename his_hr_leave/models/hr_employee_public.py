from odoo import api, fields, models


class HrEmployeePublic(models.Model):
    _inherit = "hr.employee.public"

    his_fitness = fields.Selection(
        [("fit", "Fit"), ("fit_restricted", "Fit With Restrictions"), ("unfit", "Unfit")],
        string="Fitness for Work",
        compute="_compute_his_fitness_public",
    )

    @api.depends_context("uid")
    def _compute_his_fitness_public(self):
        """Apte / inapte, pour la responsable de l'equipe et la RH seulement,
        jamais le detail des reserves (W2-03 Δ8)."""
        me = self.env.user.employee_ids
        hr = self.env.user.has_group("hr.group_hr_user")
        team = self.env["hr.employee"].sudo().search([("id", "child_of", me.ids)]) - me if me else me
        for emp in self:
            visible = hr or emp.id in team.ids
            emp.his_fitness = (visible and self.env["hr.employee"].sudo().browse(emp.id).his_fitness) or False
