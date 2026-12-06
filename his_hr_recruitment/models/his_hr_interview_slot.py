import logging
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)


class HisHrInterviewSlot(models.Model):
    """Un creneau d'entretien publie par la demandeuse ou le Recrutement ; le
    candidat le reserve par son lien personnel (p.1 Δ7). Modele propre, sur le
    meme principe que les creneaux de Campus+, sans en dependre."""

    _name = "his.hr.interview.slot"
    _description = "Interview Slot"
    _order = "start, id"

    job_id = fields.Many2one("hr.job", required=True, index=True, domain=[("his_staff", "=", True)])
    start = fields.Datetime(required=True, index=True)
    duration = fields.Float(default=1.0, required=True, help="In hours.")
    stop = fields.Datetime(compute="_compute_stop", store=True)
    interviewer_ids = fields.Many2many("res.users", string="Interviewers", default=lambda self: self.env.user)
    state = fields.Selection(
        [
            ("free", "Available"),
            ("booked", "Booked"),
            ("done", "Done"),
            ("no_show", "No-show"),
            ("cancelled", "Cancelled"),
        ],
        default="free",
        required=True,
        index=True,
        copy=False,
    )
    applicant_id = fields.Many2one("hr.applicant", readonly=True, copy=False, index="btree_not_null")
    calendar_event_id = fields.Many2one("calendar.event", readonly=True, copy=False)
    reminded = fields.Boolean(readonly=True, copy=False)
    reminder_emails = fields.Char(compute="_compute_reminder_emails")

    _job_start_uniq = models.Constraint("unique(job_id, start)", "This job already has a slot at that time.")

    @api.depends("start", "duration")
    def _compute_stop(self):
        for slot in self:
            slot.stop = slot.start and slot.start + timedelta(hours=slot.duration)

    def _compute_reminder_emails(self):
        for slot in self:
            emails = [slot.sudo().applicant_id.email_from, *slot.interviewer_ids.mapped("email")]
            slot.reminder_emails = ",".join(filter(None, emails))

    def _his_tz(self):
        return self.job_id.sudo().his_requester_id.tz or "Africa/Algiers"

    # --- Reservation par le candidat ------------------------------------------------

    def _his_book(self, applicant):
        """Verrou de la ligne : deux candidats sur le meme creneau, un seul
        gagne, l'autre recoit False (jamais une erreur sur la page)."""
        self.ensure_one()
        self.env.cr.execute("SELECT id FROM his_hr_interview_slot WHERE id = %s FOR UPDATE", [self.id])
        slot = self.sudo()
        slot.invalidate_recordset(["state", "applicant_id"])
        if slot.state != "free" or slot.start <= fields.Datetime.now() or slot.job_id != applicant.job_id:
            return False
        app = applicant.sudo()
        meeting = (
            self.env["calendar.event"]
            .sudo()
            .create(
                {
                    "name": _("Interview: %(name)s (%(job)s)", name=app.partner_name, job=slot.job_id.name),
                    "start": slot.start,
                    "stop": slot.stop,
                    "partner_ids": [(6, 0, slot.interviewer_ids.partner_id.ids)],
                    "applicant_id": app.id,
                    "user_id": (slot.interviewer_ids[:1] or self.env.user).id,
                }
            )
        )
        slot.write({"state": "booked", "applicant_id": app.id, "calendar_event_id": meeting.id})
        app.his_state = "interview"
        self.env.ref("his_hr_recruitment.mail_template_interview_confirmed").sudo().with_context(
            lang=his_lang(self.env, app.partner_id.lang)
        ).send_mail(slot.id)
        app._his_open_evaluations()
        return True

    def action_no_show(self):
        """Le candidat n'est pas venu : un nouveau creneau, par un nouveau lien."""
        for slot in self:
            if not (
                self.env.su
                or self.env.user.has_group("his_hr_dossier.group_hr_talent")
                or self.env.user in slot.interviewer_ids
            ):
                raise AccessError(_("Only Talent Acquisition or an interviewer records a no-show."))
            if slot.state != "booked":
                raise UserError(_("Only a booked slot can be a no-show."))
            slot = slot.sudo()
            slot.state = "no_show"
            slot.calendar_event_id.active = False
            app = slot.applicant_id
            # Les grilles de cet entretien n'ont plus d'objet : taches fermees,
            # reponses non remplies supprimees ; le nouveau creneau en ouvre d'autres.
            app._his_close(app._his_render_evaluate())
            (app.his_talent_input_id | app.his_manager_input_id).filtered(lambda i: i.state != "done").unlink()
            if app.his_state in ("interview", "evaluation"):
                app.his_state = "kept"
                app._his_send_link("his_hr_recruitment.mail_template_applicant_book")

    def write(self, vals):
        # Un creneau reserve ne bouge pas (glisser-deposer de l'agenda) : le
        # candidat et le rendez-vous garderaient l'ancienne heure.
        if (
            not self.env.su
            and {"start", "duration", "job_id"} & set(vals)
            and self.filtered(lambda s: s.state != "free")
        ):
            raise UserError(_("A booked slot does not move: record a no-show or cancel, then offer another time."))
        return super().write(vals)

    def action_cancel(self):
        self.filtered(lambda s: s.state == "free").write({"state": "cancelled"})

    @api.model
    def _cron_interview_reminders(self, now=None):
        """La veille : rappel au candidat et aux interviewers, une fois."""
        now = now or fields.Datetime.now()
        template = self.env.ref("his_hr_recruitment.mail_template_interview_reminder").sudo()
        slots = self.sudo().search(
            [
                ("state", "=", "booked"),
                ("reminded", "=", False),
                ("start", ">", now),
                ("start", "<=", now + timedelta(hours=24)),
            ]
        )
        for slot in slots:
            try:
                with self.env.cr.savepoint():
                    template.with_context(lang=his_lang(self.env)).send_mail(slot.id)
                    slot.reminded = True
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("Interview slot %s: reminder failed", slot.id)
