# Part of Odoo. See LICENSE file for full copyright and licensing details.


def post_init_hook(env):
    """Le menu de mail a deja sa traduction (« Canaux ») : Odoo ne remplace pas
    une traduction existante a l'installation, on recharge donc celles du module
    en les imposant."""
    langs = [code for code, _name in env["res.lang"].get_installed()]
    env["ir.module.module"]._load_module_terms(["his_discuss"], langs, overwrite=True)
