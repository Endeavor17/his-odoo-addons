from markupsafe import Markup
from odoo import _, api, fields, models, tools
from odoo.addons.his_hr_dossier.models.lang import his_lang, his_lang_id
from odoo.exceptions import AccessError, UserError

from .his_acad_need import check_group
from .his_acad_sheet import check_sheet_actor
from .his_acad_wish import YES_NO

ACAD_STATES = [
    ("cv_registered", "CV Registered"),
    ("form_sent", "Form Sent"),
    ("in_pool", "In the CV Pool"),
    ("shortlisted", "Shortlisted"),
    ("interview_scheduled", "Interview Scheduled"),
    ("validated", "Validated"),
    ("not_validated", "Not Validated"),
    ("sheet_sent", "Teaching Sheet Sent"),
]
# Le formulaire se remplit (ou se corrige) tant que la candidature n'est pas retenue.
FORM_STATES = ("cv_registered", "form_sent", "in_pool")
MAX_WISHES = 3
MAX_ONLINE_WISHES = 2
MAX_YEARS_TEACHING = 60
DEGREES = [
    ("hdr", "University Habilitation (HDR)"),
    ("state_doctorate", "State Doctorate"),
    ("doctorate", "Doctorate (PhD)"),
    ("magister", "Magister"),
    ("engineer", "State Engineer"),
    ("master", "Master"),
    ("des", "DES"),
    ("deua", "DEUA"),
    ("licence", "Licence (Bachelor)"),
    ("other", "Other"),
]
# shortcut: a selection, not an integer; switch to an integer if HR needs "at least N hours"
WEEKLY_HOURS = [(str(h), f"{h} h") for h in range(3, 13)] + [("no_limit", "No Limit"), ("unknown", "Can't Say Yet")]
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
# Langues d'un voeu -> drapeaux « enseigne en » de la candidature.
LANG_FLAGS = {"ar": ("ar",), "fr": ("fr",), "en": ("en",), "ar_en": ("ar", "en"), "fr_en": ("fr", "en")}
# Reponses Campus+ : effacees quand le candidat n'est pas interesse.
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
# Ecrits par les boutons (sudo) seulement, comme le deroule du personnel.
ACAD_PROTECTED = {
    "his_acad_state",
    "his_acad_form_on",
    "his_acad_grid_input_id",
    "his_acad_need_id",
    "his_acad_score",
    "his_is_academic",
    "his_is_staff",
}
GRID_SCORES = ("style", "behaviour", "class", "expertise")
ACADEMIC_GROUPS = ("his_hr_academic.group_acad_hr", "his_hr_academic.group_acad_pedagogy")


class HrApplicant(models.Model):
    """Academic track of an application (process 01): a teaching call (`hr.job.his_academic`)
    moves its applicants along `his_acad_state`; the staff pipeline never sees them."""

    _name = "hr.applicant"
    _inherit = ["hr.applicant", "his.acad.steps.mixin"]

    his_is_academic = fields.Boolean(related="job_id.his_academic", store=True, string="Academic Recruitment")
    his_acad_state = fields.Selection(
        ACAD_STATES, string="Academic Step", tracking=True, copy=False, index=True, readonly=True
    )
    his_acad_faculty_id = fields.Many2one("his.faculty", string="Department")
    his_acad_specialty_id = fields.Many2one("his.academic.specialty", string="Specialty")
    his_acad_grade = fields.Selection("_selection_his_acad_grade", string="Academic Rank")
    # Obligatoires dans le formulaire seulement : le vivier importe reste sans valeur.
    his_acad_degree = fields.Selection(DEGREES, string="Highest Degree")
    his_acad_weekly_hours = fields.Selection(WEEKLY_HOURS, string="Weekly Hours Available")
    his_acad_wish_ids = fields.One2many("his.acad.wish", "applicant_id", string="Wished Modules")
    his_acad_wishes_text = fields.Text(string="Other Wishes", help="Wishes that match no module of the catalogue.")
    his_acad_daypart_ids = fields.Many2many("his.acad.daypart", string="Availability")
    his_acad_teach_ar = fields.Boolean(string="Teaches in Arabic")
    his_acad_teach_fr = fields.Boolean(string="Teaches in French")
    his_acad_teach_en = fields.Boolean(string="Teaches in English")
    his_acad_form_on = fields.Datetime(string="Form Received On", readonly=True, copy=False)
    # --- Formulaire v2 (formulaire Google des enseignants, printemps 2027) ---
    his_acad_name_ar = fields.Char(string="Name in Arabic")
    # restrict : supprimer une universite choisie viderait la reponse du candidat ; l'archiver suffit.
    his_acad_university_id = fields.Many2one("his.acad.university", string="Home University", ondelete="restrict")
    his_acad_university_other = fields.Char(string="Other University", help="Not in the list.")
    his_acad_specialization = fields.Char(string="Exact Specialization")
    his_acad_years_teaching = fields.Integer(string="Years of University Teaching")
    his_acad_days_unknown = fields.Boolean(string="Days Not Known Yet")
    his_acad_online_wish_ids = fields.One2many(
        "his.acad.wish", "applicant_id", domain=[("online", "=", True)], string="Online Modules", readonly=True
    )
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
    his_acad_grid_input_id = fields.Many2one("survey.user_input", string="Interview Grid", readonly=True, copy=False)
    his_acad_need_id = fields.Many2one("his.acad.need", string="Teaching Need", readonly=True, copy=False, index=True)
    # Les champs du personnel sont reserves a hr.group_hr_user : les groupes academiques les lisent ici.
    his_acad_person_id = fields.Many2one(
        related="his_staff_person_id", string="Person Record", groups=",".join((*ACADEMIC_GROUPS, "hr.group_hr_user"))
    )
    his_acad_suggested_person_id = fields.Many2one(
        related="his_staff_suggested_person_id",
        string="Looks Like",
        groups=",".join((*ACADEMIC_GROUPS, "hr.group_hr_user")),
    )
    his_acad_score = fields.Integer(string="Interview Score (/40)", readonly=True, copy=False)

    _his_reason_methods = ("action_his_acad_reject",)

    @api.model
    def _selection_his_acad_grade(self):
        return self.env["his.person"]._fields["rang_academique"]._description_selection(self.env)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            if any(set(vals) & ACAD_PROTECTED for vals in vals_list):
                raise AccessError(_("This step changes through its buttons only."))
            if any(vals.get("interviewer_ids") for vals in vals_list):
                self.env["hr.job"]._his_acad_check_interviewers()
        applicants = super().create(vals_list)
        for app in applicants.filtered("his_is_academic"):
            app.sudo()._his_acad_start()
        return applicants

    def write(self, vals):
        if not self.env.su:
            if set(vals) & ACAD_PROTECTED:
                raise AccessError(_("This step changes through its buttons only."))
            if "interviewer_ids" in vals:
                self.env["hr.job"]._his_acad_check_interviewers()
            if "job_id" in vals:
                # Une candidature ne change pas de piste (le perimetre de lecture la suit).
                job = self.env["hr.job"].sudo().browse(vals["job_id"])
                if any(app.sudo().job_id.his_academic != job.his_academic for app in self):
                    raise AccessError(_("An application stays in its track: academic or staff."))
        return super().write(vals)

    @api.model
    def get_view(self, view_id=None, view_type="form", **options):
        """Le coeur remplace tout formulaire par celui de l'interviewer pour qui n'est
        qu'interviewer : le formulaire academique, demande explicitement, est garde."""
        academic = self.env.ref("his_hr_academic.hr_applicant_view_form_his_academic", raise_if_not_found=False)
        if view_type == "form" and academic and view_id == academic.id:
            core = next(
                cls
                for cls in type(self).__mro__
                if cls.__module__ == "odoo.addons.hr_recruitment.models.hr_applicant" and "get_view" in vars(cls)
            )
            return super(core, self).get_view(view_id, view_type, **options)
        return super().get_view(view_id, view_type, **options)

    def _inverse_partner_email(self):
        # Comme le personnel : le coeur renommerait le contact trouve par l'email.
        academic = self.filtered(lambda a: a.job_id.sudo().his_academic)
        return super(HrApplicant, self - academic)._inverse_partner_email()

    def get_formview_id(self, access_uid=None):
        user = self.env.user
        if len(self) == 1 and self.sudo().his_is_academic and any(user.has_group(g) for g in ACADEMIC_GROUPS):
            return self.env.ref("his_hr_academic.hr_applicant_view_form_his_academic").id
        return super().get_formview_id(access_uid=access_uid)

    def _his_reply_user(self):
        # La piste academique est suivie par les Affaires professorales, pas par le Recrutement.
        if self.his_is_academic:
            faculty = (
                self.env.ref("his_hr_academic.group_acad_hr")
                .sudo()
                .all_user_ids.filtered(lambda u: u.active and u.email)
            )
            job_user = self.job_id.sudo().user_id
            return job_user if job_user in faculty else faculty.sorted("id")[:1] or super()._his_reply_user()
        return super()._his_reply_user()

    def _his_acad_log(self, step, decision="done", reason=False):
        return self.env["his.acad.step"]._his_log(self, step, decision=decision, reason=reason)

    def _his_acad_start(self):
        """1.1 CV recorded, then 1.2 the personal link to the application form (skipped when
        the form came with the application, from /jobs or the CV pool import)."""
        self.ensure_one()
        self.his_acad_state = "cv_registered"
        self._his_acad_log("CV registered")
        if not self.env.context.get("his_acad_form_filled"):
            self._his_send_link("his_hr_academic.mail_template_acad_form")
            self.his_acad_state = "form_sent"
            self._his_acad_log("Form sent")

    # --- 1.3 Formulaire de candidature (lien personnel ou /jobs) ------------------------

    def _his_acad_online_modules(self):
        """Modules taught online (a digital or flipped course): the Campus+ choices."""
        # active_test force : le lien personnel lit la candidature en active_test=False.
        Course = self.env["his.academic.course"].sudo().with_context(active_test=True)
        courses = Course.search([("mode", "in", ("digital", "flipped"))])
        return courses.module_id.filtered("active")

    def _his_acad_form_errors(self, values):
        errors = []
        # search, pas browse().exists() : un enregistrement archive n'est pas un choix.
        if not self._his_acad_active("his.faculty", [values.get("faculty_id") or 0]):
            errors.append("faculty")
        Wish = self.env["his.acad.wish"]
        if Wish._his_clean(values.get("wishes"), MAX_WISHES) is None:
            errors.append("modules")
        dayparts = self._his_acad_active("his.acad.daypart", values.get("daypart_ids") or [])
        if not (dayparts or values.get("days_unknown")):
            errors.append("dayparts")
        if not values.get("consent"):
            errors.append("consent")
        if values.get("grade") not in dict(self._selection_his_acad_grade()):
            errors.append("grade")
        if values.get("degree") not in dict(DEGREES):
            errors.append("degree")
        if values.get("hours") not in dict(WEEKLY_HOURS):
            errors.append("hours")
        for key in ("name_ar", "phone", "specialization"):
            if not (values.get(key) or "").strip():
                errors.append(key)
        university = self._his_acad_active("his.acad.university", [values.get("university_id") or 0])
        if not (university or (values.get("university_other") or "").strip()):
            errors.append("university")
        years = values.get("years_teaching")
        if not (isinstance(years, int) and 0 <= years <= MAX_YEARS_TEACHING):
            errors.append("years")
        if self._his_acad_campus_error(values):
            errors.append("campus")
        return errors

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
        selections = {
            "flipped_level": FLIPPED_LEVELS,
            "redesigned": YES_NO,
            "recorded_before": YES_NO,
            "recording_ok": YES_NO,
            "level_ar": LANG_LEVELS,
            "level_fr": LANG_LEVELS,
            "level_en": LANG_LEVELS,
        }
        if any(values.get(key) not in dict(choices) for key, choices in selections.items()):
            return True
        if not all((values.get(key) or "").strip() for key in CAMPUS_TEXTS):
            return True
        return not self._his_acad_active("his.acad.digital.tool", values.get("tool_ids") or [])

    def _his_acad_active(self, model, ids):
        ids = [i for i in ids if isinstance(i, int) and i > 0]
        Model = self.env[model].sudo().with_context(active_test=True)
        return Model.search([("id", "in", ids)]) if ids else Model

    def _his_acad_submit_form(self, values):
        """1.3: the application form, from the personal link or /jobs. Returns the error keys
        (empty = recorded). A re-submission before the shortlist replaces the answers."""
        self.ensure_one()
        app = self.sudo().with_context(active_test=True)
        # Une candidature archivee (fusionnee) ne se remplit plus : son vieux lien ne
        # doit pas archiver la candidature active.
        if not app.active or app.his_acad_state not in FORM_STATES:
            return ["state"]
        errors = self._his_acad_form_errors(values)
        if errors:
            return errors
        specialty = self._his_acad_active("his.academic.specialty", [values.get("specialty_id") or 0])
        dayparts = self._his_acad_active("his.acad.daypart", values["daypart_ids"])
        university = self._his_acad_active("his.acad.university", [values.get("university_id") or 0])
        Wish = self.env["his.acad.wish"]
        wishes = Wish._his_clean(values["wishes"], MAX_WISHES)
        campus = values.get("campus") == "yes" and bool(self._his_acad_online_modules())
        online = Wish._his_clean(values.get("online_wishes"), MAX_ONLINE_WISHES, online=True) if campus else []
        flags = {flag for _c, _i, vals in (*wishes, *online) for flag in LANG_FLAGS[vals["language"]]}
        campus_vals = dict.fromkeys(CAMPUS_FIELDS.values(), False)
        tools = self.env["his.acad.digital.tool"]
        if campus:
            campus_vals = {
                field: values[key].strip()[:2000] if key in CAMPUS_TEXTS else values[key]
                for key, field in CAMPUS_FIELDS.items()
            }
            tools = self._his_acad_active("his.acad.digital.tool", values["tool_ids"])
        app.write(
            {
                "his_acad_faculty_id": values["faculty_id"],
                "his_acad_specialty_id": specialty[:1].id,
                "his_acad_grade": values["grade"],
                "his_acad_degree": values["degree"],
                "his_acad_weekly_hours": values["hours"],
                "his_acad_wish_ids": [(5, 0, 0), *wishes, *online],
                "his_acad_wishes_text": (values.get("wishes_text") or "").strip()[:2000] or False,
                "his_acad_daypart_ids": [(6, 0, dayparts.ids)],
                "his_acad_days_unknown": bool(values.get("days_unknown")),
                "his_acad_teach_ar": "ar" in flags,
                "his_acad_teach_fr": "fr" in flags,
                "his_acad_teach_en": "en" in flags,
                "his_acad_name_ar": values["name_ar"].strip()[:128],
                "his_acad_university_id": university[:1].id,
                "his_acad_university_other": False
                if university
                else (values.get("university_other") or "").strip()[:256],
                "his_acad_specialization": values["specialization"].strip()[:256],
                "his_acad_years_teaching": values["years_teaching"],
                "his_acad_campus": values.get("campus") or False,
                **campus_vals,
                "his_acad_tool_ids": [(6, 0, tools.ids)],
                "his_pool_consent": True,
                "his_acad_form_on": fields.Datetime.now(),
                "his_acad_state": "in_pool",
                "partner_phone": values["phone"].strip()[:40],
            }
        )
        app._his_link_person()
        # /jobs ne prouve pas l'adresse (pas de lien personnel) : pas de fusion automatique.
        if not self.env.context.get("his_acad_unverified_email"):
            app._his_acad_merge_duplicates()
        app._his_acad_log("Form received")
        return []

    def _his_acad_merge_duplicates(self):
        """R4-8: the same person (linked or suggested) or the same e-mail already in the academic
        track is archived towards this application, with a trace."""
        self.ensure_one()
        email = tools.email_normalize(self.email_from or "")
        # La personne LIEE seulement : une suggestion attend encore un humain (R4-8).
        person = self.his_staff_person_id
        # Seules les candidatures encore au formulaire : une candidature retenue reste en course.
        domain = [("his_is_academic", "=", True), ("id", "!=", self.id), ("his_acad_state", "in", FORM_STATES)]
        others = self.search(domain).filtered(
            lambda a: (
                (email and tools.email_normalize(a.email_from or "") == email)
                or (person and a.his_staff_person_id == person)
            )
        )
        for other in others:
            other._his_acad_log("Merged", reason=_("Merged into %s", self.display_name))
        others.write({"active": False})

    # --- 1.4 Preselection sur un besoin ---------------------------------------------------

    def _his_acad_need(self):
        need = self.env["his.acad.need"].browse(self.env.context.get("his_acad_need_id") or 0).exists()
        if not need:
            raise UserError(_("Open the CV pool from a teaching need to shortlist."))
        return need

    def action_his_acad_shortlist(self):
        check_group(self.env, "hr")
        need = self._his_acad_need()
        if need.state not in ("submitted", "refused"):
            raise UserError(_("Shortlist on a submitted need, or on a refused list."))
        if self.filtered(lambda a: a.his_acad_state not in ("in_pool", "not_validated")):
            raise UserError(_("Only applicants in the CV pool can be shortlisted."))
        for app in self.sudo():
            app.write({"his_acad_state": "shortlisted", "his_acad_need_id": need.id})
            app._his_acad_log("Shortlisted", reason=need.name)
        need.sudo().applicant_ids = [(4, app.id) for app in self]
        return True

    def action_his_acad_unshortlist(self):
        check_group(self.env, "hr")
        need = self._his_acad_need()
        if need.state not in ("submitted", "refused"):
            raise UserError(_("The list can change only before it is proposed, or after a refusal."))
        if self.sudo().filtered(lambda a: a.his_acad_state != "shortlisted" or a.his_acad_need_id != need):
            raise UserError(_("Only an applicant shortlisted on this need can be removed from its list."))
        self.sudo()._his_acad_back_to_pool(need)
        return True

    def _his_acad_back_to_pool(self, need):
        for app in self:
            app.write({"his_acad_state": "in_pool", "his_acad_need_id": False})
            app._his_acad_log("Back to the CV pool", reason=need.name)
        need.sudo().applicant_ids = [(3, app.id) for app in self]

    # --- 1.5 Entretien : reservation par les Affaires professorales --------------------

    def _his_acad_validated_needs(self):
        return self.sudo().his_acad_need_id.filtered(lambda n: n.state == "validated")

    def action_his_acad_open_booking(self):
        self.ensure_one()
        check_group(self.env, "hr")
        return {
            "type": "ir.actions.act_window",
            "name": _("Schedule the Interview"),
            "res_model": "his.acad.book.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_applicant_id": self.id},
        }

    def _his_interview_partners(self, slot):
        partners = super()._his_interview_partners(slot)
        if self.his_is_academic:
            partners |= self._his_acad_validated_needs().requester_id.partner_id
        return partners

    def _his_on_booked(self, slot):
        if not self.his_is_academic:
            return super()._his_on_booked(slot)
        self.his_acad_state = "interview_scheduled"
        self._his_send_interview_confirmation(slot)
        user = self.env.user
        survey = self.env.ref("his_hr_academic.survey_acad_interview").sudo()
        answer = survey._create_answer(user=user, check_attempts=False, lang_id=his_lang_id(self.env, user.lang))
        answer.applicant_id = self
        self.his_acad_grid_input_id = answer
        name, when = self.partner_name, slot.start.date()
        link = answer.get_base_url() + answer.get_start_url()
        self._his_task(
            user,
            lambda env: env._("Fill the interview grid of %s", name),
            when,
            note=Markup("<a href='%s'>%s</a>") % (link, user._his_lang_env()._("Open the interview grid")),
        )
        for head in self._his_acad_validated_needs().requester_id:
            self._his_task(head, lambda env: env._("Interview of %s: decide with Faculty Affairs", name), when)
        self._his_acad_log("Interview scheduled")

    def action_his_acad_open_grid(self):
        self.ensure_one()
        self._his_acad_check_decider()
        answer = self.sudo().his_acad_grid_input_id
        if not answer:
            raise UserError(_("No interview grid yet: schedule the interview first."))
        # Grille commune : le portail refuse une reponse liee a un autre partenaire.
        if answer.state != "done":
            answer.partner_id = self.env.user.partner_id
        return {"type": "ir.actions.act_url", "target": "new", "url": answer.get_start_url()}

    # --- 1.6 Decision apres la grille commune -------------------------------------------

    def _his_acad_check_decider(self):
        user = self.env.user
        if not (self.env.su or any(user.has_group(f"his_hr_academic.group_acad_{k}") for k in ("hr", "pedagogy"))):
            raise AccessError(_("This step is not yours to take."))
        if self.sudo().filtered(lambda a: not a.his_is_academic):
            raise AccessError(_("This step is not yours to take."))

    def _his_reason_check(self, method):
        """The reason dialog: programme heads decide on applicants they may only read."""
        self._his_acad_check_decider()

    def _his_acad_grid_score(self):
        questions = [self.env.ref(f"his_hr_academic.survey_acad_interview_q_{k}").id for k in GRID_SCORES]
        lines = self.his_acad_grid_input_id.user_input_line_ids.filtered(lambda line: line.question_id.id in questions)
        return round(sum(lines.mapped("value_numerical_box")))

    def _his_acad_decide(self, decision, reason):
        self._his_acad_check_decider()
        for app in self.sudo():
            if app.his_acad_state != "interview_scheduled":
                raise UserError(_("The decision comes after the interview."))
            scored = app.his_acad_grid_input_id.user_input_line_ids.question_id.mapped("id")
            score_ids = [self.env.ref(f"his_hr_academic.survey_acad_interview_q_{k}").id for k in GRID_SCORES]
            if app.his_acad_grid_input_id.state != "done" or not set(score_ids) <= set(scored):
                raise UserError(_("Fill the interview grid before deciding."))
            app._his_acad_log("Interview decision", decision=decision, reason=reason)
            app.write(
                {
                    "his_acad_score": app._his_acad_grid_score(),
                    "his_acad_state": "validated" if decision == "approved" else "not_validated",
                }
            )
            app.activity_ids.action_feedback()
            if decision == "rejected":
                self.env.ref("his_hr_academic.mail_template_acad_refused").sudo().with_context(
                    lang=his_lang(self.env), his_reason=reason
                ).send_mail(app.id)
        return True

    def action_his_acad_validate(self, reason=False):
        return self._his_acad_decide("approved", reason)

    def action_his_acad_reject(self, reason=False):
        return self._his_acad_decide("rejected", reason)

    def action_his_acad_open_reject(self):
        return self._his_open_reason("action_his_acad_reject", _("Not Validated"))

    # --- Identite : la meme personne, jamais une seconde fiche ----------------------------

    def _his_acad_check_identity(self):
        check_group(self.env, "hr")
        if self.sudo().filtered(lambda a: not a.his_is_academic):
            raise AccessError(_("This step is not yours to take."))

    def action_his_acad_use_suggested_person(self):
        self._his_acad_check_identity()
        for app in self.sudo().filtered("his_staff_suggested_person_id"):
            app.write(
                {"his_staff_person_id": app.his_staff_suggested_person_id.id, "his_staff_suggested_person_id": False}
            )
            app._his_acad_log("Person confirmed", reason=app.his_staff_person_id.display_name)

    def action_his_acad_new_person(self):
        """The suggestion is a namesake: a new person record."""
        self._his_acad_check_identity()
        for app in self.sudo().filtered("his_staff_suggested_person_id"):
            app.write({"his_confirmed_new": True, "his_staff_suggested_person_id": False})
            app._his_link_person()
            app._his_acad_log("New person confirmed", reason=app.his_staff_person_id.display_name)

    # --- 1.7 Fiche technique ---------------------------------------------------------------

    def action_his_acad_prepare_sheet(self):
        self.ensure_one()
        check_sheet_actor(self.env)
        app = self.sudo()
        if app.his_acad_state != "validated" or not app.his_acad_need_id:
            raise UserError(_("Prepare the teaching sheet of a validated applicant."))
        app.his_acad_need_id._his_check_sheet_need()
        Sheet = self.env["his.acad.sheet"].sudo()
        sheet = Sheet.search([("applicant_id", "=", app.id), ("state", "in", ("draft", "priced"))], limit=1)
        if not sheet:
            need = app.his_acad_need_id
            modules = (need.module_ids & app.his_acad_wish_ids.module_id) or need.module_ids
            sheet = Sheet.create(
                {
                    "applicant_id": app.id,
                    "need_id": need.id,
                    "person_id": app.his_staff_person_id.id,
                    "semester_id": need.semester_id.id,
                    "line_ids": [
                        (
                            0,
                            0,
                            {
                                "module_id": module.id,
                                "hours_lecture": module.hours_lecture,
                                "hours_td": module.hours_td,
                                "hours_tp": module.hours_tp,
                                "weeks": module.weeks,
                            },
                        )
                        for module in modules
                    ],
                }
            )
            self.env["his.acad.step"]._his_log(sheet, "Sheet prepared")
        return {
            "type": "ir.actions.act_window",
            "res_model": "his.acad.sheet",
            "res_id": sheet.id,
            "view_mode": "form",
        }
