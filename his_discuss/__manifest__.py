# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "HIS Discuss",
    "version": "19.0.1.0.0",
    "category": "Productivity/Discuss",
    "summary": "Discuss that reads like WhatsApp, in HIS colours",
    "description": """
Staff already use WhatsApp every day: Discuss should be recognised at a glance.
Groups and Chats instead of Channels and Direct messages, calls one tap away on a
phone, a chat list with the last message, own messages on the right.
A skin only: no Odoo template or component is copied, and a test fails when an
Odoo update moves something this module hooks into.
    """,
    "author": "Groupe HIS-HTC-IRA",
    "license": "LGPL-3",
    "depends": ["mail", "his_theme"],
    "data": ["data/menus.xml"],
    "assets": {
        "web.assets_backend": [
            "his_discuss/static/src/**/*",
        ],
    },
    "post_init_hook": "post_init_hook",
    "installable": True,
}
