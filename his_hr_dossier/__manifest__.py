{
    "name": "HR Files - Groupe HIS-HTC-IRA",
    "version": "19.0.1.3.2",
    "category": "Human Resources",
    "summary": "HR core: roles, employee file, single deadline calendar, acknowledgements by personal link",
    "description": """
Spec : docs/superpowers/specs/2026-11-29-hr-wave1-design.md (section 6.2).

Le socle que chaque processus RH reutilise. Il ne connait ni l'embauche ni le
depart : his_hr_lifecycle s'y branche par l'echeancier (_his_on_alert), les
decharges (_his_on_acknowledged) et les titulaires des roles RH de la societe.
    """,
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": [
        "hr",
        "hr_org_chart",
        "mail",
        "portal",
        "his_hr_base",
    ],
    "data": [
        "security/his_hr_dossier_security.xml",
        "security/ir.model.access.csv",
        "security/his_company_rules.xml",
        "data/his_hr_params.xml",
        "data/his_hr_cron.xml",
        "data/mail_templates.xml",
        "views/res_config_settings_views.xml",
        "views/menus.xml",
        "views/his_hr_document_views.xml",
        "views/his_hr_deadline_views.xml",
        "views/hr_employee_views.xml",
        "views/his_hr_acknowledgement_views.xml",
        "views/acknowledgement_templates.xml",
    ],
    "installable": True,
    "application": True,
}
