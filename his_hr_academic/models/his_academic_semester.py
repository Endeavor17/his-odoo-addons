from odoo import api, fields, models


class HisAcademicSemester(models.Model):
    _inherit = "his.academic.semester"

    # R5-6: the semester the FLP sheet's rows belong to (the sheet has no semester column).
    his_flp_current = fields.Boolean(
        string="Receives FLP Rows", copy=False, help="The FLP sheet's rows (Flipped courses) go to this semester."
    )

    @api.model_create_multi
    def create(self, vals_list):
        semesters = super().create(vals_list)
        semesters.filtered("his_flp_current")[-1:]._his_only_flp_semester()
        return semesters

    def write(self, vals):
        res = super().write(vals)
        if vals.get("his_flp_current"):
            self[-1:]._his_only_flp_semester()
        return res

    def _his_only_flp_semester(self):
        if self:
            self.sudo().search([("his_flp_current", "=", True), ("id", "!=", self.id)]).his_flp_current = False
