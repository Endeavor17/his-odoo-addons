import json

# The real teacher pieces list (Faculty Affairs, 2026-12-14). The types are noupdate: an existing
# base is aligned here; a new base gets them from the data file and the translations.
RENAMED = {
    "doc_type_acad_bank": ("Teacher: crossed cheque", "Enseignant : chèque barré", "الأستاذ: صك مشطوب"),
    "doc_type_acad_diplomas": (
        "Teacher: last diploma",
        "Enseignant : dernier diplôme",
        "الأستاذ: آخر شهادة متحصل عليها",
    ),
    "doc_type_acad_employer_authorisation": (
        "Teacher: home-university authorisation",
        "Enseignant : autorisation de l'université d'origine",
        "الأستاذ: رخصة التأطير من الجامعة الأم",
    ),
}


def _type_id(cr, name):
    cr.execute("SELECT res_id FROM ir_model_data WHERE module = 'his_hr_academic' AND name = %s", [name])
    row = cr.fetchone()
    return row and row[0]


def migrate(cr, version):
    # Pay: the real HR-04 deducts unfinished work pro rata (pay lines already computed stay as they are).
    cr.execute("UPDATE res_company SET his_acad_short_progress = 'pro_rata'")
    for xmlid, (en, fr, ar) in RENAMED.items():
        type_id = _type_id(cr, xmlid)
        if type_id:
            names = json.dumps({"en_US": en, "fr_FR": fr, "ar_001": ar})
            cr.execute("UPDATE his_hr_document_type SET name = name || %s::jsonb WHERE id = %s", [names, type_id])
    authorisation = _type_id(cr, "doc_type_acad_employer_authorisation")
    if authorisation:
        cr.execute(
            "UPDATE his_hr_document_type SET his_acad_yearly = TRUE, multiple = TRUE WHERE id = %s", [authorisation]
        )
        cr.execute("UPDATE his_hr_document SET multiple = TRUE WHERE type_id = %s", [authorisation])
    cv = _type_id(cr, "doc_type_acad_cv")
    if cv:
        # Existing CV documents stay in the files; the type is no longer asked.
        cr.execute("UPDATE his_hr_document_type SET active = FALSE WHERE id = %s", [cv])
        # A CV request still waiting, with no file, is no longer asked.
        cr.execute("DELETE FROM his_hr_document WHERE type_id = %s AND state = 'missing' AND file_name IS NULL", [cv])
