# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Le reglage d'un seul modele devient la liste : le modele choisi passe en tete s'il n'y est pas deja."""

from odoo import SUPERUSER_ID, api

PARAM = "his_mascot.llm_model"
# les lignes du fichier de donnees, qui ne les cree qu'a la premiere installation (forcecreate=0)
DEFAULTS = (("llm_model_qwen", "qwen/qwen4-35b-a3b", 10), ("llm_model_minimax", "minimaxai/minimax-m3.1-flash", 20))


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    icp = env["ir.config_parameter"].sudo()
    chosen = (icp.get_param(PARAM) or "").strip()
    Model = env["his.mascot.llm.model"].sudo()
    for xmlid, name, sequence in DEFAULTS:
        if not env.ref(f"his_mascot.{xmlid}", raise_if_not_found=False) and not Model.search_count(
            [("name", "=", name)]
        ):
            record = Model.create({"name": name, "sequence": sequence})
            env["ir.model.data"]._update_xmlids([{"xml_id": f"his_mascot.{xmlid}", "record": record, "noupdate": True}])
    if chosen and not Model.search_count([("name", "=", chosen)]):
        first = Model.search([], limit=1)
        Model.create({"name": chosen, "sequence": (first.sequence if first else 10) - 1})
    icp.search([("key", "=", PARAM)]).unlink()
