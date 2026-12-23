# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""« Staff Jobs » devient « Open Positions ». Une mise a jour change la source anglaise mais garde
les traductions deja en base : on les retire ici, fr.po et ar.po remettent les nouvelles."""


def migrate(cr, version):
    for table, model, xmlid in (
        ("ir_ui_menu", "ir.ui.menu", "menu_his_staff_jobs"),
        ("ir_act_window", "ir.actions.act_window", "action_his_staff_jobs"),
    ):
        cr.execute(
            f"""UPDATE {table} t SET name = jsonb_build_object('en_US', t.name->>'en_US')
                  FROM ir_model_data d
                 WHERE d.module = 'his_hr_recruitment' AND d.name = %s AND d.model = %s
                   AND d.res_id = t.id AND t.name->>'en_US' = 'Staff Jobs'""",
            (xmlid, model),
        )
