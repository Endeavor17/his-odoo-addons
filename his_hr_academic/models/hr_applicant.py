from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError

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
MAX_WISHES = 6
# Ecrits par les boutons (sudo) seulement, comme le deroule du personnel.
ACAD_PROTECTED = {"his_acad_state", "his_acad_form_on", "his_is_academic", "his_is_staff"}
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
    his_acad_wish_ids = fields.One2many("his.acad.wish", "applicant_id", string="Wished Modules")
    his_acad_wishes_text = fields.Text(string="Other Wishes", help="Wishes that match no module of the catalogue.")
    his_acad_daypart_ids = fields.Many2many("his.acad.daypart", string="Availability")
    his_acad_teach_ar = fields.Boolean(string="Teaches in Arabic")
    his_acad_teach_fr = fields.Boolean(string="Teaches in French")
    his_acad_teach_en = fields.Boolean(string="Teaches in English")
    his_acad_form_on = fields.Datetime(string="Form Received On", readonly=True, copy=False)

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

    def _his_acad_form_errors(self, values):
        errors = []
        faculty = self.env["his.faculty"].sudo().browse(values.get("faculty_id") or 0).exists()
        if not faculty:
            errors.append("faculty")
        modules = values.get("module_ids") or []
        found = self.env["his.academic.module"].sudo().browse(modules).exists()
        if not modules or len(modules) > MAX_WISHES or len(set(modules)) != len(modules) or len(found) != len(modules):
            errors.append("modules")
        if not self.env["his.acad.daypart"].sudo().browse(values.get("daypart_ids") or []).exists():
            errors.append("dayparts")
        if not any(values.get(k) for k in ("teach_ar", "teach_fr", "teach_en")):
            errors.append("languages")
        if not values.get("consent"):
            errors.append("consent")
        return errors

    def _his_acad_submit_form(self, values):
        """1.3: the application form, from the personal link or /jobs. Returns the error keys
        (empty = recorded). A re-submission before the shortlist replaces the answers."""
        self.ensure_one()
        app = self.sudo()
        if app.his_acad_state not in FORM_STATES:
            return ["state"]
        errors = self._his_acad_form_errors(values)
        if errors:
            return errors
        grades = dict(self._selection_his_acad_grade())
        specialty = self.env["his.academic.specialty"].sudo().browse(values.get("specialty_id") or 0).exists()
        app.write(
            {
                "his_acad_faculty_id": values["faculty_id"],
                "his_acad_specialty_id": specialty.id,
                "his_acad_grade": values.get("grade") if values.get("grade") in grades else False,
                "his_acad_wish_ids": [(5, 0, 0)]
                + [(0, 0, {"sequence": rank, "module_id": mid}) for rank, mid in enumerate(values["module_ids"], 1)],
                "his_acad_wishes_text": (values.get("wishes_text") or "").strip()[:2000] or False,
                "his_acad_daypart_ids": [(6, 0, values["daypart_ids"])],
                "his_acad_teach_ar": bool(values.get("teach_ar")),
                "his_acad_teach_fr": bool(values.get("teach_fr")),
                "his_acad_teach_en": bool(values.get("teach_en")),
                "his_pool_consent": True,
                "his_acad_form_on": fields.Datetime.now(),
                "his_acad_state": "in_pool",
                **({"partner_phone": values["phone"].strip()[:40]} if (values.get("phone") or "").strip() else {}),
            }
        )
        app._his_link_person()
        app._his_acad_merge_duplicates()
        app._his_acad_log("Form received")
        return []

    def _his_acad_merge_duplicates(self):
        """R4-8: the same person (linked or suggested) or the same e-mail already in the academic
        track is archived towards this application, with a trace."""
        self.ensure_one()
        email = tools.email_normalize(self.email_from or "")
        person = self.his_staff_person_id | self.his_staff_suggested_person_id
        # Seules les candidatures encore au formulaire : une candidature retenue reste en course.
        domain = [("his_is_academic", "=", True), ("id", "!=", self.id), ("his_acad_state", "in", FORM_STATES)]
        others = self.search(domain).filtered(
            lambda a: (
                (email and tools.email_normalize(a.email_from or "") == email)
                or (person and (a.his_staff_person_id | a.his_staff_suggested_person_id) & person)
            )
        )
        for other in others:
            other._his_acad_log("Merged", reason=_("Merged into %s", self.display_name))
        others.write({"active": False})
