from odoo.tests import TransactionCase

GROUPS = ("hr", "pedagogy", "director", "quality", "campus", "integration", "finance")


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
