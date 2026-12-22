from odoo.tests import TransactionCase

GROUPS = ("hr", "pedagogy", "director", "quality", "campus", "integration", "finance", "validator", "pfe")


class HisAcadCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Users = cls.env["res.users"].with_context(no_reset_password=True)
        cls.users = {}
        for key in GROUPS:
            cls.users[key] = Users.create(
                {
                    "name": f"Acad {key}",
                    "login": f"acad.{key}@his.test",
                    "group_ids": [(6, 0, [cls.env.ref(f"his_hr_academic.group_acad_{key}").id])],
                }
            )
        cls.plain = Users.create(
            {
                "name": "Acad plain",
                "login": "acad.plain@his.test",
                "group_ids": [(6, 0, cls.env.ref("base.group_user").ids)],
            }
        )

    def _send_offer(self, sheet, accept=None):
        """The whole way of HR-03: handed over, priced, validated, sent, then answered (accept True or False)."""
        sheet.with_user(self.users["pedagogy"]).action_submit()
        for line in sheet.line_ids.with_user(self.users["hr"]).filtered(lambda line: not line.hourly_rate):
            line.write({"hourly_rate": 3000, "rate_reason": "No grade yet"})
        self._validate_and_send(sheet)
        if accept is not None:
            sheet.sudo()._his_answer(accept, "Too far" if not accept else False)
        return sheet

    def _validate_and_send(self, sheet):
        sheet.with_user(self.users["hr"]).action_submit_validation()
        sheet.with_user(self.users["validator"]).action_validate()
        sheet.with_user(self.users["hr"]).action_send()
