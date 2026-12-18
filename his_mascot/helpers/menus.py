# Part of Odoo. See LICENSE file for full copyright and licensing details.
from ..tools.text import ar_variants, tokens
from .base import Helper, card, line

MAX_MENUS = 5


def _close(word, other):
    # "demande" trouve "demandes" (quatre lettres au moins, sinon "con" trouve tout)
    return word == other or (min(len(word), len(other)) >= 4 and (word.startswith(other) or other.startswith(word)))


class FindMenu(Helper):
    name = "find_menu"
    description = (
        "Find the screens (menus) of the ERP that the user can open, from a few words such as "
        "'purchase request' or 'leave'. Use it for 'where do I...' or 'how do I find...' questions."
    )
    parameters = {
        "type": "object",
        "properties": {"query": {"type": "string", "maxLength": 100, "description": "A few keywords"}},
        "required": ["query"],
        "additionalProperties": False,
    }
    models = ("ir.ui.menu",)

    def run(self, env, query=""):
        # "المشتريات" trouve "مشتريات" : les variantes sans "و" ni "ال" de la V1
        words = [ar_variants(word) for word in tokens(query) if len(word) >= 3]
        # load_menus filtre deja par groupe et par droit sur l'action, comme le menu des applications
        menus = env["ir.ui.menu"].load_menus(debug=False)
        parents = {child: menu_id for menu_id, menu in menus.items() for child in menu.get("children", ())}
        found = []
        for menu_id, menu in menus.items():
            if menu_id == "root" or not menu.get("action_id"):
                continue
            names, current = [], menu_id
            while current in menus and current != "root":
                names.insert(0, menus[current]["name"])
                current = parents.get(current)
            path = " / ".join(names)
            path_words = {variant for word in tokens(path) for variant in ar_variants(word)}
            score = sum(1 for variants in words if any(_close(w, o) for w in variants for o in path_words))
            if score:
                found.append((-score, len(path), path, menu["action_id"]))
        found.sort()
        lines = [line(path, "", f"/odoo/action-{action_id}") for _score, _size, path, action_id in found[:MAX_MENUS]]
        title = (
            env._("Screens you can open") if lines else env._("I found no screen for this among the ones you can open.")
        )
        return card(title, lines)
