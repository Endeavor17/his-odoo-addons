# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "HIS Internal Control",
    "version": "19.0.1.0.0",
    "category": "Administration",
    "summary": "A read-only role that reviews the steps one person takes alone",
    "description": """
One role, "Internal Controller", and one menu, "Control": purchases, supplier
invoices and payments, till cash, meal credit corrections, teacher pay, monthly
hours, stand-ins and incompatible roles. Everything is read-only. No salary,
contract, medical, candidate or student file.
    """,
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": [
        "his_access_base",
        "his_hr_academic",
        "his_hr_pay",
        "his_meal_management",
        "his_pos_finance",
        "his_purchase_finance",
    ],
    "data": [
        "security/his_control_security.xml",
        "security/ir.model.access.csv",
        "data/his_role_data.xml",
        "views/purchase_views.xml",
        "views/cash_views.xml",
        "views/people_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
}
