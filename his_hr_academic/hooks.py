def post_init_hook(env):
    """Vacataire versions created before this module (the type exists since his_hr_base)
    leave the pay sheet and the time clock too."""
    vacataire = env.ref("his_hr_base.contract_type_dz_vacataire", raise_if_not_found=False)
    if not vacataire:
        return
    env["hr.version"].sudo().with_context(active_test=False, tracking_disable=True).search(
        [("contract_type_id", "=", vacataire.id)]
    ).write({"his_on_pay_sheet": False, "his_time_tracked": False})
