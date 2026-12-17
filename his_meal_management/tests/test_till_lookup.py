# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestTillLooksUpNoApplicant(TransactionCase):
    def test_cashier_lookup_skips_applicants(self):
        Person = self.env["his.person"].sudo()
        candidate = Person.create(
            {"name": "Zz Candidat Caisse", "type_personne": "candidat", "source_system": "manual"}
        )
        student = Person.create({"name": "Zz Etudiant Caisse", "type_personne": "etudiant", "source_system": "manual"})
        cashier = self.env["res.users"].create(
            {
                "name": "Caissier Recherche",
                "login": "zz_lookup_cashier",
                "group_ids": [
                    Command.set(
                        [self.env.ref("base.group_user").id, self.env.ref("his_meal_management.group_meal_cashier").id]
                    )
                ],
            }
        )
        Partner = self.env["res.partner"].with_user(cashier)
        found = {row["id"] for row in Partner.search_meal_holders("Zz ")}
        self.assertIn(student.partner_id.id, found)
        self.assertNotIn(candidate.partner_id.id, found)
        with self.assertRaises(AccessError):
            candidate.partner_id.with_user(cashier).get_meal_balance()
