# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import SUPERUSER_ID, api
from odoo.addons.his_pos_finance.hooks import set_category_income


def migrate(cr, version):
    # « Café & Thé » et « Glaces », sorties de « Divers », vendent sur le meme compte 700200.
    env = api.Environment(cr, SUPERUSER_ID, {})
    for company in env["res.company"].search([]):
        if company.chart_template:
            set_category_income(env, company)
