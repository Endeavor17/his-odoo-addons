from odoo import fields, models

from .his_acad_wish import YES_NO

MAX_ONLINE_WISHES = 2
MAX_YEARS_TEACHING = 60
FLIPPED_LEVELS = [
    ("never", "Never heard of it"),
    ("heard", "Only heard of it"),
    ("superficial", "Superficial knowledge"),
    ("limited", "Limited knowledge"),
    ("good", "Good knowledge"),
]
LANG_LEVELS = [
    ("unspecified", "Not specified"),
    ("none", "I do not speak it"),
    ("basic", "Basic"),
    ("conversational", "Conversational"),
    ("fluent", "Fluent"),
]
# Reponses Campus+ : effacees quand l'enseignant n'est pas interesse.
CAMPUS_FIELDS = {
    "flipped_level": "his_acad_flipped_level",
    "flipped_definition": "his_acad_flipped_definition",
    "redesigned": "his_acad_redesigned",
    "concerns": "his_acad_digital_concerns",
    "handling": "his_acad_digital_handling",
    "recorded_before": "his_acad_recorded_before",
    "recording_ok": "his_acad_recording_ok",
    "level_ar": "his_acad_level_ar",
    "level_fr": "his_acad_level_fr",
    "level_en": "his_acad_level_en",
}
CAMPUS_TEXTS = ("flipped_definition", "concerns", "handling")
CAMPUS_SELECTIONS = {
    "flipped_level": FLIPPED_LEVELS,
    "redesigned": YES_NO,
    "recorded_before": YES_NO,
    "recording_ok": YES_NO,
    "level_ar": LANG_LEVELS,
    "level_fr": LANG_LEVELS,
    "level_en": LANG_LEVELS,
}


class HisAcadProfileMixin(models.AbstractModel):
    """The teacher's profile and Campus+ answers of the academics' form, asked by the application
    form (hr.applicant) and by the renewal survey (his.acad.renewal)."""

    _name = "his.acad.profile.mixin"
    _description = "Teacher Form Answers"

    his_acad_name_ar = fields.Char(string="Name in Arabic")
    # restrict : supprimer une universite choisie viderait la reponse ; l'archiver suffit.
    his_acad_university_id = fields.Many2one("his.acad.university", string="Home University", ondelete="restrict")
    his_acad_university_other = fields.Char(string="Other University", help="Not in the list.")
    his_acad_specialization = fields.Char(string="Exact Specialization")
    his_acad_years_teaching = fields.Integer(string="Years of University Teaching")
    his_acad_campus = fields.Selection(YES_NO, string="Interested in Campus+")
    his_acad_flipped_level = fields.Selection(FLIPPED_LEVELS, string="Knowledge of Flipped Learning")
    his_acad_flipped_definition = fields.Text(string="Flipped Learning in Own Words")
    his_acad_redesigned = fields.Selection(YES_NO, string="Redesigned a Course for Online Learning")
    his_acad_digital_concerns = fields.Text(string="Concerns about Digital Platforms")
    his_acad_digital_handling = fields.Text(string="How the Concerns Were Handled")
    his_acad_recorded_before = fields.Selection(YES_NO, string="Appeared in Teaching Recordings")
    his_acad_recording_ok = fields.Selection(YES_NO, string="Comfortable with Recordings")
    his_acad_level_ar = fields.Selection(LANG_LEVELS, string="Arabic Level")
    his_acad_level_fr = fields.Selection(LANG_LEVELS, string="French Level")
    his_acad_level_en = fields.Selection(LANG_LEVELS, string="English Level")
    his_acad_tool_ids = fields.Many2many("his.acad.digital.tool", string="Digital Tools Used")

    def _his_acad_active(self, model, ids):
        ids = [i for i in ids if isinstance(i, int) and i > 0]
        Model = self.env[model].sudo().with_context(active_test=True)
        return Model.search([("id", "in", ids)]) if ids else Model

    def _his_acad_online_modules(self):
        """Modules taught online (a digital or flipped course): the Campus+ choices."""
        # active_test force : le lien personnel lit la candidature en active_test=False.
        Course = self.env["his.academic.course"].sudo().with_context(active_test=True)
        courses = Course.search([("mode", "in", ("digital", "flipped"))])
        return courses.module_id.filtered("active")

    def _his_acad_profile_errors(self, values):
        """Error keys of the profile answers (name in Arabic, university, specialization, years)."""
        errors = []
        if not (values.get("name_ar") or "").strip():
            errors.append("name_ar")
        university = self._his_acad_active("his.acad.university", [values.get("university_id") or 0])
        if not (university or (values.get("university_other") or "").strip()):
            errors.append("university")
        if not (values.get("specialization") or "").strip():
            errors.append("specialization")
        years = values.get("years_teaching")
        if not (isinstance(years, int) and 0 <= years <= MAX_YEARS_TEACHING):
            errors.append("years")
        return errors

    def _his_acad_profile_vals(self, values):
        university = self._his_acad_active("his.acad.university", [values.get("university_id") or 0])
        return {
            "his_acad_name_ar": values["name_ar"].strip()[:128],
            "his_acad_university_id": university[:1].id,
            "his_acad_university_other": False if university else (values.get("university_other") or "").strip()[:256],
            "his_acad_specialization": values["specialization"].strip()[:256],
            "his_acad_years_teaching": values["years_teaching"],
        }

    def _his_acad_campus_error(self, values):
        """True when the Campus+ part is wrong: unanswered while online modules exist, or "yes"
        with a missing answer, a module not taught online or a classroom module again."""
        online = self._his_acad_online_modules()
        campus = values.get("campus")
        if not online:
            return False
        if campus not in ("yes", "no"):
            return True
        if campus == "no":
            return False
        wishes = values.get("online_wishes") or []
        ids = {w.get("module_id") for w in wishes}
        if self.env["his.acad.wish"]._his_clean(wishes, MAX_ONLINE_WISHES, online=True) is None:
            return True
        if not ids <= set(online.ids) or ids & {w.get("module_id") for w in values.get("wishes") or []}:
            return True
        if any(values.get(key) not in dict(choices) for key, choices in CAMPUS_SELECTIONS.items()):
            return True
        if not all((values.get(key) or "").strip() for key in CAMPUS_TEXTS):
            return True
        return not self._his_acad_active("his.acad.digital.tool", values.get("tool_ids") or [])

    def _his_acad_campus_vals(self, values):
        """(fields to write, online wish commands) of a valid Campus+ part; everything cleared
        when the teacher is not interested or no module is taught online."""
        campus = values.get("campus") == "yes" and bool(self._his_acad_online_modules())
        vals = {"his_acad_campus": values.get("campus") if values.get("campus") in ("yes", "no") else False}
        if not campus:
            vals.update(dict.fromkeys(CAMPUS_FIELDS.values(), False), his_acad_tool_ids=[(6, 0, [])])
            return vals, []
        vals.update(
            {
                field: values[key].strip()[:2000] if key in CAMPUS_TEXTS else values[key]
                for key, field in CAMPUS_FIELDS.items()
            }
        )
        vals["his_acad_tool_ids"] = [(6, 0, self._his_acad_active("his.acad.digital.tool", values["tool_ids"]).ids)]
        online = self.env["his.acad.wish"]._his_clean(values["online_wishes"], MAX_ONLINE_WISHES, online=True)
        return vals, online
