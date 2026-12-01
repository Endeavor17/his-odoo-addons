def post_init_hook(env):
    """Le libre-service arrive par le poste : on reapplique les roles de tous
    les salaries qui ont deja un compte, sinon il n'arriverait qu'au prochain
    changement de poste."""
    env["hr.employee"].sudo().search([("user_id", "!=", False)])._his_appliquer_roles_du_poste()
