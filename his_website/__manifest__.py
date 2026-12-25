{
    "name": "HIS Website",
    "version": "19.0.1.2.0",
    "summary": "The public site as the HIS careers and teacher space: HIS palette, header, footer and home page",
    "author": "HIS",
    "category": "Website",
    "license": "LGPL-3",
    "depends": [
        "website",
        "website_hr_recruitment",
        "portal",
        "auth_totp_portal",
        "auth_passkey_portal",
        "his_theme",
    ],
    "data": [
        "views/layout_templates.xml",
        "views/page_templates.xml",
        "views/homepage_templates.xml",
        "views/portal_templates.xml",
        "data/website_data.xml",
    ],
    "assets": {
        # Appended after website's own primary variables, as an Odoo theme does: the HIS
        # palette and fonts must override website's defaults.
        "web._assets_primary_variables": [
            "his_website/static/src/scss/primary_variables.scss",
        ],
        "web.assets_frontend": [
            "his_website/static/src/scss/website.scss",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}
