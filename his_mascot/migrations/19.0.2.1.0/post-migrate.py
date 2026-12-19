# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Le reglage d'un seul modele devient la liste : le modele choisi passe en tete s'il n'y est pas deja."""

from odoo import SUPERUSER_ID, api

PARAM = "his_mascot.llm_model"


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    icp = env["ir.config_parameter"].sudo()
    chosen = (icp.get_param(PARAM) or "").strip()
    Model = env["his.mascot.llm.model"].sudo()
    if chosen and not Model.search_count([("name", "=", chosen)]):
        first = Model.search([], limit=1)
        Model.create({"name": chosen, "sequence": (first.sequence if first else 10) - 1})
    icp.search([("key", "=", PARAM)]).unlink()
