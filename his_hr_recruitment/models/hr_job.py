from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

# Poses par la demande de poste et les boutons (sudo) : « readonly » n'arrete pas un appel RPC.
SET_BY_REQUEST = {"his_request_id", "his_requester_id", "his_salary_min", "his_salary_max", "his_published"}


class HrJob(models.Model):
    _inherit = "hr.job"

    his_staff = fields.Boolean(string="Staff Recruitment", help="Recruited through the staff pipeline.")
    his_request_id = fields.Many2one("his.hr.job.request", string="Job Request", readonly=True, copy=False)
    his_requester_id = fields.Many2one("res.users", string="Requester", readonly=True, copy=False)
    his_salary_min = fields.Monetary(
        string="Decided Salary From",
        readonly=True,
        copy=False,
        currency_field="his_currency_id",
        groups="hr.group_hr_user",
    )
    his_salary_max = fields.Monetary(
        string="Decided Salary To",
        readonly=True,
        copy=False,
        currency_field="his_currency_id",
        groups="hr.group_hr_user",
    )
    his_currency_id = fields.Many2one("res.currency", compute="_compute_his_currency")
    his_pool_checked = fields.Boolean(
        string="Talent Pool Checked", help="The talent pool and internal candidates were reviewed before publishing."
    )
    his_published = fields.Boolean(string="Published on the Website", readonly=True, copy=False)
    his_closing_date = fields.Date(string="Applications Close On")

    def _compute_his_currency(self):
        for job in self:
            job.his_currency_id = (job.company_id or self.env.company).currency_id

    @api.model_create_multi
    def create(self, vals_list):
        jobs = super().create(vals_list)
        if not self.env.su and any(job[f] for job in jobs.sudo() for f in SET_BY_REQUEST):
            raise AccessError(_("The job request and the publication are set by their buttons only."))
        return jobs

    def write(self, vals):
        if SET_BY_REQUEST & vals.keys() and not self.env.su:
            raise AccessError(_("The job request and the publication are set by their buttons only."))
        return super().write(vals)

    def action_his_publish(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_talent")):
            raise AccessError(_("Only Talent Acquisition publishes a job."))
        for job in self:
            if not job.his_staff or job.sudo().his_request_id.state != "approved":
                raise UserError(_("Only a job with an approved job request is published."))
            if not job.his_pool_checked:
                raise UserError(_("Check the talent pool and the internal candidates before publishing (p.1 Δ3)."))
        self.sudo().his_published = True

    def action_his_unpublish(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_talent")):
            raise AccessError(_("Only Talent Acquisition unpublishes a job."))
        self.sudo().his_published = False

    @api.model
    def _his_open_domain(self):
        """Les postes que le site affiche (point d'entree public)."""
        return [
            ("his_staff", "=", True),
            ("his_published", "=", True),
            ("active", "=", True),
            "|",
            ("his_closing_date", "=", False),
            ("his_closing_date", ">=", fields.Date.today()),
        ]
