"""Famille de code des plats (MNU-0001) : les categories du menu sont en noupdate."""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for xmlid in ("product_category_cafeteria_menu", "product_category_menu"):
        categorie = env.ref(f"his_pos_menu.{xmlid}", raise_if_not_found=False)
        if categorie:
            categorie.his_code_prefix = "MNU"
