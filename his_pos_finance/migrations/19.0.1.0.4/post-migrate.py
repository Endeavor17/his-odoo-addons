# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import SUPERUSER_ID, api
from odoo.addons.his_pos_finance.hooks import link_till_positions


def migrate(cr, version):
    # La reventilation des ventes par caisse n'etait pas gardee : le coeur vidait la liste des positions.
    env = api.Environment(cr, SUPERUSER_ID, {})
    for company in env["res.company"].search([]):
        if company.chart_template:
            link_till_positions(env, company)
