# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
import unittest
from datetime import date, timedelta

from odoo.tests import TransactionCase, new_test_user, tagged

from ..helpers import EXCLUDED, HELPERS

ALL = {"find_menu", "my_leave", "my_todo", "my_requests", "open_my_space"}


def found_root(env):
    return env["ir.ui.menu"].search([("name", "=", "Zellijtest App")], limit=1).id


def card_text(card):
    return json.dumps(card, ensure_ascii=False, default=str)


@tagged("post_install", "-at_install")
class TestHelpers(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for model in ("his.hr.space", "his.purchase.request", "helpdesk.ticket"):
            if model not in cls.env:
                raise unittest.SkipTest(f"{model} is not installed")
        space_groups = "base.group_user,his_hr_leave.group_hr_employee,his_purchase.group_requester"
        cls.emp = new_test_user(cls.env, login="mascot_h_emp", groups=space_groups)
        cls.other = new_test_user(cls.env, login="mascot_h_other", groups=space_groups)
        cls.noemp = new_test_user(
            cls.env, login="mascot_h_noemp", groups="base.group_user,his_hr_leave.group_hr_employee"
        )
        cls.bare = new_test_user(cls.env, login="mascot_h_bare", groups="base.group_user")
        cls.admin = new_test_user(cls.env, login="mascot_h_admin", groups="base.group_user,base.group_system")
        Employee = cls.env["hr.employee"]
        cls.emp_e = Employee.create({"name": "Mascot Helper Emp", "user_id": cls.emp.id})
        cls.other_e = Employee.create({"name": "Karim Secretname", "user_id": cls.other.id})
        cls.Helper = cls.env["his.mascot.helper"]

    def _names(self, user):
        return {helper.name for helper in self.Helper._offered(user)}

    def _run(self, name, user, lang="en_US", **arguments):
        env = self.env(user=user, su=False, context={"lang": lang})
        return HELPERS[name].run(env, **arguments)

    def test_helpers_offered_by_access(self):
        self.assertEqual(self._names(self.emp), ALL)
        self.assertEqual(self._names(self.noemp), {"find_menu", "open_my_space", "my_requests"})
        self.assertNotIn("open_my_space", self._names(self.bare))
        # sans fiche salarie, Mes demandes repond sans la partie Mon espace
        card = self._run("my_requests", self.noemp)
        self.assertEqual(card["kind"], "card")
        self.env.ref("his_mascot.helper_my_todo").active = False
        self.assertNotIn("my_todo", self._names(self.emp))
        pilot = self.env["res.groups"].create({"name": "Mascot helper pilot (test)"})
        self.env.ref("his_mascot.helper_find_menu").group_ids = pilot
        self.assertNotIn("find_menu", self._names(self.emp))
        self.emp.group_ids |= pilot
        self.assertIn("find_menu", self._names(self.emp))

    def _menus(self):
        Menu = self.env["ir.ui.menu"]
        action = self.env["ir.actions.act_window"].create({"name": "Zellijtest", "res_model": "res.partner"})
        root = Menu.create({"name": "Zellijtest App", "action": f"ir.actions.act_window,{action.id}"})
        Menu.create(
            {
                "name": "Zellijtestsecret",
                "parent_id": root.id,
                "action": f"ir.actions.act_window,{action.id}",
                "group_ids": [(4, self.env.ref("base.group_system").id)],
            }
        )
        Menu.create({"name": "Congés annuels", "parent_id": root.id, "action": f"ir.actions.act_window,{action.id}"})
        for i in range(7):
            Menu.create(
                {"name": f"Zellijtest many {i}", "parent_id": root.id, "action": f"ir.actions.act_window,{action.id}"}
            )
        return action

    def test_find_menu_only_reachable(self):
        action = self._menus()
        hidden = self._run("find_menu", self.emp, query="zellijtestsecret")
        self.assertNotIn("Zellijtestsecret", card_text(hidden))
        # le test sait echouer : l'admin, lui, le voit
        self.assertIn("Zellijtestsecret", card_text(self._run("find_menu", self.admin, query="zellijtestsecret")))
        found = self._run("find_menu", self.emp, query="zellijtest conges")
        self.assertIn("Zellijtest App / Congés annuels", [line["label"] for line in found["lines"]])
        self.assertTrue(all(line["url"] == f"/odoo/action-{action.id}" for line in found["lines"]))
        # l'article arabe ne fait pas rater un menu
        self.env["ir.ui.menu"].create(
            {"name": "مشتريات زليج", "parent_id": found_root(self.env), "action": f"ir.actions.act_window,{action.id}"}
        )
        arabic = self._run("find_menu", self.emp, query="المشتريات")
        self.assertIn("Zellijtest App / مشتريات زليج", [line["label"] for line in arabic["lines"]])
        many = self._run("find_menu", self.emp, query="zellijtest many")
        self.assertEqual(len(many["lines"]), 5)

    def _request(self, employee, state="submitted"):
        request = (
            self.env["his.purchase.request"]
            .sudo()
            .create(
                {
                    "requester_id": employee.id,
                    "justification": "Mascot test",
                    "date_required": date.today() + timedelta(days=30),
                }
            )
        )
        request.state = state
        return request

    def _ticket(self, user, closed=False):
        stage = self.env["helpdesk.ticket.stage"].search([("closed", "=", closed)], limit=1)
        return (
            self.env["helpdesk.ticket"]
            .sudo()
            .create(
                {
                    "name": "Mascot ticket",
                    "description": "<p>x</p>",
                    "partner_id": user.partner_id.id,
                    "stage_id": stage.id,
                }
            )
        )

    def test_my_requests_only_mine(self):
        mine = self._request(self.emp_e)
        theirs = self._request(self.other_e)
        cancelled = self._request(self.emp_e, state="cancel")
        my_ticket = self._ticket(self.emp)
        their_ticket = self._ticket(self.other)
        closed_ticket = self._ticket(self.emp, closed=True)
        text = card_text(self._run("my_requests", self.emp))
        self.assertIn(mine.name, text)
        self.assertIn(my_ticket.number, text)
        self.assertIn(f"/my/ticket/{my_ticket.id}", text)
        for record in (theirs, cancelled):
            self.assertNotIn(f'"{record.name}"', text)
        for ticket in (their_ticket, closed_ticket):
            self.assertNotIn(f'"{ticket.number}"', text)

    def test_cards_hide_sensitive(self):
        sick = self.env.ref("his_hr_leave.leave_type_sick")
        self.env["hr.leave"].sudo().create(
            {
                "employee_id": self.emp_e.id,
                "holiday_status_id": sick.id,
                "request_date_from": date.today() + timedelta(days=40),
                "request_date_to": date.today() + timedelta(days=41),
            }
        )
        requests_card = self._run("my_requests", self.emp)
        text = card_text(requests_card)
        self.assertNotIn(sick.name, text)
        self.assertIn("Leave", [line["label"] for line in requests_card["lines"]])
        self.env["mail.activity"].sudo().create(
            {
                "res_model_id": self.env["ir.model"]._get_id("hr.employee"),
                "res_id": self.other_e.id,
                "user_id": self.emp.id,
                "summary": "SECRET-SUMMARY",
                "activity_type_id": self.env.ref("mail.mail_activity_data_todo").id,
            }
        )
        todo = card_text(self._run("my_todo", self.emp))
        self.assertIn("Employee file", todo)
        self.assertNotIn("SECRET-SUMMARY", todo)
        self.assertNotIn("Karim", todo)
        for name in ("my_leave", "open_my_space"):
            self.assertNotIn("Karim", card_text(self._run(name, self.emp)))

    def test_helper_models_not_excluded(self):
        self.assertEqual(set(HELPERS), ALL)
        for helper in HELPERS.values():
            for model in helper.models:
                self.assertFalse([prefix for prefix in EXCLUDED if model.startswith(prefix)], (helper.name, model))
            self.assertLessEqual(set(helper.parameters["properties"]), {"query"})
            self.assertIs(helper.parameters["additionalProperties"], False)
        self.assertEqual(HELPERS["find_menu"].parameters["properties"]["query"]["maxLength"], 100)

    def test_cards_translated(self):
        if not self.env["res.lang"]._lang_get("fr_FR"):
            self.env["res.lang"]._activate_lang("fr_FR")
        self.env["ir.module.module"]._load_module_terms(["his_mascot"], ["fr_FR"], overwrite=True)
        self.emp.lang = "fr_FR"
        self.assertEqual(self._run("my_leave", self.emp, lang="fr_FR")["title"], "Mes congés")
        self.assertEqual(self._run("open_my_space", self.emp, lang="fr_FR")["link"]["label"], "Ouvrir Mon espace")
