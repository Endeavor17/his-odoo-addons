# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models
from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)

MAX_CHARS = 500
JOKE_DELAY_MS = 3000
FALLBACK = _lt(
    "Please excuse my ignorance, the Digital Transformation team is working on adding more "
    "intelligence to me once capacity allows it."
)
JOKE = (
    _lt("Noted. I am filing a report to Mr Bounoua, CIO, with HR in copy..."),
    _lt("...fine, this time I will say nothing."),
)


class HisMascotPipeline(models.AbstractModel):
    """Repond a un message, dans cet ordre : vide ou trop long, gros mot, reponse scriptee, repli.

    Le message n'est jamais journalise, stocke ni transmis : il est lu ici et oublie.
    """

    _name = "his.mascot.pipeline"
    _description = "Mascot message pipeline"

    @api.model
    def _reply(self, text):
        text = text if isinstance(text, str) else ""
        if not text.strip() or len(text) > MAX_CHARS:
            return self._fallback()
        if self.env["his.mascot.badword"]._matches(text):
            # une blague : aucun journal, aucun compteur, personne n'est prevenu
            return {"kind": "joke", "messages": [self.env._(line) for line in JOKE], "delay": JOKE_DELAY_MS}
        answer = self.env["his.mascot.answer"]._match(text)
        if answer:
            return {
                "kind": "scripted",
                "text": answer.answer,
                "link_url": answer.link_url or False,
                "link_label": answer.link_label or False,
                "tour_step_id": answer.tour_step_id.id or False,
            }
        return self._fallback()

    @api.model
    def _fallback(self):
        record = self.env.ref("his_mascot.answer_fallback", raise_if_not_found=False)
        text = record.sudo().answer if record else ""
        return {"kind": "fallback", "text": text or self.env._(FALLBACK)}
