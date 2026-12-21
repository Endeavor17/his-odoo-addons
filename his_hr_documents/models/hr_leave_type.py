from odoo import fields, models


class HrLeaveType(models.Model):
    _inherit = "hr.leave.type"

    # Spec 9.9: the form printed at validation for this type (exit permit, exit authorisations); empty = the
    # leave certificate.
    his_doc_report_id = fields.Many2one(
        "ir.actions.report",
        string="Form Printed at Validation",
        domain=[("model", "=", "hr.leave"), ("report_type", "=", "py3o")],
        help="Printed on the company letterhead when the time off is validated, and filed in the employee's file. "
        "Empty: the standard leave certificate.",
    )
    his_doc_request_report_id = fields.Many2one(
        "ir.actions.report",
        string="Paper Request Form",
        domain=[("model", "=", "hr.leave"), ("report_type", "=", "py3o")],
        help="HR's paper form of the request, printed from the time off for the signatures (Print the Form).",
    )
    his_doc_type_id = fields.Many2one(
        "his.hr.document.type", string="Filed As", help="Document type of the printed form in the employee's file."
    )
    his_system_only = fields.Boolean(
        string="Created by Odoo Only",
        help="Nobody requests or changes this time off by hand: Odoo creates it from another record "
        "(Business Mission: the mission order).",
    )
