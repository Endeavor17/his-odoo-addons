from odoo import _, models
from odoo.exceptions import UserError


class HrApplicant(models.Model):
    _inherit = "hr.applicant"

    def website_form_input_filter(self, request, values):
        """The core /website/form/hr.applicant (opened by website_hr_recruitment): published
        staff jobs only. Teaching calls go through /his/acad/jobs/apply (CV check, captcha)."""
        job = self.env["hr.job"].sudo().browse(values.get("job_id") or [])
        if not job or not job.is_published or job.his_academic:
            raise UserError(_("This job does not take applications here."))
        return super().website_form_input_filter(request, values)
