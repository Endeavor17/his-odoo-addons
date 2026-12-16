from odoo import models


class HrLeaveGenerateMultiWizard(models.TransientModel):
    """Une fermeture posee pour toute la societe n'approuve ni son propre conge ni ceux de la RH :
    ceux-la partent en demande, vers qui en decide."""

    _inherit = "hr.leave.generate.multi.wizard"

    def _get_employees_from_allocation_mode(self):
        """Le coeur refuse ou decoupe d'abord les conges deja poses sur la periode : qui en a un dont
        l'utilisateur ne decide pas garde le sien, et ne bloque pas les autres."""
        employees = super()._get_employees_from_allocation_mode()
        posed = (
            self.env["hr.leave"]
            .sudo()
            .search(
                [
                    ("employee_id", "in", employees.ids),
                    ("state", "not in", ("cancel", "refuse")),
                    ("request_date_from", "<=", self.date_to),
                    ("request_date_to", ">=", self.date_from),
                ]
            )
            .sudo(self.env.su)
        )
        return employees - posed.filtered(lambda lv: lv._his_decider_refusal()).employee_id

    def action_generate_time_off(self):
        action = super().action_generate_time_off()
        # Cree sans tache (creation en masse) : ceux qui attendent une decision en ont besoin d'une.
        waiting = self.env["hr.leave"].sudo().search([*action["domain"], ("state", "=", "confirm")])
        waiting.with_context(mail_activity_automation_skip=False, leave_fast_create=False).activity_update()
        return action

    def _prepare_employees_holiday_values(self, employees, date_from_tz, date_to_tz):
        vals_list = super()._prepare_employees_holiday_values(employees, date_from_tz, date_to_tz)
        if self.holiday_status_id.leave_validation_type != "no_validation":
            Leave = self.env["hr.leave"]
            for vals in vals_list:
                if (
                    vals["state"] != "confirm"
                    and Leave.new({"employee_id": vals["employee_id"]})._his_decider_refusal()
                ):
                    vals["state"] = "confirm"
        return vals_list
