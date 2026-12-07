{
    "name": "HR Recruitment - Groupe HIS-HTC-IRA",
    "version": "19.0.1.0.0",
    "category": "Human Resources",
    "summary": "Staff recruitment: job requests, headcount plan, salary grid, pipeline, interview slots, "
    "evaluations, offer, public endpoint for the website",
    "description": """
Spec : docs/superpowers/specs/2026-11-29-hr-wave1-design.md (section 6.4).

Recrutement du PERSONNEL seulement : ne lit ni n'ecrit jamais de donnee
Campus+ ou InSite, et ne depend d'aucun module campus_* / insite_*. Une offre
acceptee devient une embauche par his.hr.hiring._his_create_from_vals.
    """,
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": [
        "calendar",
        "hr_recruitment",
        "hr_recruitment_survey",
        "his_person_core",
        "his_hr_lifecycle",
    ],
    "data": [
        "security/his_hr_recruitment_security.xml",
        "security/ir.model.access.csv",
        "data/his_hr_recruitment_params.xml",
        "data/his_hr_recruitment_cron.xml",
        "data/job_description_data.xml",
        "data/recruitment_mail_templates.xml",
        "data/survey_staff_interview.xml",
        "data/survey_branding.xml",
        "report/offer_report.xml",
        "views/res_config_settings_views.xml",
        "views/his_hr_job_request_views.xml",
        "views/his_hr_plan_grid_views.xml",
        "views/hr_job_views.xml",
        "views/hr_applicant_views.xml",
        "views/his_hr_interview_slot_views.xml",
        "views/candidate_templates.xml",
        "views/menus.xml",
    ],
    "installable": True,
}
