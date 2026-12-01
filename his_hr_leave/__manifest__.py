{
    "name": "HR Leave - Groupe HIS-HTC-IRA",
    "version": "19.0.1.0.0",
    "category": "Human Resources",
    "summary": "Leave, sickness, work accidents, medical visits and an Odoo account for every employee",
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": ["his_hr_lifecycle", "hr_holidays"],
    "data": [
        "security/his_hr_leave_security.xml",
        "security/ir.model.access.csv",
        "wizards/his_hr_first_login_views.xml",
        "report/first_login_report.xml",
        "views/hr_employee_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
}
