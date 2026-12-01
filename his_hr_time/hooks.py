from odoo import fields


def post_init_hook(env):
    """Le bareme algerien sur tous les contrats existants, et les heures
    supplementaires a approuver : sans cela la pre-approbation n'a rien a faire
    (le natif les approuverait toutes)."""
    ruleset = env.ref("his_hr_time.ruleset_dz")
    versions = env["hr.version"].sudo().with_context(active_test=False, tracking_disable=True).search([])
    versions.write({"ruleset_id": ruleset.id})
    env["res.company"].sudo().search([]).write(
        {"attendance_overtime_validation": "by_manager", "attendance_from_systray": False}
    )
    # Pas d'anomalie avant la mise en service (historique des lecteurs).
    env["ir.config_parameter"].sudo().set_param("his_hr.matching_start_date", str(fields.Date.today()))
