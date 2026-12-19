from odoo import api, fields, models
from odoo.tools.float_utils import float_round


class HisHrDeparture(models.Model):
    _inherit = "his.hr.departure"

    # Calcules a la date d'effet, corrigeables par la RH (trace dans le fil).
    leave_balance_days = fields.Float(
        compute="_compute_his_balances", store=True, readonly=False, tracking=True, groups="hr.group_hr_user"
    )
    overtime_hours = fields.Float(
        compute="_compute_his_balances", store=True, readonly=False, tracking=True, groups="hr.group_hr_user"
    )

    @api.depends("employee_id", "effective_date")
    def _compute_his_balances(self):
        annual = self.env.ref("his_hr_leave.leave_type_annual")
        for dep in self:
            emp, day = dep.employee_id.sudo(), dep.effective_date
            if not emp or not day:
                dep.leave_balance_days = dep.overtime_hours = 0.0
                continue
            allocations = (
                self.env["hr.leave.allocation"]
                .sudo()
                .search(
                    [
                        ("employee_id", "=", emp.id),
                        ("holiday_status_id", "=", annual.id),
                        ("state", "=", "validate"),
                        ("date_from", "<=", day),
                        "|",
                        ("date_to", "=", False),
                        ("date_to", ">=", day),
                    ]
                )
            )
            taken = 0.0
            if allocations:
                # shortcut: un conge a cheval sur la date d'effet compte en entier ; a affiner si la paie le demande.
                taken = sum(
                    self.env["hr.leave"]
                    .sudo()
                    .search(
                        [
                            ("employee_id", "=", emp.id),
                            ("holiday_status_id", "=", annual.id),
                            ("state", "=", "validate"),
                            ("request_date_from", ">=", min(allocations.mapped("date_from"))),
                            ("request_date_from", "<=", day),
                        ]
                    )
                    .mapped("number_of_days")
                )
            start, _end = emp._his_reference_period(day)
            accrued = emp._his_entitlement(start, day)
            balance = sum(allocations.mapped("number_of_days")) - taken + accrued
            dep.leave_balance_days = float_round(balance * 2, 0, rounding_method="HALF-UP") / 2

            # Heures supplementaires a recuperer et pas encore prises (02c) ; les heures payees
            # partent avec la feuille du mois.
            recovery_credits = (
                self.env["hr.leave.allocation"]
                .sudo()
                .search(
                    [
                        ("employee_id", "=", emp.id),
                        ("holiday_status_id", "=", self.env.ref("his_hr_time.leave_type_recovery").id),
                        ("state", "=", "validate"),
                        ("date_from", "<=", day),
                    ]
                )
            )
            dep.overtime_hours = sum(recovery_credits.mapped("his_remaining_hours"))
