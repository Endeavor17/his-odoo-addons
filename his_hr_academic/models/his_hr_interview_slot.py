from odoo import fields, models


class HisHrInterviewSlot(models.Model):
    _inherit = "his.hr.interview.slot"

    job_id = fields.Many2one(domain=["|", ("his_staff", "=", True), ("his_academic", "=", True)])

    def action_no_show(self):
        academic = self.filtered(lambda s: s.sudo().applicant_id.his_is_academic)
        result = super().action_no_show()
        for slot in academic.sudo():
            app = slot.applicant_id
            app.his_acad_grid_input_id.filtered(lambda i: i.state != "done").unlink()
            app.activity_ids.action_feedback()
            if app.his_acad_state == "interview_scheduled":
                app.his_acad_state = "shortlisted"
                app._his_acad_log("No-show")
        return result
