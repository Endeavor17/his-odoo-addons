"""Ce que le client recoit de Mon espace : jamais la donnee privee d'un collegue, et un
cout de page qui ne grandit pas avec le departement."""

import json
from datetime import date

from odoo.tests import tagged

from .common import HisSpaceCase


@tagged("post_install", "-at_install")
class TestSpacePrivacy(HisSpaceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.secret_type = cls.env["hr.leave.type"].create(
            {
                "name": "Secret Sick Leave (privacy)",
                "requires_allocation": False,
                "leave_validation_type": "no_validation",
            }
        )
        cls.colleague = cls.env["hr.employee"].create(
            {
                "name": "Nadia Colleague",
                "department_id": cls.dept_a.id,
                "parent_id": cls.manager_emp.id,
                "birthday": date(1985, 7, 14),
                "contract_date_start": date(2027, 3, 1),
            }
        )
        cls.env["hr.leave.allocation"].create(
            {
                "employee_id": cls.colleague.id,
                "holiday_status_id": cls.annual.id,
                "number_of_days": 37.5,
                "date_from": date(2027, 1, 1),
                "date_to": date(2027, 12, 31),
            }
        ).action_approve()
        cls._his_off(cls.colleague)

    @classmethod
    def _his_off(cls, employee):
        leave = cls.env["hr.leave"].create(
            {
                "employee_id": employee.id,
                "holiday_status_id": cls.secret_type.id,
                "request_date_from": date(2027, 3, 9),
                "request_date_to": date(2027, 3, 9),
                "private_name": "Secret reason (privacy)",
            }
        )
        if leave.state != "validate":
            leave._action_validate(check_state=False)

    def _spec(self, user):
        """La specification que le client web envoie pour le formulaire de Mon espace."""
        views = self.env["his.hr.space"].with_user(user).get_views([(False, "form")])
        models = views["models"]

        def spec(model, depth=0):
            out = {}
            for name, desc in models[model]["fields"].items():
                relation = desc.get("relation")
                if desc["type"] in ("one2many", "many2many") and relation in models and not depth:
                    out[name] = {"fields": spec(relation, 1)}
                elif desc["type"] in ("many2one", "one2many", "many2many"):
                    out[name] = {"fields": {"display_name": {}}}
                else:
                    out[name] = {}
            return out

        return spec("his.hr.space")

    def _page(self, user):
        self.env.invalidate_all()
        action = self.env["his.hr.space"].with_user(user).action_his_open()
        space = self.env["his.hr.space"].with_user(user).browse(action["res_id"])
        return space.web_read(self._spec(user))

    def test_no_private_data_of_colleagues(self):
        payload = json.dumps(self._page(self.employee_user), default=str)
        # le controle positif : la carte des absents est bien la
        self.assertIn("Nadia Colleague", payload)
        for secret in ("Secret Sick Leave", "Secret reason", "1985", "07-14", "37.5"):
            self.assertNotIn(secret, payload)

    def test_page_cost_does_not_grow_with_department(self):
        def cost():
            self.env.invalidate_all()
            spec = self._spec(self.employee_user)
            self.env.invalidate_all()
            before = self.env.cr.sql_log_count
            action = self.env["his.hr.space"].with_user(self.employee_user).action_his_open()
            self.env["his.hr.space"].with_user(self.employee_user).browse(action["res_id"]).web_read(spec)
            return self.env.cr.sql_log_count - before

        cost()  # caches d'ordre general (droits, vues)
        small = cost()
        for employee in self._staff(50, self.dept_a, prefix="Dept"):
            self._his_off(employee)
        cost()  # les comptes crees vident les caches generaux
        big = cost()
        self.assertLessEqual(big, small + 5, "page cost grew from %s to %s queries" % (small, big))
        self.assertLessEqual(big, 160)
