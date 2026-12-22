# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Les paires de roles refusees (decision du 2026-12-16), jugees sur les modules reellement installes."""

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

FINANCE = "his_purchase_finance.group_finance"
PAIRS = [
    ("purchase.group_purchase_manager", FINANCE),
    ("stock.group_stock_user", FINANCE),
    ("point_of_sale.group_pos_manager", FINANCE),
    ("his_meal_management.group_meal_officer", "point_of_sale.group_pos_user"),
    ("his_hr_academic.group_acad_hr", "his_hr_academic.group_acad_finance"),
    ("his_hr_academic.group_acad_hr", "his_hr_academic.group_acad_director"),
    ("his_hr_academic.group_acad_quality", "his_hr_academic.group_acad_finance"),
    ("his_hr_academic.group_acad_pfe", "his_hr_academic.group_acad_finance"),
    ("his_hr_academic.group_acad_hr", "his_hr_academic.group_acad_validator"),
]


@tagged("post_install", "-at_install")
class TestRolePairs(TransactionCase):
    def test_each_pair_is_refused(self):
        tried = 0
        for first, second in PAIRS:
            groups = [self.env.ref(x, raise_if_not_found=False) for x in (first, second)]
            if not all(groups):
                modules = {first.split(".")[0], second.split(".")[0]}
                installed = self.env["ir.module.module"].search_count(
                    [("name", "in", list(modules)), ("state", "=", "installed")]
                )
                self.assertLess(installed, len(modules), f"{first}, {second}: a typo switches the pair off")
                continue
            tried += 1
            for one, other in (groups, reversed(groups)):
                user = new_test_user(self.env, login=f"pair_{tried}_{one.id}", groups="base.group_user")
                user.group_ids |= one
                refused = self.assertRaisesRegex(ValidationError, "two incompatible roles")
                with self.subTest(one=one.name, other=other.name), refused, self.cr.savepoint():
                    user.group_ids |= other
        self.assertGreaterEqual(tried, 1)

    def test_no_role_holds_a_pair(self):
        for role in self.env["his.role"].with_context(active_test=False).search([]):
            for first, second in PAIRS:
                groups = [self.env.ref(x, raise_if_not_found=False) for x in (first, second)]
                if all(groups):
                    self.assertFalse(
                        all(g in role.granted_group_ids for g in groups), f"{role.name}: {first}, {second}"
                    )
