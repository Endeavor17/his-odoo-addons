from odoo import api, fields, models


class HisHrGpecTableLine(models.Model):
    """Tableau GPEC (Δ9) : une ligne par fiche et par poste, photo figee au moment de la decision."""

    _name = "his.hr.gpec.table.line"
    _description = "GPEC Table Line"
    _order = "sheet_id, job_id"

    campaign_id = fields.Many2one("his.hr.gpec.campaign", required=True, index=True, ondelete="cascade")
    sheet_id = fields.Many2one("his.hr.gpec.sheet", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(related="campaign_id.company_id", store=True)
    job_id = fields.Many2one("hr.job", string="Job Position")
    headcount = fields.Integer()
    planned_next = fields.Integer(string="Planned Next Year")
    departures = fields.Integer(string="Planned Departures")
    dep_departure = fields.Integer(string="Departures Filed")
    dep_non_renewal = fields.Integer(string="Non-Renewals")
    dep_retirement = fields.Integer(string="Retirements")
    gaps = fields.Integer(string="Skill Gaps")
    cat_star = fields.Integer(string="Star")
    cat_high_potential = fields.Integer(string="High Potential")
    cat_solid = fields.Integer(string="Solid Contributor")
    cat_to_develop = fields.Integer(string="To Develop")
    cat_at_risk = fields.Integer(string="At Risk")
    cat_other = fields.Integer(string="Other Category")
    open_requests = fields.Integer(string="Open Job Requests")

    @api.model
    def _his_build(self, campaigns):
        """Tache 4."""
        return True
