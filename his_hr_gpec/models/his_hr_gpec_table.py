from dateutil.relativedelta import relativedelta
from odoo import api, fields, models

from .common import CATEGORY_COLUMNS, _param_int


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
    def _his_build(self, sheets):
        """Rebatit les lignes des fiches donnees (en sudo), a partir du placement de la campagne."""
        today = fields.Date.context_today(self)
        horizon = today + relativedelta(months=12)
        age = _param_int(self.env, "his_hr.gpec_retirement_age", 60)
        # Une categorie livree peut avoir ete supprimee par la RH : ses revues vont dans « autre ».
        refs = {xid: self.env.ref("his_hr_gpec.%s" % xid, raise_if_not_found=False) for xid in CATEGORY_COLUMNS}
        columns = {ref.id: CATEGORY_COLUMNS[xid] for xid, ref in refs.items() if ref}
        Employee = self.env["hr.employee"].sudo()
        for campaign in sheets.campaign_id:
            placement = campaign._his_assign()
            for sheet in sheets.filtered(lambda s, c=campaign: s.campaign_id == c):
                key = (sheet.kind, sheet.department_id.id or False)
                employees = Employee.browse([e for e, k in placement.items() if k == key])
                reviews = sheet.review_ids
                self.sudo().search([("sheet_id", "=", sheet.id)]).unlink()
                vals_list = []
                jobs = list(employees.job_id)
                if employees.filtered(lambda e: not e.job_id):
                    jobs.append(self.env["hr.job"])
                for job in jobs:
                    team = employees.filtered(lambda e, j=job: e.job_id == j)
                    if not team:
                        continue
                    job_reviews = reviews.filtered(lambda r, t=team: r.employee_id in t)
                    filed = (
                        self.env["his.hr.departure"]
                        .sudo()
                        .search(
                            [
                                ("employee_id", "in", team.ids),
                                ("state", "!=", "cancelled"),
                                ("effective_date", ">=", today),
                                ("effective_date", "<=", horizon),
                            ]
                        )
                        .employee_id
                    )
                    ending = job_reviews.filtered(
                        lambda r, done=sheet.state == "done": any(
                            a.kind == "non_renewal" and (a.decision == "approved" if done else a.decision != "rejected")
                            for a in r.action_ids
                        )
                    ).employee_id
                    retiring = team.filtered(
                        lambda e: e.birthday and today <= e.birthday + relativedelta(years=age) <= horizon
                    )
                    vals = {
                        "campaign_id": campaign.id,
                        "sheet_id": sheet.id,
                        "job_id": job.id,
                        "headcount": len(team),
                        "planned_next": self._his_planned(job, campaign.year + 1),
                        "dep_departure": len(filed),
                        "dep_non_renewal": len(ending),
                        "dep_retirement": len(retiring),
                        "departures": len(filed | ending | retiring),
                        "gaps": len(job_reviews.filtered(lambda r: r.gap_state == "gap")),
                        "open_requests": self._his_open_requests(job),
                    }
                    for review in job_reviews.filtered("category_id"):
                        col = columns.get(review.category_id.id, "cat_other")
                        vals[col] = vals.get(col, 0) + 1
                    vals_list.append(vals)
                self.sudo().create(vals_list)
        return True

    @api.model
    def _his_planned(self, job, year):
        if not job:
            return 0
        return (
            self.env["his.hr.headcount.plan"]
            .sudo()
            .search([("job_id", "=", job.id), ("year", "=", year)], limit=1)
            .planned
        )

    @api.model
    def _his_open_requests(self, job):
        if not job:
            return 0
        requests = self.env["his.hr.job.request"].sudo().search([("job_id", "=", job.id), ("state", "=", "approved")])
        return len(requests.filtered(lambda r: r.headcount > r.hired_count))
