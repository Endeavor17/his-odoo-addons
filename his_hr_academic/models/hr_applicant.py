from odoo import _, api, fields, models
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
# Ecrits par les boutons (sudo) seulement, comme le deroule du personnel.
ACAD_PROTECTED = {"his_acad_state", "his_acad_form_on"}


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
        applicants = super().create(vals_list)
        for app in applicants.filtered("his_is_academic"):
            app.sudo()._his_acad_start()
        return applicants

    def write(self, vals):
        if not self.env.su and set(vals) & ACAD_PROTECTED:
            raise AccessError(_("This step changes through its buttons only."))
        return super().write(vals)

    def _inverse_partner_email(self):
        # Comme le personnel : le coeur renommerait le contact trouve par l'email.
        academic = self.filtered(lambda a: a.job_id.sudo().his_academic)
        return super(HrApplicant, self - academic)._inverse_partner_email()

    def get_formview_id(self, access_uid=None):
        if len(self) == 1 and self.sudo().his_is_academic:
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
