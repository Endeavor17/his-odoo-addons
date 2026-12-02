from odoo import _, fields, models
from odoo.exceptions import UserError


class HisHrTrainingRegister(models.TransientModel):
    """Inscrire des participants : depuis les besoins (regroupes par salarie)
    ou directement des salaries (W2-07 Δ7)."""

    _name = "his.hr.training.register"
    _description = "Register Training Participants"

    event_id = fields.Many2one("event.event", required=True)
    need_ids = fields.Many2many(
        "his.hr.training.need",
        string="From Needs",
        domain="[('state', 'in', ('open', 'planned')), ('employee_id', '!=', False)]",
    )
    employee_ids = fields.Many2many("hr.employee", string="Employees")

    def action_confirm(self):
        self.ensure_one()
        event = self.event_id
        event._his_check_training_user()
        if event.his_training_state not in ("draft", "documents", "exception", "ready", "confirmed"):
            raise UserError(_("%s no longer takes participants.", event.name))
        if self.need_ids:
            event.action_his_register_needs(self.need_ids)
        registered = event.sudo().registration_ids.filtered(lambda r: r.state != "cancel").his_employee_id
        for employee in self.employee_ids - registered:
            event._his_register(employee)
        return {"type": "ir.actions.act_window_close"}
