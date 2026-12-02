"""Le monde des tests paie : celui du pointage (mardi 9 mars 2027), fevrier
2027 clos (20 jours ouvres), des rubriques PC Paie posees."""

from datetime import date

from odoo.addons.his_hr_time.tests.common import HisTimeCase

FEB = date(2027, 2, 1)
MAR = date(2027, 3, 1)


class HisPayCase(HisTimeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for item in cls.env["his.hr.pay.item"].search([]):
            item.rubric_code = "R-%s" % item.code
        cls.Sheet = cls.env["his.hr.pay.sheet"]
        cls.annual = cls.env.ref("his_hr_leave.leave_type_annual")
        cls.env["hr.leave.allocation"].create(
            {
                "name": "Annual",
                "employee_id": cls.employee.id,
                "holiday_status_id": cls.annual.id,
                "number_of_days": 10,
                "date_from": date(2026, 7, 1),
                "date_to": date(2027, 6, 30),
            }
        ).action_approve()

    def item(self, name):
        return self.env.ref("his_hr_pay.item_%s" % name)

    def _leave(self, leave_type, first, last, employee=None):
        leave = self.env["hr.leave"].create(
            {
                "employee_id": (employee or self.employee).id,
                "holiday_status_id": leave_type.id,
                "request_date_from": first,
                "request_date_to": last,
            }
        )
        leave.action_approve(check_state=False)
        if leave.state != "validate":
            leave._action_validate()
        return leave

    def _anomaly(self, day, kind, state, minutes, employee=None, reason=None):
        return self.Anomaly.sudo().create(
            {
                "employee_id": (employee or self.employee).id,
                "work_date": day,
                "kind": kind,
                "state": state,
                "minutes": minutes,
                "reason_id": reason and self.env.ref("his_hr_time.reason_%s" % reason).id,
            }
        )

    def _overtime(self, day, hours, rate=1.5, status="approved", employee=None):
        return (
            self.env["hr.attendance.overtime.line"]
            .sudo()
            .create(
                {
                    "employee_id": (employee or self.employee).id,
                    "date": day,
                    "duration": hours,
                    "amount_rate": rate,
                    "status": status,
                }
            )
        )

    def _february(self):
        """Conge annuel du 15 au 17, absence acceptee le 1er, injustifiee le 2,
        25 min de retard injustifie le 3, retard accepte le 4, 4 h sup a 150 % le 5."""
        self._leave(self.annual, date(2027, 2, 15), date(2027, 2, 17))
        self._anomaly(date(2027, 2, 1), "absence", "accepted", 480, reason="transport")
        self._anomaly(date(2027, 2, 2), "absence", "unjustified", 480)
        self._anomaly(date(2027, 2, 3), "late", "unjustified", 25)
        self._anomaly(date(2027, 2, 4), "late", "accepted", 30)
        self._overtime(date(2027, 2, 5), 4)

    def _sheet(self, month=FEB):
        sheet = self.Sheet.with_user(self.attendance_user).create({"month": month})
        sheet.action_compute()
        return sheet

    def _quantities(self, sheet, employee=None):
        employee = employee or self.employee
        return {
            line.item_id: line.quantity for line in sheet.line_ids.filtered(lambda line: line.employee_id == employee)
        }

    def _locked(self, month=FEB):
        sheet = self._sheet(month)
        sheet.action_lock(force_reason="test" if sheet.issue_ids else False)
        return sheet

    def _exported(self, month=FEB):
        sheet = self._locked(month)
        return sheet, sheet.with_user(self.payroll_user).action_export()
