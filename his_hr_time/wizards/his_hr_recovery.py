from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

GROUP_DIRECTOR = "his_hr_dossier.group_hr_director"


class HisHrRecoveryPlan(models.TransientModel):
    """La responsable fixe le jour de recuperation avec le salarie, en une saisie (02c Δ2)."""

    _name = "his.hr.recovery.plan"
    _description = "Plan a Recovery Day"

    allocation_id = fields.Many2one("hr.leave.allocation", string="Recovery Credit", required=True)
    employee_id = fields.Many2one(related="allocation_id.employee_id")
    date = fields.Date(string="Day", required=True)
    hours = fields.Float(required=True)

    def action_confirm(self):
        self.ensure_one()
        self.allocation_id._his_check_planner()
        if self.date < fields.Date.context_today(self):
            raise UserError(_("Choose a day from today on."))
        self.allocation_id._his_create_leave(self.date, self.hours)
        self.allocation_id.sudo().activity_ids.unlink()
        return {"type": "ir.actions.act_window_close"}


class HisHrRecoveryDerogation(models.TransientModel):
    """La decision ecrite de la direction quand la recuperation ne peut pas etre prise
    a temps (02c Δ5) : report date, date imposee ou paiement exceptionnel (Δ6)."""

    _name = "his.hr.recovery.derogation"
    _description = "Recovery Derogation"

    allocation_id = fields.Many2one("hr.leave.allocation", string="Recovery Credit", required=True)
    employee_id = fields.Many2one(related="allocation_id.employee_id")
    decision = fields.Selection(
        [("postpone", "Postpone to a Date"), ("impose", "Impose a Day"), ("pay", "Pay the Hours Left")],
        required=True,
        default="postpone",
    )
    date = fields.Date()
    hours = fields.Float()

    def action_confirm(self):
        self.ensure_one()
        if not self.env.su and not self.env.user.has_group(GROUP_DIRECTOR):
            raise AccessError(_("Only the executive director decides a recovery derogation."))
        self.allocation_id._his_check_recovery()
        credit = self.allocation_id.sudo()
        if credit.employee_id.user_id == self.env.user:
            raise AccessError(_("You cannot decide on your own recovery."))
        if credit.his_derogation != "asked":
            raise UserError(_("No derogation was asked for this recovery."))
        today = fields.Date.context_today(self)
        if self.decision == "pay":
            if credit.his_paid_hours:
                raise UserError(_("These hours were already paid once: postpone or impose a day for the rest."))
            self.allocation_id._his_check_paid_month(today)
            credit._his_lock()
            # Le credit s'arrete au jour du paiement : le tableau de bord ne montre plus ces heures ensuite.
            credit.write(
                {
                    "date_to": min(credit.date_to, today),
                    "his_paid_hours": credit.his_remaining_hours,
                    "his_paid_date": today,
                    "his_derogation": "paid",
                }
            )
        else:
            if not self.date or self.date < today:
                raise UserError(_("Choose a day from today on."))
            if self.decision == "postpone":
                if self.date <= credit.date_to:
                    raise UserError(_("Postpone to a date after the current deadline (%s).", credit.date_to))
                credit.write({"date_to": self.date, "his_derogation": "postponed", "his_reminded": False})
            else:
                if self.date > credit.date_to:
                    credit.date_to = self.date
                credit._his_create_leave(self.date, self.hours or credit.his_remaining_hours)
                credit.his_derogation = "imposed"
        credit.activity_ids.unlink()
        credit.message_post(
            body=_(
                "Derogation decided: %s", dict(self._fields["decision"]._description_selection(self.env))[self.decision]
            )
        )
        return {"type": "ir.actions.act_window_close"}
