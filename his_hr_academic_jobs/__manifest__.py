# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "Academic HR - Online Jobs",
    "version": "19.0.1.0.0",
    "category": "Human Resources",
    "summary": "Teaching calls on the website /jobs page, with the academic application form",
    "description": """
Spec : docs/superpowers/specs/2026-12-11-hr-academic-design.md (section 5, Online Jobs).
Plan : docs/superpowers/plans/2026-12-11-hr-academic.md (Task 4.7, ruling R4-1).

Module a part : his_hr_academic ne tire jamais `website` (R4-1).
    """,
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": ["his_hr_academic", "website_hr_recruitment", "google_recaptcha"],
    "data": ["data/website_menu.xml", "views/templates.xml"],
    "post_init_hook": "post_init_hook",
    "installable": True,
}
