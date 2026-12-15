from odoo import fields, models


class HisTemplateLog(models.Model):
    """Who changed which document template, when and how. Written in sudo by the buttons only."""

    _name = "his.template.log"
    _description = "Document Template Change"
    _order = "id desc"
    _rec_name = "report_id"

    report_id = fields.Many2one("ir.actions.report", string="Document", required=True, index=True, ondelete="cascade")
    action = fields.Selection(
        [
            ("upload", "Uploaded"),
            ("apply", "Draft applied"),
            ("restore", "Previous restored"),
            ("reset", "Reset to default"),
        ],
        required=True,
    )
    note = fields.Text(string="Fields removed on purpose")
    create_uid = fields.Many2one("res.users", string="Changed by", readonly=True)
    create_date = fields.Datetime(string="Changed on", readonly=True)
