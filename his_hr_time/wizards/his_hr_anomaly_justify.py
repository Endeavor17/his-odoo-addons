from odoo import fields, models


class HisHrAnomalyJustify(models.TransientModel):
    _name = "his.hr.anomaly.justify"
    _description = "Justify Attendance Anomalies"

    anomaly_ids = fields.Many2many("his.hr.time.anomaly", string="Anomalies", required=True)
    reason_id = fields.Many2one("his.hr.absence.reason", string="Reason", required=True)
    note = fields.Text(string="Explanation")
    file = fields.Binary(string="Supporting Document")
    filename = fields.Char()

    def action_justify(self):
        self.ensure_one()
        self.anomaly_ids.action_his_justify(self.reason_id, self.note, self.file, self.filename)
        return {"type": "ir.actions.act_window_close"}
