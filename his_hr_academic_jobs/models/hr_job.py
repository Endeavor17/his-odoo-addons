from odoo import fields, models

# Texte d'exemple de website_hr_recruitment (anglais, « Belgium ») : reconnu a ces mots.
SAMPLE_MARKERS = {"website_description": "Valid work permit for Belgium", "job_details": "Days to get an Offer"}


class HrJob(models.Model):
    _inherit = "hr.job"

    # Chaque appel porte son propre texte : pas d'exemple d'Odoo sur le site HIS.
    website_description = fields.Html(default=False)
    job_details = fields.Html(default=False)


def post_init_hook(env):
    """website_hr_recruitment vient d'ecrire son exemple sur chaque poste existant."""
    jobs = env["hr.job"].with_context(active_test=False, lang="en_US").search([])
    for field, marker in SAMPLE_MARKERS.items():
        jobs.filtered(lambda j, f=field, m=marker: m in str(j[f] or "")).write({field: False})
