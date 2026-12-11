from odoo import api, models

DESIGNER = "his_report_templates.group_template_designer"


class HrJob(models.Model):
    _inherit = "hr.job"

    @api.model
    def _his_groupes_sensibles(self):
        # Un modele execute du Python sur le serveur : comme l'administration, ce groupe
        # ne vient jamais d'un poste (un RH qui change de poste se l'accorderait). Il se
        # donne a la main dans Reglages et la revue d'acces le montre en derogation.
        sensibles = super()._his_groupes_sensibles()
        designer = self.env.ref(DESIGNER, raise_if_not_found=False)
        if not designer:
            return sensibles
        return sensibles | self.env["res.groups"].search([]).filtered(lambda g: designer in (g | g.all_implied_ids))
