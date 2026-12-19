from datetime import date, datetime, time, timedelta

import pytz
from dateutil.relativedelta import relativedelta
from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.titles import his_title
from odoo.exceptions import AccessError, UserError, ValidationError

from .his_hr_punch import his_tz

GROUP_HEAD = "his_hr_dossier.group_hr_head"
GROUP_DIRECTOR = "his_hr_dossier.group_hr_director"
GROUP_ATTENDANCE = "his_hr_dossier.group_hr_attendance"
GROUP_ADMIN = "his_hr_dossier.group_hr_admin"
# Poses par les boutons et le systeme seulement.
FLAG_FIELDS = {
    "state",
    "requested_by_id",
    "consent",
    "consent_paper",
    "to_regularise",
    "regularisation",
    "over_cap",
    "escalated",
    "his_recovers",
}
# Ce qui fait la demande : fige des qu'elle est envoyee (on en refait une).
FROZEN_FIELDS = {"employee_id", "date", "hours", "kind", "time_start", "counterpart", "recovery_date", "reason_id"}


class HisHrOvertimeRequest(models.Model):
    _name = "his.hr.overtime.request"
    _description = "Overtime Request"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date desc, id desc"

    employee_id = fields.Many2one("hr.employee", required=True, index=True, tracking=True)
    company_id = fields.Many2one(related="employee_id.company_id", store=True)
    department_id = fields.Many2one(related="employee_id.department_id", store=True)
    date = fields.Date(required=True, index=True, tracking=True)
    time_start = fields.Float(string="Start Time", required=True, default=8.0, tracking=True)
    planned_start = fields.Datetime(compute="_compute_planned_start", store=True)
    hours = fields.Float(string="Planned Hours", required=True, tracking=True)
    kind = fields.Selection(
        [("planned", "Planned in Advance"), ("emergency", "Emergency")],
        required=True,
        default="planned",
        help="Emergency: the manager's order for work that cannot wait; recorded before, during or after the work.",
    )
    reason_id = fields.Many2one("his.hr.overtime.reason", string="Reason", tracking=True)
    reason = fields.Text(string="Comment")
    counterpart = fields.Selection(
        [("pay", "Paid at Increased Rate"), ("recovery", "Recovery Time Off")],
        required=True,
        default="pay",
        tracking=True,
    )
    recovery_date = fields.Date(help="Optional: the day the hours will be recovered, if already known.")
    state = fields.Selection(
        [
            ("waiting", "Waiting for a Decision"),
            ("approved", "Approved"),
            ("refused", "Refused"),
            ("withdrawn", "Withdrawn"),
        ],
        readonly=True,
        tracking=True,
        index=True,
    )
    requested_by_id = fields.Many2one("res.users", default=lambda self: self.env.user, readonly=True)
    refusal_reason = fields.Text()
    to_regularise = fields.Boolean(string="To Regularise", readonly=True)
    regularisation = fields.Selection(
        [("regularised", "Regularised"), ("refused", "Refused (hours kept)")], readonly=True, tracking=True
    )
    escalated = fields.Boolean(readonly=True)
    over_cap = fields.Boolean(string="Over the Caps", readonly=True)
    consent = fields.Selection([("agreed", "Agreed"), ("declined", "Declined")], readonly=True, tracking=True)
    consent_paper = fields.Boolean(string="Agreement on Paper", readonly=True)
    his_recovers = fields.Boolean(string="Recovered as Time Off", compute="_compute_his_recovers", store=True)
    his_can_consent = fields.Boolean(string="Can Agree", compute="_compute_his_can_consent")
    his_can_withdraw = fields.Boolean(string="Can Withdraw", compute="_compute_his_can_consent")

    _his_hours_positive = models.Constraint("CHECK(hours > 0)", "Planned hours must be positive.")

    @api.depends("employee_id", "date")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = his_title(rec, self.env._("Overtime"), rec.employee_id, rec.date)

    @api.depends("date", "time_start", "employee_id")
    def _compute_planned_start(self):
        for rec in self:
            if not rec.date:
                rec.planned_start = False
                continue
            employee = rec.employee_id.sudo()
            tz = his_tz(employee.resource_calendar_id or employee.company_id.resource_calendar_id, employee)
            local = datetime.combine(rec.date, time()) + timedelta(hours=rec.time_start or 0.0)
            rec.planned_start = tz.localize(local).astimezone(pytz.utc).replace(tzinfo=None)

    @api.depends("counterpart", "consent")
    def _compute_his_recovers(self):
        for rec in self:
            rec.his_recovers = rec.counterpart == "recovery" and rec.consent == "agreed"

    @api.depends_context("uid")
    @api.depends("state", "counterpart", "consent", "employee_id")
    def _compute_his_can_consent(self):
        for request in self:
            try:
                request.with_env(self.env)._his_check_consent()
                request.his_can_consent = True
            except (UserError, AccessError):
                request.his_can_consent = False
            request.his_can_withdraw = request.state == "waiting" and request.requested_by_id == self.env.user

    @api.constrains("date", "kind", "time_start")
    def _check_his_dates(self):
        today = fields.Date.context_today(self)
        days = self.env["hr.leave"]._his_param("anomaly_response_days", 2)
        for request in self:
            if request.kind == "planned" and request.date < today:
                raise ValidationError(
                    _("Overtime planned in advance cannot be in the past: record it as an emergency.")
                )
            if request.kind == "emergency":
                notice = self.env["hr.leave"]._his_param("overtime_notice_hours", 24)
                # Un ordre du soir pour le lendemain matin : trop tard pour une demande, donc une urgence.
                if request.date > today and request.planned_start >= fields.Datetime.now() + timedelta(hours=notice):
                    raise ValidationError(
                        _(
                            "An emergency is recorded before, during or after the work, never far ahead: plan it instead."
                        )
                    )
                # shortcut: delai en jours calendaires (le delai de reponse est en jours ouvres) ; a aligner si la RH le demande.
                if request.date < today - timedelta(days=days):
                    raise ValidationError(
                        _("An emergency must be recorded within %(days)s days of the work.", days=days)
                    )

    @api.constrains("counterpart", "recovery_date", "date")
    def _check_his_recovery_date(self):
        for request in self:
            if request.counterpart == "recovery" and request.recovery_date:
                sunday = request.date + timedelta(days=6 - request.date.weekday())
                if request.recovery_date <= sunday:
                    raise ValidationError(
                        _("The recovery day must be after the week of the overtime (after %s).", sunday)
                    )

    # --- Plafonds (02a Δ2) ---------------------------------------------------

    def _his_week(self):
        monday = self.date - timedelta(days=self.date.weekday())
        return monday, monday + timedelta(days=6)

    def _his_requested_hours(self, first, last):
        """Heures demandees (en attente ou approuvees) par le salarie entre deux dates, celle-ci comprise."""
        others = (
            self.sudo()
            .search(
                [
                    ("employee_id", "=", self.employee_id.id),
                    ("date", ">=", first),
                    ("date", "<=", last),
                    ("state", "in", ("waiting", "approved")),
                    ("id", "!=", self.id),
                ]
            )
            .mapped("hours")
        )
        return sum(others) + self.hours

    def _his_scheduled_hours(self):
        expected, _window = (
            self.env["his.hr.time.anomaly"].sudo()._his_expected_intervals(self.employee_id.sudo(), self.date)
        )
        return sum((stop - start).total_seconds() for start, stop, _rec in expected or []) / 3600.0

    def _his_cap_messages(self):
        """Ce qui depasse les regles (reglages a valider) ; vide si tout va bien."""
        self.ensure_one()
        param = self.env["hr.leave"]._his_param
        messages = []
        notice = param("overtime_notice_hours", 24)
        if self.kind == "planned" and self.planned_start < fields.Datetime.now() + timedelta(hours=notice):
            messages.append(_("Overtime must be requested at least %(hours)s hours before it starts.", hours=notice))
        daily = param("overtime_daily_max_hours", 12)
        if self._his_scheduled_hours() + self._his_requested_hours(self.date, self.date) > daily + 1e-6:
            messages.append(_("A working day cannot exceed %(hours)s hours, overtime included.", hours=daily))
        weekly = param("overtime_weekly_max_hours", 8)
        if self._his_requested_hours(*self._his_week()) > weekly + 1e-6:
            messages.append(_("Overtime cannot exceed %(hours)s hours a week.", hours=weekly))
        monthly = param("overtime_monthly_max_hours", 0)
        first = date(self.date.year, self.date.month, 1)
        if monthly and self._his_requested_hours(first, first + relativedelta(months=1, days=-1)) > monthly + 1e-6:
            messages.append(_("Overtime cannot exceed %(hours)s hours a month.", hours=monthly))
        return messages

    # --- Qui decide (Δ4, Δ8) ---------------------------------------------------

    def _his_decider(self):
        """La Responsable RH, sauf quand elle a fait la demande ou qu'il s'agit
        d'elle ou de l'agent de pointage : alors la direction (nul ne decide pour soi)."""
        self.ensure_one()
        request = self.sudo()
        user = request.employee_id.user_id
        if request.requested_by_id.has_group(GROUP_HEAD) or (
            user and (user.has_group(GROUP_HEAD) or user.has_group(GROUP_ATTENDANCE))
        ):
            return "director"
        return "head"

    def _his_check_decider(self):
        if self.env.su:
            return
        for request in self:
            group = GROUP_DIRECTOR if request._his_decider() == "director" else GROUP_HEAD
            if not self.env.user.has_group(group) or request.sudo().requested_by_id == self.env.user:
                raise AccessError(_("This overtime is decided by another person."))
        self.sudo().employee_id.with_env(self.env)._his_check_time_decision()

    def _his_schedule(self, user, summary, deadline=None):
        self.activity_schedule(
            "mail.mail_activity_data_todo",
            user_id=user.id,
            date_deadline=deadline or fields.Date.context_today(self),
            summary=summary,
        )

    def _his_done(self, users=None):
        activities = self.sudo().activity_ids
        if users is not None:
            activities = activities.filtered(lambda a: a.user_id in users)
        activities.unlink()

    # --- Cycle de vie ----------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            for key in (
                "state",
                "consent",
                "consent_paper",
                "to_regularise",
                "regularisation",
                "escalated",
                "over_cap",
            ):
                vals.pop(key, None)
            vals["requested_by_id"] = self.env.uid
            if not vals.get("reason_id"):
                raise ValidationError(_("Choose the reason of the overtime from the list."))
        requests = super().create(vals_list)
        if not self.env.su and self.env.user in requests.sudo().employee_id.user_id:
            raise AccessError(_("You cannot request overtime for yourself: your manager does it."))
        for request in requests.sudo():
            messages = request._his_cap_messages()
            company = request.employee_id.company_id
            decider = company._his_hr_user(request._his_decider())
            lang = decider._his_lang_env()
            if request.kind == "planned":
                if messages:
                    raise ValidationError("\n".join(messages))
                request.state = "waiting"
                request._his_schedule(
                    decider,
                    lang._("Overtime of %s: approve or refuse", request.employee_id.name),
                    request.date,
                )
            else:
                request.write({"state": "approved", "to_regularise": True, "over_cap": bool(messages)})
                summary = lang._("Emergency overtime of %s: regularise or refuse", request.employee_id.name)
                if messages:
                    summary += " " + lang._("(over the caps)")
                request._his_schedule(decider, summary, request._his_next_working_day())
                request._his_notify_employee()
        requests.filtered(lambda r: r.state == "approved")._his_apply()
        return requests

    def write(self, vals):
        if not self.env.su:
            if FLAG_FIELDS & vals.keys():
                raise AccessError(_("Use the buttons."))
            is_decider = self.env.user.has_group(GROUP_HEAD) or self.env.user.has_group(GROUP_DIRECTOR)
            if "refusal_reason" in vals and not is_decider:
                raise AccessError(_("Only the person who decides writes the reason for a refusal."))
            # La direction ne lit les demandes que pour decider : elle n'y ecrit que le motif du refus.
            director_only = not self.env.user.has_group(GROUP_ADMIN) and self.env.user.has_group(GROUP_DIRECTOR)
            if director_only and set(vals) - {"refusal_reason"}:
                raise AccessError(_("The executive director only writes the reason for a refusal."))
            # Une demande envoyee ne se modifie plus : ce serait approuver apres
            # coup des heures (ou les siennes) sans controle.
            if FROZEN_FIELDS & vals.keys() and self.filtered("state"):
                raise AccessError(_("A decided request cannot be changed: make a new one."))
        res = super().write(vals)
        if {"date", "hours", "employee_id", "time_start"} & vals.keys():
            self.filtered(lambda r: r.state == "approved")._his_apply()
        return res

    def _his_apply(self):
        """Une demande approuvee (ou changee) : l'ecart de sa semaine se recalcule.
        Les heures ne s'approuvent qu'a la validation de la semaine (02b)."""
        Week = self.env["his.hr.overtime.week"]
        for request in self.sudo():
            Week._his_refresh_for(request.employee_id, request.date)

    def _his_next_working_day(self):
        """Le prochain jour travaille de la societe apres aujourd'hui (un vendredi : le lundi)."""
        day = fields.Date.context_today(self) + timedelta(days=1)
        calendar = self.sudo().employee_id.company_id.resource_calendar_id
        # shortcut: jours feries ignores, on regarde seulement les jours de la semaine de l'horaire.
        for _i in range(7):
            if not calendar or calendar._works_on_date(day):
                break
            day += timedelta(days=1)
        return day

    def _his_notify_employee(self):
        """Le salarie est prevenu ; s'il doit recuperer, il donne son accord
        (ou la responsable, sur papier, s'il n'a pas de compte)."""
        for request in self.sudo():
            employee = request.employee_id
            user = employee.user_id
            body = _(
                "Overtime on %(date)s from %(start)s, %(hours)s h, %(counterpart)s.",
                date=request.date,
                start="%02d:%02d" % divmod(round(request.time_start * 60), 60),
                hours=request.hours,
                counterpart=dict(request._fields["counterpart"]._description_selection(self.env))[request.counterpart],
            )
            request.message_post(body=body, partner_ids=user.partner_id.ids, subtype_xmlid="mail.mt_note")
            if request.counterpart != "recovery":
                continue
            if user:
                request._his_schedule(user, user._his_lang_env()._("Agree or decline the recovery time off"))
            else:
                manager = request._his_paper_recorder()
                request._his_schedule(
                    manager, manager._his_lang_env()._("Record %s's paper agreement to recover", employee.name)
                )

    def action_his_approve(self):
        self._his_check_decider()
        if self.filtered(lambda r: r.state != "waiting"):
            raise UserError(_("Only requests waiting for a decision can be approved."))
        self.sudo().write({"state": "approved"})
        self._his_done()
        self._his_notify_employee()
        self._his_apply()

    def action_his_refuse(self):
        self._his_check_decider()
        if self.filtered(lambda r: r.state != "waiting"):
            raise UserError(_("Only requests waiting for a decision can be refused."))
        if self.filtered(lambda r: not r.refusal_reason):
            raise UserError(_("Write the reason for the refusal first."))
        self.sudo().write({"state": "refused"})
        self._his_done()
        for request in self.sudo():
            request.message_post(
                body=_("Refused: %s", request.refusal_reason),
                partner_ids=request.requested_by_id.partner_id.ids,
                subtype_xmlid="mail.mt_note",
            )

    def action_his_withdraw(self):
        """La personne qui a fait la demande la retire tant que personne n'a decide."""
        for request in self.sudo():
            if request.requested_by_id != self.env.user and not self.env.su:
                raise AccessError(_("Only the person who made the request withdraws it."))
            if request.state != "waiting":
                raise UserError(_("Only requests waiting for a decision can be withdrawn."))
        self.sudo().write({"state": "withdrawn"})
        self._his_done()

    def _his_check_emergency(self):
        self._his_check_decider()
        if self.filtered(lambda r: not r.to_regularise):
            raise UserError(_("Only emergencies waiting for regularisation can be decided."))

    def action_his_regularise(self):
        self._his_check_emergency()
        self.sudo().write({"to_regularise": False, "regularisation": "regularised"})
        self._his_done(self.env.user)

    def action_his_refuse_emergency(self):
        """Les heures faites sur ordre restent dues (a confirmer par le juridique) :
        le refus vise la responsable qui a donne l'ordre."""
        self._his_check_emergency()
        self.sudo().write({"to_regularise": False, "regularisation": "refused"})
        self._his_done(self.env.user)
        for request in self.sudo():
            manager = request.requested_by_id
            request._his_schedule(
                manager,
                manager._his_lang_env()._(
                    "Emergency overtime of %s refused by HR: the hours stay due, review the rule",
                    request.employee_id.name,
                ),
            )

    # --- Accord du salarie (Δ6) ------------------------------------------------

    def _his_paper_recorder(self):
        """Qui saisit l'accord sur papier d'un salarie sans compte : son responsable,
        ou la personne qui a fait la demande si le responsable n'a pas de compte."""
        self.ensure_one()
        request = self.sudo()
        return request.employee_id.parent_id.user_id.filtered("active") or request.requested_by_id

    def _his_check_consent(self):
        for request in self.sudo():
            if request.state != "approved" or request.counterpart != "recovery" or request.consent:
                raise UserError(_("There is no recovery agreement to give on this request."))
            user = request.employee_id.user_id
            if self.env.su:
                continue
            if user:
                if user != self.env.user:
                    raise AccessError(_("Only the employee agrees to recover their overtime."))
            elif self.env.user != request._his_paper_recorder():
                raise AccessError(_("Only the employee's manager records a paper agreement."))

    def action_his_agree(self):
        self._his_check_consent()
        for request in self.sudo():
            request.write({"consent": "agreed", "consent_paper": not request.employee_id.user_id})
        self._his_done(self.env.user)

    def action_his_decline(self):
        self._his_check_consent()
        for request in self.sudo():
            request.write(
                {"consent": "declined", "consent_paper": not request.employee_id.user_id, "counterpart": "pay"}
            )
        self._his_done(self.env.user)

    # --- Escalade (Δ5) ----------------------------------------------------------

    @api.model
    def _cron_his_escalate(self):
        lead = self.env["hr.leave"]._his_param("overtime_decision_lead_hours", 4)
        for request in self.sudo().search(
            [
                ("state", "=", "waiting"),
                ("escalated", "=", False),
                ("planned_start", "<=", fields.Datetime.now() + timedelta(hours=lead)),
            ]
        ):
            request.escalated = True
            if request._his_decider() == "director":
                continue  # deja chez la direction
            director = request.employee_id.company_id._his_hr_user("director")
            request._his_schedule(
                director,
                director._his_lang_env()._(
                    "Overtime of %s starts soon and is still undecided", request.employee_id.name
                ),
            )
