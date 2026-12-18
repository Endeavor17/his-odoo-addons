# Part of Odoo. See LICENSE file for full copyright and licensing details.

FAKE_URL = "http://llm.invalid/v1"


def enable_llm(env, users=(), **params):
    """Allume le modele pour un groupe de test qui contient `users`. Aucune vraie cle."""
    icp = env["ir.config_parameter"].sudo()
    values = {"enabled": "True", "base_url": FAKE_URL, "model": "test-model", "api_key": "test-key"}
    values.update(params)
    for key, value in values.items():
        icp.set_param(f"his_mascot.llm_{key}", value)
    group = env["res.groups"].create({"name": "Mascot model pilot (test)"})
    env.company.his_mascot_llm_group_ids = group
    for user in users:
        user.group_ids |= group
    return group
