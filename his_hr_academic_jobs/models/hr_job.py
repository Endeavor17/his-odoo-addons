from odoo import _, api, fields, models
from odoo.exceptions import AccessError

# Texte d'exemple de website_hr_recruitment (anglais, « Belgium ») : reconnu a ces mots.
SAMPLE_MARKERS = {"website_description": "Valid work permit for Belgium", "job_details": "Days to get an Offer"}


class HrJob(models.Model):
    _inherit = "hr.job"

    # Chaque appel porte son propre texte : pas d'exemple d'Odoo sur le site HIS.
    website_description = fields.Html(default=False)
    job_details = fields.Html(default=False)

    def _his_check_publication(self):
        """Le site du coeur suit la meme regle que notre bouton : un poste du personnel a sa demande approuvee."""
        if not self.env.su and self.sudo().filtered(
            lambda j: j.is_published and j.his_staff and j.his_request_id.state != "approved"
        ):
            raise AccessError(_("Only a job with an approved job request is published."))

    @api.model_create_multi
    def create(self, vals_list):
        jobs = super().create(vals_list)
        jobs._his_check_publication()
        return jobs

    def write(self, vals):
        res = super().write(vals)
        if {"is_published", "website_published", "his_staff"} & vals.keys():
            self._his_check_publication()
        return res


def post_init_hook(env):
    """website_hr_recruitment vient d'ecrire son exemple sur chaque poste existant."""
    jobs = env["hr.job"].with_context(active_test=False, lang="en_US").search([])
    for field, marker in SAMPLE_MARKERS.items():
        jobs.filtered(lambda j, f=field, m=marker: m in str(j[f] or "")).write({field: False})
