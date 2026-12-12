from odoo import _, fields, models
from odoo.exceptions import UserError

from ..models.his_acad_need import check_group


class HisAcadBookWizard(models.TransientModel):
    """1.5: after the phone call, Faculty Affairs books a slot for the candidate."""

    _name = "his.acad.book.wizard"
    _description = "Schedule a Teacher Interview"

    applicant_id = fields.Many2one("hr.applicant", required=True, readonly=True, ondelete="cascade")
    job_id = fields.Many2one(related="applicant_id.job_id")
    slot_id = fields.Many2one("his.hr.interview.slot", string="Time", required=True, ondelete="cascade")

    def action_book(self):
        self.ensure_one()
        check_group(self.env, "hr")
        app = self.applicant_id
        if app.sudo().his_acad_state != "shortlisted" or not app._his_acad_validated_needs():
            raise UserError(_("Book an interview for a shortlisted applicant of a validated list."))
        if not self.slot_id._his_book(app):
            raise UserError(_("This time was just taken or is no longer open: choose another one."))
        return {"type": "ir.actions.act_window_close"}
