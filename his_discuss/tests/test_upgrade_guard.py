# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Garde de mise a jour : ce module ne copie rien d'Odoo, il s'accroche.
Si une mise a jour d'Odoo deplace un noeud vise par un xpath ou renomme une
fonction patchee, l'habillage disparait sans erreur dans le navigateur. Ce test
le fait echouer en CI a la place.
"""

import glob
import os

from lxml import etree
from odoo.modules.module import get_module_path
from odoo.tests import TransactionCase, tagged

# (fichier sous mail/static/src, texte qui doit s'y trouver)
MAIL_JS_NAMES = [
    ("core/public_web/messaging_menu.js", "get _tabs()"),
    ("core/public_web/messaging_menu.js", 'id: "channel"'),
    ("core/public_web/messaging_menu.js", 'id: "chat"'),
    # Les imports : un nom disparu casse tout le bundle du backend, pas seulement Discuss.
    ("core/public_web/messaging_menu.js", "export class MessagingMenu "),
    ("discuss/core/public_web/discuss_sidebar_categories.js", "export class DiscussSidebarChannel "),
    ("core/common/chat_window.js", "export class ChatWindow "),
    ("core/common/message.js", "export class Message "),
    ("utils/common/dates.js", "export function isToday("),
    # Les valeurs que nos xpaths remplacent : si Odoo les change, revoir le remplacement.
    ("core/common/chat_window.xml", "partitionedActions.quick.slice(0, ui.isSmall ? 2 : 4).reverse()"),
    ("core/common/chat_window.xml", "partitionedActions.quick.slice(ui.isSmall ? 2 : 4)"),
    ("core/common/message_model.js", "isSelfAuthored = fields.Attr"),
    ("core/common/message_card_list.js", "useSubEnv({ messageCard: true })"),
    ("discuss/core/public_web/discuss_sidebar_categories.js", "export class DiscussSidebarCategory "),
    ("core/common/chat_window.js", "get hasActionsMenu()"),
    ("core/common/chat_window.js", "this.ui.isSmall && this.partitionedActions.quick.length > 2"),
    ("discuss/call/common/thread_actions.js", 'registerThreadAction("camera-call"'),
    ("core/common/thread_model.js", "newestPersistentOfAllMessage = fields.One"),
    ("core/common/message_model.js", "previewText = fields.Html"),
    ("core/common/core.scss", "--o-discuss-badge-bg"),
    ("core/public_web/discuss_sidebar.scss", "--mail-DiscussSidebar-itemActiveBgColor"),
    ("core/common/message.js", "get isAlignedRight()"),
    ("core/common/message.js", "get attClass()"),
    ("core/public_web/discuss.js", "inDiscussApp: true"),
    ("core/common/message.scss", ".o-mail-ChatWindow .o-mail-Message.o-selfAuthored"),
    ("core/common/message.scss", "--o-message-bubble-bg"),
]


def _xml_roots(module):
    pattern = os.path.join(get_module_path(module), "static/src/**/*.xml")
    return [etree.parse(path).getroot() for path in glob.glob(pattern, recursive=True)]


def _templates(module):
    """{t-name: element} de tous les gabarits Owl du module."""
    return {t.get("t-name"): t for root in _xml_roots(module) for t in root.iter("t") if t.get("t-name")}


def _extensions(module):
    """Gabarits du module qui etendent un gabarit de mail."""
    return [t for root in _xml_roots(module) for t in root.iter("t") if (t.get("t-inherit") or "").startswith("mail.")]


def _matches(template, expr):
    return len(template.xpath(expr))


@tagged("post_install", "-at_install")
class TestUpgradeGuard(TransactionCase):
    def test_xpaths_still_match(self):
        mail = _templates("mail")
        ours = _extensions("his_discuss")
        self.assertTrue(ours, "his_discuss n'etend aucun gabarit de mail : la garde ne garde rien")
        broken = []
        for tmpl in ours:
            parent = mail.get(tmpl.get("t-inherit"))
            if parent is None:
                broken.append(f"{tmpl.get('t-inherit')}: gabarit disparu")
                continue
            for xp in tmpl.iter("xpath"):
                count = _matches(parent, xp.get("expr"))
                if count != 1:
                    broken.append(f"{tmpl.get('t-inherit')}: {xp.get('expr')} -> {count} noeud(s)")
        self.assertFalse(broken, "Odoo a deplace ce que his_discuss vise :\n" + "\n".join(broken))

    def test_patched_names_still_exist(self):
        root = os.path.join(get_module_path("mail"), "static/src")
        missing = []
        for path, needle in MAIL_JS_NAMES:
            with open(os.path.join(root, path), encoding="utf-8") as f:
                if needle not in f.read():
                    missing.append(f"{path}: {needle}")
        self.assertFalse(missing, "Odoo a renomme ce que his_discuss patche :\n" + "\n".join(missing))

    def test_guard_catches_a_missing_xpath(self):
        parent = _templates("mail")["mail.DiscussSidebarCategory.main"]
        self.assertEqual(_matches(parent, "//t[@name='no_such_node']"), 0)
        self.assertEqual(_matches(parent, "//t[@name='titleText']"), 1)


@tagged("post_install", "-at_install")
class TestMenuName(TransactionCase):
    def test_channels_menu_reads_groups(self):
        menu = self.env.ref("mail.menu_channel")
        self.assertEqual(menu.name, "Groups")
        if self.env["res.lang"]._lang_get("fr_FR"):
            self.assertEqual(menu.with_context(lang="fr_FR").name, "Groupes")
