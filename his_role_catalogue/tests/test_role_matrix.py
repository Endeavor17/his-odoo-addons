# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tests import TransactionCase, tagged

# role xmlid -> groups the role must NOT end up with, through any chain of implied groups
FORBIDDEN = {
    "his_role_catalogue.role_purchase_requester": {"purchase.group_purchase_user"},
    "his_role_catalogue.role_buyer": {"his_purchase_finance.group_finance", "account.group_account_invoice"},
    "his_role_catalogue.role_executive_director": {
        "his_purchase_finance.group_finance",
        "account.group_account_invoice",
    },
    "his_role_catalogue.role_invoicing_clerk": {
        "his_purchase_finance.group_finance",
        "account.group_validate_bank_account",
    },
    "his_role_catalogue.role_accountant": {
        "purchase.group_purchase_manager",
        "stock.group_stock_user",
        "his_purchase_finance.group_finance_head",
    },
    "his_pos_finance.role_finance_head": {
        "purchase.group_purchase_manager",
        "stock.group_stock_user",
        "account.group_account_manager",
    },
    "his_role_catalogue.role_magasinier": {"stock.group_stock_manager", "purchase.group_purchase_user"},
    "his_role_catalogue.role_pos_supervisor": {"his_purchase_finance.group_finance", "stock.group_stock_manager"},
    "his_role_catalogue.role_counter_cafeteria": {"point_of_sale.group_pos_manager"},
    "his_role_catalogue.role_counter_restaurant": {"point_of_sale.group_pos_manager"},
    "his_role_catalogue.role_counter_copy_center": {"point_of_sale.group_pos_manager"},
    "his_role_catalogue.role_meals_officer": {"point_of_sale.group_pos_user"},
    "his_role_catalogue.role_team_manager": {"hr.group_hr_user", "hr_holidays.group_hr_holidays_user"},
    "his_role_catalogue.role_attendance_officer": {"hr.group_hr_user"},
    "his_role_catalogue.role_hr_payroll": {"hr.group_hr_manager", "hr_holidays.group_hr_holidays_user"},
    "his_role_catalogue.role_talent_acquisition": {"hr.group_hr_manager", "hr_holidays.group_hr_holidays_user"},
    "his_role_catalogue.role_hr_training": {"hr.group_hr_manager", "hr_holidays.group_hr_holidays_user"},
    "his_role_catalogue.role_events_manager": {"hr.group_hr_user", "his_hr_dossier.group_hr_training"},
    "his_role_catalogue.role_hr_administration": {"his_hr_dossier.group_hr_payroll"},
}


@tagged("post_install", "-at_install")
class TestRoleMatrix(TransactionCase):
    def test_no_role_inherits_a_forbidden_group(self):
        for role_xmlid, forbidden in FORBIDDEN.items():
            role = self.env.ref(role_xmlid, raise_if_not_found=False)
            if not role:
                continue
            granted = role.group_ids | role.group_ids.all_implied_ids
            for xmlid in forbidden:
                group = self.env.ref(xmlid, raise_if_not_found=False)
                if group:
                    self.assertNotIn(group, granted, f"{role.name} must not grant {xmlid}")
