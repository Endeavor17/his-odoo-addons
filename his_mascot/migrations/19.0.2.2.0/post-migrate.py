# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""La mascotte change de nom (Zellij -> Oblivious, demande du 2026-12-21). Ses textes sont en noupdate :
on remplace le nom dans chaque langue de chaque texte traduisible, y compris ceux qu'un admin a ecrits."""

RENAMES = (("Zellij", "Oblivious"), ("زليج", "أوبليفيوس"))
COLUMNS = (
    ("his_mascot_answer", "answer"),
    ("his_mascot_answer", "link_label"),
    ("his_mascot_tour_step", "name"),
    ("his_mascot_tour_step", "body"),
    # aide des listes vides (Aides, Modeles) : la mise a jour ne reecrit que l'anglais
    ("ir_act_window", "help"),
)


def migrate(cr, version):
    for table, column in COLUMNS:
        value = "value"
        for old, new in RENAMES:
            value = f"replace({value}, '{old}', '{new}')"
        # colonnes traduisibles = jsonb {langue: texte} ; on ne touche que les lignes qui portent l'ancien nom
        cr.execute(
            f"""
            UPDATE {table} t
               SET {column} = (SELECT jsonb_object_agg(key, {value}) FROM jsonb_each_text(t.{column}))
             WHERE t.{column}::text ~ 'Zellij|زليج'
            """
        )
