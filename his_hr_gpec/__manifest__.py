{
    "name": "HR GPEC - Groupe HIS-HTC-IRA",
    "version": "19.0.1.0.1",
    "category": "Human Resources",
    "summary": "Workforce and skills planning: versioned job sheets, yearly GPEC campaign after the annual "
    "evaluation, calibration per department, Director decisions routed to the existing HR circuits",
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": ["his_hr_evaluation"],
    "data": [
        "security/ir.model.access.csv",
        "security/security.xml",
        "data/gpec_data.xml",
        "views/job_sheet_views.xml",
        "views/gpec_views.xml",
        "views/config_views.xml",
        "views/links_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
}
