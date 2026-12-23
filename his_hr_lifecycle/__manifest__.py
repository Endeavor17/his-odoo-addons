{
    "name": "HR Lifecycle - Groupe HIS-HTC-IRA",
    "version": "19.0.1.2.3",
    "category": "Human Resources",
    "summary": "Hiring to signature, induction cohorts, follow-ups, contract reviews, CNAS reduction file, departure",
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
        "event",
        # installe de toute facon avec Event (auto_install) ; explicite pour
        # pouvoir corriger sa categorie (data/induction_data.xml)
        "event_product",
        "hr_skills_event",
        "calendar",
        "his_patrimoine",
        "his_hr_dossier",
        # les variables $his-* de his_survey.scss
        "his_theme",
    ],
    "data": [
        "security/his_hr_lifecycle_security.xml",
        "security/ir.model.access.csv",
        "security/his_company_rules.xml",
        "data/survey_contract_evaluation.xml",
        "data/his_hr_lifecycle_cron.xml",
        "data/his_hr_departure_data.xml",
        "data/hiring_mail_templates.xml",
        "data/induction_data.xml",
        "data/survey_followup.xml",
        "report/contract_review_reports.xml",
        "report/departure_reports.xml",
        "report/hiring_reports.xml",
        "views/his_hr_contract_review_views.xml",
        "views/his_hr_cnas_reduction_views.xml",
        "views/his_hr_departure_views.xml",
        "views/his_hr_hiring_views.xml",
        "views/hiring_upload_templates.xml",
        "views/event_views.xml",
        "views/his_hr_followup_views.xml",
        "views/survey_templates.xml",
    ],
    "assets": {
        "survey.survey_assets": ["his_hr_lifecycle/static/src/his_survey.scss"],
    },
    "installable": True,
}
