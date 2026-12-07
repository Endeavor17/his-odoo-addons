from odoo import api, fields, models


class SurveySurvey(models.Model):
    _inherit = "survey.survey"

    # Page de reponse aux couleurs HIS (fond au sceau, carte blanche). Copie avec le
    # questionnaire : chaque session de formation recoit une copie du modele.
    his_branded = fields.Boolean("HIS Look", help="Answer page in the HIS colours.")

    @api.model
    def _his_brand(self, xmlids):
        # Questionnaires noupdate : la RH peut en supprimer un, on ignore l'absent.
        for xmlid in xmlids:
            survey = self.env.ref(xmlid, raise_if_not_found=False)
            if survey:
                survey.his_branded = True
