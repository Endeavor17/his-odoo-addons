from odoo import api, fields, models


class HisAcademicSemester(models.Model):
    _inherit = "his.academic.semester"

    # R5-6: the semester the FLP sheet's rows belong to (the sheet has no semester column).
    his_flp_current = fields.Boolean(
        string="Receives FLP Rows", copy=False, help="The FLP sheet's rows (Flipped courses) go to this semester."
    )
    _one_flp_semester = models.UniqueIndex("(his_flp_current) WHERE his_flp_current")
    # R6-2: the Registrar tab whose attendance rows belong to this semester (W3).
    his_acad_attendance_tab = fields.Char(
        string="Registrar Attendance Tab",
        copy=False,
        help="Tab name of the Registrar sheet, e.g. FALL 26 I COURSES TRACKING.",
    )
    # R7-1: the Faculty Affairs tab whose courses belong to this semester (W2).
    his_acad_catalogue_tab = fields.Char(
        string="Catalogue Tab",
        copy=False,
        help="Tab name of the Faculty Affairs sheet, e.g. SPRING27 I Teachers Final Affiliation.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        if any(vals.get("his_flp_current") for vals in vals_list):
            self.sudo().search([("his_flp_current", "=", True)]).his_flp_current = False
            self.env.flush_all()
        return super().create(vals_list)

    def write(self, vals):
        if vals.get("his_flp_current"):
            self[-1:]._his_only_flp_semester()
        return super().write(vals)

    def _his_only_flp_semester(self):
        if self:
            others = self.sudo().search([("his_flp_current", "=", True), ("id", "!=", self.id)])
            others.his_flp_current = False
            others.flush_recordset(["his_flp_current"])  # before the new tick, or the index refuses it
