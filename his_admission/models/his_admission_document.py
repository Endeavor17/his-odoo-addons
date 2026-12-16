# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class HisAdmissionDocument(models.Model):
    """Une piece attendue sur un dossier precis.

    Une ligne existe des que la piece est APPLICABLE, avant meme d'etre
    fournie. C'est ce qui distingue « pas encore recu » de « pas concerne » —
    distinction que le classeur ne savait pas faire : une case vide y pouvait
    signifier les deux, et personne ne pouvait dire laquelle.
    """

    _name = "his.admission.document"
    _description = "Admission File Document"
    _order = "engagement_id, sequence, id"

    engagement_id = fields.Many2one(
        "his.engagement",
        string="File",
        required=True,
        ondelete="cascade",
        index=True,
    )
    type_id = fields.Many2one(
        "his.document.type",
        string="Document",
        required=True,
        ondelete="restrict",
    )
    sequence = fields.Integer(related="type_id.sequence", store=True)
    obligatoire = fields.Boolean(related="type_id.obligatoire", store=True, readonly=True)

    fourni = fields.Boolean(string="Provided")
    date_fourniture = fields.Date(string="Date Received")
    note = fields.Char(string="Remark")

    _type_unique_par_dossier = models.Constraint(
        "unique(engagement_id, type_id)",
        "This document is already on this file.",
    )

    @api.onchange("fourni")
    def _onchange_fourni(self):
        # Confort de saisie : cocher pose la date du jour, decocher l'efface.
        # Rien de plus, la date reste modifiable a la main pour une piece
        # recue la veille.
        for line in self:
            line.date_fourniture = fields.Date.context_today(line) if line.fourni else False

    # Un dossier « Inscrit » garde ses pieces obligatoires : le verrou du dossier
    # ne voit pas une piece decochee, deplacee ou retiree ici.
    def _his_check_inscrit(self):
        if any(line.type_id.obligatoire and line.engagement_id.etat == "inscrit" for line in self):
            raise ValidationError(_("An enrolled file keeps its required documents: change its status first."))

    @api.constrains("fourni")
    def _check_fourni_inscrit(self):
        self.filtered(lambda line: not line.fourni)._his_check_inscrit()

    @api.ondelete(at_uninstall=False)
    def _unlink_except_inscrit(self):
        self._his_check_inscrit()

    def write(self, vals):
        if any(
            champ in vals and line[champ].id != vals[champ] for line in self for champ in ("engagement_id", "type_id")
        ):
            self._his_check_inscrit()
        return super().write(vals)
