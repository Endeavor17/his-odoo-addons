{
    "name": "HR My Space - Groupe HIS-HTC-IRA",
    "version": "19.0.1.0.0",
    "category": "Human Resources",
    "summary": "My Space for each employee and one To Do list of HR tasks",
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": ["his_hr_qvp", "his_hr_pay"],
    "data": [
        "security/ir.model.access.csv",
        "security/his_hr_space_security.xml",
        "views/his_hr_space_views.xml",
        "views/his_hr_results_views.xml",
        "views/mail_activity_views.xml",
        "views/menus.xml",
    ],
    "assets": {"web.assets_backend": ["his_hr_space/static/src/his_space.scss"]},
    "installable": True,
}
