# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models

from ..tools.text import ar_variants, has_phrase, normalize, tokens


class HisMascotBadword(models.Model):
    _name = "his.mascot.badword"
    _description = "Mascot word list"
    _order = "lang, name"

    name = fields.Char("Word or phrase", required=True)
    lang = fields.Selection(
        [
            ("fr", "French"),
            ("ar", "Arabic"),
            ("dz_ar", "Darija (Arabic script)"),
            ("dz_latn", "Darija (Latin script)"),
        ],
        string="Language",
        required=True,
        default="fr",
    )
    active = fields.Boolean(default=True)

    @api.model
    def _matches(self, text):
        """Mot entier ou suite de mots entiers, jamais une sous-chaine : "concours" ne contient pas "con"."""
        words = tokens(text, collapse_runs=True)
        if not words:
            return False
        # (forme sans lettres doublees, longueur d'origine) : "meeerde" -> ("merde", 7)
        known = {
            (normalize(variant, collapse_runs=True), len(variant))
            for word in tokens(text)
            for variant in ar_variants(word)
        }
        for entry in self.sudo().search([]).mapped("name"):
            needle = tokens(entry, collapse_runs=True)
            if len(needle) == 1:
                # un mot plus court que l'entree n'est pas elle deguisee : "cone" n'est pas "conne"
                size = len(tokens(entry)[0])
                if any(form == needle[0] and length >= size for form, length in known):
                    return True
            elif len(needle) > 1 and has_phrase(words, needle):
                return True
        return False
