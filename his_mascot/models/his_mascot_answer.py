# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models
from odoo.exceptions import ValidationError

from ..tools.text import has_phrase, tokens


class HisMascotAnswer(models.Model):
    _name = "his.mascot.answer"
    _description = "Mascot answer"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    name = fields.Char(required=True)
    kind = fields.Selection(
        [("scripted", "Scripted answer"), ("fallback", "Fallback"), ("persona", "Model persona")],
        required=True,
        default="scripted",
    )
    triggers = fields.Text(help="One trigger per line. Accents and capitals are ignored; whole words only.")
    answer = fields.Text(required=True, translate=True)
    link_url = fields.Char("Link", help="A page of this site (starting with /) or an https:// address.")
    link_label = fields.Char(translate=True)
    tour_step_id = fields.Many2one(
        "his.mascot.tour.step",
        "Tour stop",
        ondelete="set null",
        help="Adds a Show me button that starts the tour here.",
    )
    active = fields.Boolean(default=True)

    @api.constrains("link_url")
    def _check_link_url(self):
        for answer in self:
            url = answer.link_url or ""
            # pas de javascript:, data:, http:// ni //autre-site : le lien s'affiche tel quel
            if url and not (url.startswith("https://") or (url.startswith("/") and not url.startswith("//"))):
                raise ValidationError(self.env._("A link must start with / or https://."))

    @api.model
    def _match(self, text, exact=False):
        """exact : le message entier doit etre une phrase declencheuse (modele allume, voir la spec V3 4.1)."""
        words = tokens(text)
        if not words:
            return self.browse()
        for answer in self.sudo().search([("kind", "=", "scripted")]):
            for line in (answer.triggers or "").splitlines():
                needle = tokens(line)
                if (words == needle) if exact else has_phrase(words, needle):
                    return answer
        return self.browse()
