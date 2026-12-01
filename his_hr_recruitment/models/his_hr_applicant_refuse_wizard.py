from odoo import fields, models


class HisHrApplicantRefuseWizard(models.TransientModel):
    _name = "his.hr.applicant.refuse.wizard"
    _description = "Refuse a Staff Candidate"

    applicant_id = fields.Many2one("hr.applicant", required=True)
    reason_id = fields.Many2one("hr.applicant.refuse.reason", string="Reason", required=True)

    def action_refuse(self):
        self.ensure_one()
        self.applicant_id.action_his_reject(self.reason_id.id)
