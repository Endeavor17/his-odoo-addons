# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Garde de mise a jour : la mascotte vise des classes d'Odoo et de web_responsive.

Si une mise a jour les renomme, la visite saute une etape sans rien dire, ou les bulles
de Discuss repassent sous les boutons. Ce test le fait echouer en CI a la place.
"""

import os

from odoo.modules.module import get_module_path
from odoo.tests import TransactionCase, tagged

# (module, fichier dans le module, texte qui doit s'y trouver)
NEEDLES = [
    ("web_responsive", "static/src/components/apps_menu/apps_menu.xml", "o_grid_apps_menu__button"),
    ("web_responsive", "static/src/components/apps_menu_item/apps_menu_item.esm.js", '"o-app-menu-item"'),
    ("web_responsive", "static/src/components/apps_menu_item/apps_menu_item.xml", "t-att-data-menu-xmlid"),
    ("web", "static/src/webclient/user_menu/user_menu.xml", "o_user_menu"),
    ("web", "static/src/core/main_components_container.js", '"main_components"'),
    ("web", "static/src/core/utils/pdfjs.js", "export function hidePDFJSButtons"),
    ("web", "static/lib/pdfjs/web/viewer.html", "viewer"),
    ("web", "static/src/webclient/user_menu/user_menu_items.js", 'id: "preferences"'),
    ("mail", "static/src/core/common/chat_hub.scss", "--mail-ChatHub-bubbles-bottomLift"),
    ("mail", "static/src/core/common/chat_hub.scss", "&.o-liftUp"),
    ("mail", "static/src/core/common/chat_hub.scss", "&.o-mobile"),
    ("mail", "static/src/core/public_web/discuss.xml", "o-mail-Discuss"),
    ("mail", "static/src/core/common/chat_window.xml", "o-mail-ChatWindow"),
    ("mail", "static/src/core/common/chat_window.js", '"w-100 h-100 o-mobile": this.ui.isSmall'),
    # V3 : ce que les aides lisent (helpers/)
    ("base", "models/ir_ui_menu.py", "def load_menus(self, debug)"),
    ("his_hr_space", "models/mail_activity.py", "his_hr_kind = fields.Char"),
    ("his_hr_space", "views/his_hr_space_views.xml", 'id="action_server_his_space"'),
    ("his_hr_space", "views/mail_activity_views.xml", 'id="action_his_todo"'),
    ("his_purchase", "models/his_purchase_request.py", "requester_user_id = fields.Many2one"),
    ("his_purchase", "views/his_purchase_request_views.xml", 'id="action_my_requests"'),
    ("helpdesk_mgmt", "controllers/myaccount.py", '"/my/ticket/<int:ticket_id>"'),
    ("helpdesk_mgmt", "models/helpdesk_ticket_stage.py", "closed = fields.Boolean"),
] + [
    ("his_hr_space", "models/his_hr_space.py", f"{name} = fields.")
    for name in (
        "annual_available",
        "annual_allocated",
        "pending_count",
        "activity_ids",
        "todo_count",
        "qvp_label",
        "leave_ids",
        "need_ids",
        "mobility_ids",
    )
]


def missing(env, needles):
    installed = set(env["ir.module.module"].search([("state", "=", "installed")]).mapped("name"))
    out = []
    for module, path, needle in needles:
        if module not in installed:
            continue
        full = os.path.join(get_module_path(module), path)
        if not os.path.exists(full):
            out.append(f"{module}/{path}: fichier disparu")
            continue
        with open(full, encoding="utf-8") as f:
            if needle not in f.read():
                out.append(f"{module}/{path}: {needle}")
    return out


@tagged("post_install", "-at_install")
class TestUpgradeGuard(TransactionCase):
    def test_needles_still_exist(self):
        broken = missing(self.env, NEEDLES)
        self.assertFalse(broken, "Odoo a deplace ce que his_mascot vise :\n" + "\n".join(broken))

    def test_guard_can_fail(self):
        self.assertEqual(len(missing(self.env, [("web", "static/src/core/utils/pdfjs.js", "no_such_name")])), 1)
        self.assertEqual(len(missing(self.env, [("web", "static/src/no_such_file.js", "x")])), 1)
