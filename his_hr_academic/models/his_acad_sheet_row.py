"""Une reponse de renouvellement en ligne de l'onglet "SPRING 27 I RENEW ENGAGEMENT (Form)" du classeur
FACULTY AFFAIRS 26-27 (spec 2026-12-20-renewal-sheet-writeback). Colonnes et libelles = ceux du
formulaire Google des enseignants : une valeur mal placee se corrige ici, en une ligne."""

import re

import pytz
from odoo import fields

ROW_WIDTH = 365  # A..NA

# Colonnes par departement : (module, deja enseigne, annees, dans la specialite, langue) x 3 emplacements.
# MI confirme par la ligne reelle du 2026-12-20 ; les autres suivent l'ordre du formulaire.
DEPT_BLOCKS = {
    "MI": {
        "module": ("N", "AW", "CF"),
        "taught": ("AU", "CD", "DN"),
        "years": ("AV", "CE", "DO"),
        "inspec": ("ME", "MF", "MG"),
        "lang": ("MV", "MW", "MX"),
    },
    "ST": {
        "module": ("DP", "DS", "DV"),
        "taught": ("DQ", "DT", "DW"),
        "years": ("DR", "DU", "DX"),
        "inspec": ("MH", "MI", "MJ"),
    },
    "SEGC": {
        "module": ("DY", "MT", "MU"),
        "taught": ("FV", "HT", "JQ"),
        "years": ("FW", "HU", "JR"),
        "inspec": ("MK", "ML", "MM"),
        "lang": ("MY", "MZ", "NA"),
    },
    "SHS": {
        "module": ("JS", "JV", "JY"),
        "taught": ("JT", "JW", "JZ"),
        "years": ("JU", "JX", "KA"),
        "inspec": ("MN", "MO", "MP"),
    },
    "DSP": {
        "module": ("KB", "KE", "KH"),
        "taught": ("KC", "KF", "KI"),
        "years": ("KD", "KG", "KJ"),
        "inspec": ("MQ", "MR", "MS"),
    },
}
# Campus+ : premiere colonne du bloc ; emplacement = (module, deja enseigne, specialite, annees) x 2.
CAMPUS_BLOCKS = {"MI": "KM", "SHS": "KU", "SEGC": "LC", "DSP": "LK"}

YES_NO_AR = {"yes": "نعم", "no": "لا"}
CONTINUE_AR = {"yes": "نعم، يمكنني الالتزام لسداسي آخر", "no": "عفوا، لا يمكنني الالتزام في هذا السداسي"}
RANK_AR = {
    "PROF": "استاذ التعليم العالي (PROFESSEUR)",
    "MCA": 'استاذ محاضر "أ" (MCA)',
    "MCB": 'استاذ محاضر "ب" (MCB)',
    "MAA": 'استاذ مساعد "أ" (MAA)',
    "MAB": "أستاذ معيد / مستخلف / متربص / مؤقت",
    "VAC": "أستاذ معيد / مستخلف / متربص / مؤقت",
    "PHD": "طالب دكتوراه أو دكتور متخرج",
}
DEPT_AR = {
    "MI": "MI قسم رياضيات وإعلام آلي (فرنسي و انجليزي)",
    "ST": "ST قسم علوم وتكنولوجيا (انجليزي)",
    "SEGC": "SEGC قسم علوم اقتصادية، والتسيير وعلوم تجارية (عربي و انجليزي)",
    "SHS": "SHS قسم علوم إنسانية واجتماعية (عربي)",
    "DSP": "DSP قسم حقوق وعلوم سياسية (عربي)",
}
DAYS_AR = {"sat": "السبت", "sun": "الأحد", "mon": "الإثنين", "tue": "الثلاثاء", "wed": "الأربعاء", "thu": "الخميس"}
DAYS_UNKNOWN_AR = "لا أستطيع تحديد اليوم، فالأمر متعلق ببرنامجي الزمني في الجامعة الأصلية"
HOURS_UNKNOWN_AR = "لا أستطيع تحديد ذلك في الوقت الحالي"
NO_EXPERIENCE_AR = "لاتوجد لدي خبرة في التعليم"
TEN_YEARS_AR = "أكثر من 10 سنوات"
LANG_AR = {
    "ar": "اللغة العربية",
    "fr": "اللغة الفرنسية",
    "en": "اللغة الانجليزية",
    "ar_en": "اللغة العربية و الانجليزية معا",
    "fr_en": "اللغة الفرنسية و الانجليزية معا",
}
FLIPPED_AR = {
    "never": "لم اسمع به من قبل",
    "heard": "سمعت به فقط",
    "superficial": "لدي معرفة سطحية",
    "limited": "لدي معرفة محدودة",
    "good": "لدي معرفة جيدة",
}
LEVEL_AR = {
    "unspecified": "غيرر محدد",  # sic, comme dans le formulaire
    "none": "لا أجيدها",
    "basic": "أساسي",
    "conversational": "مستوى محادثة",
    "fluent": "بطلاقة",
}
TOOL_AR = {
    "his_hr_academic.tool_lms": "LEARNING MANAGEMENT SYSTEMS (MOODLE)",
    "his_hr_academic.tool_visio": "ZOOM / TEAMS / GOOGLE MEET",
    "his_hr_academic.tool_video": "LECTURE VIDEO RECORDING",
    "his_hr_academic.tool_quiz": "INTERACTIVE QUIZZES (KAHOOT / QUIZIZZ/ BLOOKET)",
    "his_hr_academic.tool_ai": "ARTIFICIAL INTELLIGENCE TOOLS",
    "his_hr_academic.tool_other": "OTHERS",
}
SHEET_TZ = "Africa/Algiers"
LEVEL_RE = re.compile(r"^([LM]\d)\b")


def col(letters):
    """Index of a sheet column (A = 0)."""
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _rank_label(env, rank):
    """A rank without option in the form (Professional): its Odoo label, in Arabic when installed."""
    if not rank:
        return ""
    lang = "ar_001" if env["res.lang"]._lang_get("ar_001") else env.lang
    labels = (
        env["his.person"]._fields["rang_academique"]._description_selection(env(context=dict(env.context, lang=lang)))
    )
    return dict(labels).get(rank, rank)


def _years(n):
    return TEN_YEARS_AR if n >= 10 else str(n)


def _module_text(module):
    """`<level>-<name>` like the form's options; the level comes from a course group (L1, M1...)."""
    courses = module.env["his.academic.course"].sudo().search([("module_id", "=", module.id)], order="id desc")
    for course in courses:
        level = LEVEL_RE.match(course.group_id.name or "")
        if level:
            return f"{level.group(1)}-{module.name}"
    return module.name


def _as_text(value):
    """W7 writes with USER_ENTERED (the timestamp becomes a date): a typed text starting like a
    formula, or a number with a leading zero, gets the apostrophe that keeps it plain text."""
    if value and (value[0] in "=+-@" or (value[0] == "0" and len(value) > 1 and value.isdigit())):
        return "'" + value
    return value


def renewal_row(renewal):
    """The 365 cells of one renewal answer (empty string = empty cell)."""
    renewal = renewal.sudo()
    env = renewal.env
    row = [""] * ROW_WIDTH

    def put(letters, value):
        row[col(letters)] = value or ""

    stamp = pytz.utc.localize(renewal.answered_at or fields.Datetime.now()).astimezone(pytz.timezone(SHEET_TZ))
    person = renewal.person_id
    put("A", stamp.strftime("%Y-%m-%d %H:%M:%S"))  # the only cell left to USER_ENTERED parsing
    put("B", renewal.his_acad_name_ar)
    put("C", person.name)
    put("D", person.email)
    put("E", renewal.his_acad_phone)
    put("F", RANK_AR.get(renewal.his_acad_grade) or _rank_label(env, renewal.his_acad_grade))
    put("G", renewal.his_acad_university_id.name or renewal.his_acad_university_other)
    typed = () if renewal.his_acad_university_id else (col("G"),)
    put("H", renewal.his_acad_specialization)
    years = renewal.his_acad_years_teaching
    put("I", NO_EXPERIENCE_AR if not years else str(years))
    put("J", CONTINUE_AR.get(renewal.continue_wish))
    if renewal.continue_wish != "yes":
        return _protect(row, typed)
    put("K", HOURS_UNKNOWN_AR if renewal.hours_unknown else str(renewal.weekly_hours or ""))
    if renewal.days_unknown:
        put("L", DAYS_UNKNOWN_AR)
    else:
        days = set(renewal.daypart_ids.mapped("weekday"))
        put("L", ", ".join(DAYS_AR[d] for d in DAYS_AR if d in days))
    put("M", DEPT_AR.get(renewal.faculty_id.code) or renewal.faculty_id.name)
    wishes = renewal.wish_ids.sorted("sequence")
    slots = {}
    for wish in wishes.filtered(lambda w: not w.online):
        block = DEPT_BLOCKS.get(wish.module_id.faculty_id.code)
        slot = slots.get(wish.module_id.faculty_id.code, 0)
        if not block or slot >= 3:
            continue
        slots[wish.module_id.faculty_id.code] = slot + 1
        put(block["module"][slot], _module_text(wish.module_id))
        put(block["taught"][slot], YES_NO_AR.get(wish.taught_before))
        put(block["years"][slot], _years(wish.years_taught) if wish.language else "")
        put(block["inspec"][slot], YES_NO_AR.get(wish.in_specialty))
        if "lang" in block:
            put(block["lang"][slot], LANG_AR.get(wish.language))
    if renewal.his_acad_campus != "yes":
        put("KK", YES_NO_AR.get(renewal.his_acad_campus))
        return _protect(row, typed)
    online = wishes.filtered("online")
    put("KK", YES_NO_AR["yes"])
    put("KL", DEPT_AR.get(online[:1].module_id.faculty_id.code))
    campus_slots = {}
    for wish in online:
        code = wish.module_id.faculty_id.code
        start = CAMPUS_BLOCKS.get(code)
        slot = campus_slots.get(code, 0)
        if not start or slot >= 2:
            continue
        campus_slots[code] = slot + 1
        first = col(start) + 4 * slot
        row[first] = _module_text(wish.module_id)
        row[first + 1] = YES_NO_AR.get(wish.taught_before) or ""
        row[first + 2] = YES_NO_AR.get(wish.in_specialty) or ""
        row[first + 3] = _years(wish.years_taught)
    put("LS", FLIPPED_AR.get(renewal.his_acad_flipped_level))
    put("LT", renewal.his_acad_flipped_definition)
    put("LU", YES_NO_AR.get(renewal.his_acad_redesigned))
    put("LV", renewal.his_acad_digital_concerns)
    put("LW", renewal.his_acad_digital_handling)
    put("LX", YES_NO_AR.get(renewal.his_acad_recorded_before))
    put("LY", YES_NO_AR.get(renewal.his_acad_recording_ok))
    put("LZ", LEVEL_AR.get(renewal.his_acad_level_ar))
    put("MA", LEVEL_AR.get(renewal.his_acad_level_fr))
    put("MB", LEVEL_AR.get(renewal.his_acad_level_en))
    tool_text = {env.ref(xmlid, raise_if_not_found=False): text for xmlid, text in TOOL_AR.items()}
    put("MC", ", ".join(tool_text.get(tool) or tool.name for tool in renewal.his_acad_tool_ids.sorted("sequence")))
    return _protect(row, typed)


# Cellules tapees par l'enseignant : toujours du texte (« 50% », « TRUE », « (0555) » resteraient
# sinon des nombres ou des booleens sous USER_ENTERED).
TYPED = {col(c) for c in ("B", "E", "H", "LT", "LV", "LW")}


def _protect(row, typed=()):
    typed = TYPED | set(typed)
    return row[:1] + [
        ("'" + value if value else value) if i in typed else _as_text(value) for i, value in enumerate(row[1:], 1)
    ]
