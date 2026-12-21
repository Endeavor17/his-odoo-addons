# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "HIS Mascot",
    "version": "19.0.2.2.0",
    "category": "Productivity",
    "summary": "A welcome guide for new staff: greeting, guided tour, PDF guide and small talk",
    "description": """
Oblivious, a welcome guide for staff: two round buttons in the bottom corner (the mascot and the PDF guide),
a greeting and a short spotlight tour on first login, and a chat that answers by rule only. No access to
business data; messages are never logged or stored. Backend only. See README.md.
    """,
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": ["base_setup", "web", "his_theme"],
    "data": [
        "security/ir.model.access.csv",
        "data/his_mascot_badword_data.xml",
        "data/his_mascot_answer_data.xml",
        "data/his_mascot_tour_step_data.xml",
        "data/his_mascot_helper_data.xml",
        "data/his_mascot_llm_model_data.xml",
        "data/ir_cron_data.xml",
        "views/his_mascot_badword_views.xml",
        "views/his_mascot_answer_views.xml",
        "views/his_mascot_tour_step_views.xml",
        "views/his_mascot_helper_views.xml",
        "views/his_mascot_llm_model_views.xml",
        "views/his_mascot_usage_views.xml",
        "views/res_config_settings_views.xml",
        "views/menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "his_mascot/static/src/**/*.js",
            "his_mascot/static/src/**/*.xml",
            "his_mascot/static/src/**/*.scss",
        ],
    },
    "uninstall_hook": "uninstall_hook",
    "installable": True,
}
