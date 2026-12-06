"""Le monde des tests de Mon espace : celui de la QVP (fige au 9 mars 2027), un
droit annuel pour la salariee et de quoi poser des taches."""

from datetime import date

from odoo.tools.safe_eval import safe_eval

from odoo.addons.his_hr_qvp.tests.common import HisQvpCase


class HisSpaceCase(HisQvpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Activity = cls.env["mail.activity"]
        cls.annual = cls.env.ref("his_hr_leave.leave_type_annual")
        cls.env["hr.leave.allocation"].create(
            {
                "employee_id": cls.employee.id,
                "holiday_status_id": cls.annual.id,
                "number_of_days": 10,
                "date_from": date(2027, 1, 1),
                "date_to": date(2027, 12, 31),
            }
        ).action_approve()

    def _leave(self, start=date(2027, 4, 18), end=date(2027, 4, 18), user=None, employee=None):
        return (
            self.env["hr.leave"]
            .with_user(user or self.employee_user)
            .create(
                {
                    "employee_id": (employee or self.employee).id,
                    "holiday_status_id": self.annual.id,
                    "request_date_from": start,
                    "request_date_to": end,
                }
            )
        )

    def _task(self, record, user, summary="Do it"):
        return self.Activity.create(
            {
                "res_model_id": self.env["ir.model"]._get_id(record._name),
                "res_id": record.id,
                "user_id": user.id,
                "summary": summary,
                "activity_type_id": self.env.ref("mail.mail_activity_data_todo").id,
            }
        )

    def _todo(self, user):
        """La liste A traiter telle que l'action la filtre pour cette personne."""
        domain = safe_eval(self.env.ref("his_hr_space.action_his_todo").domain, {"uid": user.id})
        self.env.invalidate_all()
        return self.Activity.with_user(user).search(domain)
