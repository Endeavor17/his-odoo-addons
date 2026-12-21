{
    "name": "HR Annual Evaluation - Groupe HIS-HTC-IRA",
    "version": "19.0.1.0.1",
    "category": "Human Resources",
    "summary": "Yearly campaign: self-assessment, manager evaluation and recommendations, HR opinion, "
    "validation routed to development actions, employee signature",
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": ["his_hr_space"],
    "data": [
        "security/ir.model.access.csv",
        "security/security.xml",
        "data/criterion_data.xml",
        "data/cron.xml",
        "report/evaluation_report.xml",
        "views/links_views.xml",
        "views/his_hr_evaluation_views.xml",
        "views/campaign_views.xml",
        "views/side_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
}
