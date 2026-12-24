"""Codes articles par famille (Mohamed, 2026-12-23) : le compteur INV- disparait.

Les prefixes arrivent par data/product_category_data.xml. La caisse Cafeteria est en
noupdate : elle recoit ici les onglets des deux familles sorties de « Divers ».
Les fiches existantes gardent leur code INV- ; tools/import_seed_catalogue.py pose le nouveau.
"""

from odoo import SUPERUSER_ID, Command, api
from odoo.addons.his_stock_mdm import creer_compteurs_sans_categorie


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    cafeteria = env.ref("his_stock_mdm.pos_config_cafeteria", raise_if_not_found=False)
    if cafeteria:
        onglets = env.ref("his_stock_mdm.pos_categ_chaud") | env.ref("his_stock_mdm.pos_categ_glaces")
        cafeteria.iface_available_categ_ids = [Command.link(onglet.id) for onglet in onglets]
    creer_compteurs_sans_categorie(env)
    ancien = env.ref("his_stock_mdm.seq_product_internal_reference", raise_if_not_found=False)
    if ancien:
        ancien.unlink()
