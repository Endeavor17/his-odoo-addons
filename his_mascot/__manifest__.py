# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "HIS Mascot",
    "version": "19.0.1.0.0",
    "category": "Productivity",
    "summary": "A welcome guide for new staff: greeting, guided tour, PDF guide and small talk",
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": ["base_setup", "web", "his_theme"],
    "data": [
        "security/ir.model.access.csv",
        "data/his_mascot_badword_data.xml",
        "data/his_mascot_answer_data.xml",
        "data/his_mascot_tour_step_data.xml",
        "views/his_mascot_badword_views.xml",
        "views/his_mascot_answer_views.xml",
        "views/his_mascot_tour_step_views.xml",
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
