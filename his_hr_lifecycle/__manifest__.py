{
    "name": "HR Lifecycle - Groupe HIS-HTC-IRA",
    "version": "19.0.1.1.0",
    "category": "Human Resources",
    "summary": "Contract reviews before end of probation or fixed-term contract, CNAS reduction file, departure",
    "description": """
Spec : docs/superpowers/specs/2026-11-29-hr-wave1-design.md (section 6.3).

Branche sur le socle his_hr_dossier : l'echeancier (_his_on_alert), les
decharges (_his_on_acknowledged) et les titulaires des roles RH. Salaries et
enseignants alike ; ne lit ni n'ecrit jamais de donnee Campus+ ou InSite.
    """,
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": [
        "survey",
        "hr_skills",
        "his_patrimoine",
        "his_hr_dossier",
    ],
    "data": [
        "security/his_hr_lifecycle_security.xml",
        "security/ir.model.access.csv",
        "data/survey_contract_evaluation.xml",
        "data/his_hr_lifecycle_cron.xml",
        "data/his_hr_departure_data.xml",
        "report/contract_review_reports.xml",
        "report/departure_reports.xml",
        "views/his_hr_contract_review_views.xml",
        "views/his_hr_cnas_reduction_views.xml",
        "views/his_hr_departure_views.xml",
    ],
    "installable": True,
}
