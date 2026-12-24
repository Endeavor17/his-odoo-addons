# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Le magasinier approuve ses demandes d'achat courantes (2026-12-24).

Le role et la liste des familles sont en noupdate : une base deja en service les recoit ici.
"""

from odoo import SUPERUSER_ID, Command, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    role = env.ref("his_role_catalogue.role_magasinier", raise_if_not_found=False)
    if role:
        role.group_ids = [Command.link(env.ref("his_purchase.group_direct_request").id)]
    for name in ("categ_copy", "categ_cafe", "categ_restaurant", "categ_menage"):
        category = env.ref("his_stock_mdm." + name, raise_if_not_found=False)
        if category:
            category.his_direct_request = True
