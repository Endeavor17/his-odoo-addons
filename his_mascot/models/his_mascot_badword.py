# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models

from ..tools.text import ar_variants, has_phrase, tokens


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
        known = set()
        for word in words:
            known |= ar_variants(word)
        for entry in self.sudo().search([]).mapped("name"):
            needle = tokens(entry, collapse_runs=True)
            if len(needle) == 1 and needle[0] in known:
                return True
            if len(needle) > 1 and has_phrase(words, needle):
                return True
        return False
