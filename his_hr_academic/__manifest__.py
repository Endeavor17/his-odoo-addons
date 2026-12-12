# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "Academic HR - Groupe HIS-HTC-IRA",
    "version": "19.0.1.0.0",
    "category": "Human Resources",
    "summary": "Teachers from CV to attestation: recruitment, contracts, service done and pay, renewal, attestations",
    "description": """
Spec : docs/superpowers/specs/2026-12-11-hr-academic-design.md.
Plan : docs/superpowers/plans/2026-12-11-hr-academic.md.

Les cinq processus du RH academique (RH_ACAD TO-BE). Ce socle porte les groupes,
les roles par poste et les menus ; les processus arrivent un par PR.
    """,
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": [
        "mail",
        "survey",
        "his_access_base",
        "his_academic_base",
        "his_hr_base",
        "his_hr_dossier",
        "his_hr_lifecycle",
        "his_hr_recruitment",
        "his_hr_pay",
        "his_hr_time",
        "his_report_templates",
    ],
    "data": [
        "security/his_hr_academic_security.xml",
        "security/ir.model.access.csv",
        "security/his_hr_academic_rules.xml",
        "data/his_acad_roles.xml",
        "data/his_acad_rate_data.xml",
        "data/his_acad_service_user.xml",
        "data/his_acad_daypart_data.xml",
        "data/his_acad_job_data.xml",
        "data/his_acad_mail_templates.xml",
        "data/his_acad_need_data.xml",
        "views/hr_applicant_views.xml",
        "views/hr_job_views.xml",
        "views/his_acad_need_views.xml",
        "views/application_templates.xml",
        "views/menus.xml",
        "views/his_acad_import_views.xml",
        "views/his_acad_writeback_views.xml",
        "views/his_acad_rate_views.xml",
        "views/his_acad_step_views.xml",
        "views/his_acad_reason_wizard_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
}
