from datetime import timedelta

from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.titles import his_title
from odoo.exceptions import AccessError, UserError

from .hr_attendance_overtime_line import HIS_PREAPPROVAL_TOLERANCE_HOURS

GROUP_HEAD = "his_hr_dossier.group_hr_head"
GROUP_DIRECTOR = "his_hr_dossier.group_hr_director"
GROUP_ATTENDANCE = "his_hr_dossier.group_hr_attendance"
# Semaines reprises par le passage quotidien : un import tardif, un passage manque.
HIS_CATCH_UP_WEEKS = 4


class HisHrOvertimeWeek(models.Model):
    """Les heures supplementaires d'une personne sur une semaine (lundi-dimanche,
    celle de la regle des 40 h) : rapprochees des demandes approuvees, l'ecart
    tranche par la responsable, puis la semaine validee par la Responsable RH
    (TO-BE 02b). La validation seule approuve les lignes d'heures."""

    _name = "his.hr.overtime.week"
    _description = "Overtime Week"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "week_start desc, id desc"

    employee_id = fields.Many2one("hr.employee", required=True, readonly=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(related="employee_id.company_id", store=True)
    department_id = fields.Many2one(related="employee_id.department_id", store=True)
    week_start = fields.Date(string="Week of", required=True, readonly=True, index=True)
    approved_hours = fields.Float(compute="_compute_hours", digits=(4, 2))
    worked_hours = fields.Float(compute="_compute_hours", digits=(4, 2))
    deviation_hours = fields.Float(
        compute="_compute_hours", digits=(4, 2), help="Overtime worked beyond the approved requests."
    )
    deviation_state = fields.Selection(
        [
            ("none", "No Deviation"),
            ("to_answer", "To Answer"),
            ("justified", "Justified"),
            ("rejected", "Rejected"),
            ("escalated", "Sent to HR"),
        ],
        default="none",
        required=True,
        readonly=True,
        tracking=True,
    )
    deviation_comment = fields.Text(string="Explanation")
    deviation_deadline = fields.Datetime(readonly=True)
    state = fields.Selection(
        [("open", "To Validate"), ("validated", "Validated")],
        default="open",
        required=True,
        readonly=True,
        tracking=True,
    )
    allowed_hours = fields.Float(readonly=True, digits=(4, 2))
    recovery_hours = fields.Float(string="Hours to Recover", readonly=True, digits=(4, 2))
    rest_credit_hours = fields.Float(string="Rest Days Worked (Credited)", readonly=True, digits=(4, 2))

    _his_unique = models.Constraint("UNIQUE(employee_id, week_start)", "One overtime week per person and week.")

    @api.depends("employee_id", "week_start")
    def _compute_display_name(self):
        for week in self:
            week.display_name = his_title(week, self.env._("Overtime Week"), week.employee_id, week.week_start)

    def _his_domain(self):
        self.ensure_one()
        return [
            ("employee_id", "=", self.employee_id.id),
            ("date", ">=", self.week_start),
            ("date", "<=", self.week_start + timedelta(days=6)),
        ]

    def _his_requests(self):
        return self.env["his.hr.overtime.request"].sudo().search([*self._his_domain(), ("state", "=", "approved")])

    def _his_lines(self):
        lines = self.env["hr.attendance.overtime.line"].sudo().search(self._his_domain())
        return lines.sorted(
            lambda line: (line.date, line.time_start or fields.Datetime.from_string("1970-01-01"), line.id)
        )

    def _compute_hours(self):
        for week in self:
            if not (week.employee_id and week.week_start):
                week.approved_hours = week.worked_hours = week.deviation_hours = 0.0
                continue
            week.approved_hours = sum(week._his_requests().mapped("hours"))
            week.worked_hours = sum(week._his_lines().mapped("duration"))
            excess = week.worked_hours - week.approved_hours
            week.deviation_hours = excess if excess > HIS_PREAPPROVAL_TOLERANCE_HOURS else 0.0

    # --- Qui decide ----------------------------------------------------------

    def _his_decider_role(self):
        """La Responsable RH ; la direction pour elle-meme et pour l'agent de pointage."""
        self.ensure_one()
        user = self.sudo().employee_id.user_id
        if user and (user.has_group(GROUP_HEAD) or user.has_group(GROUP_ATTENDANCE)):
            return "director"
        return "head"

    def _his_is_decider(self):
        self.ensure_one()
        group = GROUP_DIRECTOR if self._his_decider_role() == "director" else GROUP_HEAD
        return self.env.su or self.env.user.has_group(group)

    def _his_schedule(self, user, summary, deadline=None):
        self.activity_schedule(
            "mail.mail_activity_data_todo",
            user_id=user.id,
            date_deadline=deadline or fields.Date.context_today(self),
            summary=summary,
        )

    # --- Passages systeme -----------------------------------------------------

    @api.model
    def _cron_his_weeks(self, today=None):
        """Chaque jour : les semaines finies des quatre dernieres semaines, pour
        toute personne qui a des heures supplementaires ou une demande approuvee."""
        today = today or fields.Date.context_today(self)
        last_monday = today - timedelta(days=today.weekday() + 7)
        weeks = self.browse()
        for i in range(HIS_CATCH_UP_WEEKS):
            monday = last_monday - timedelta(weeks=i)
            domain = [("date", ">=", monday), ("date", "<=", monday + timedelta(days=6))]
            employees = (
                self.env["hr.attendance.overtime.line"].sudo().search(domain).employee_id
                | self.env["his.hr.overtime.request"].sudo().search([*domain, ("state", "=", "approved")]).employee_id
            )
            existing = self.sudo().search([("week_start", "=", monday), ("employee_id", "in", employees.ids)])
            new = employees - existing.employee_id
            weeks |= existing | self.sudo().create([{"employee_id": e.id, "week_start": monday} for e in new])
        # Plus anciennes : des heures encore a approuver sans semaine (correction tardive, mois rouvert).
        oldest = last_monday - timedelta(weeks=HIS_CATCH_UP_WEEKS - 1)
        pending = (
            self.env["hr.attendance.overtime.line"]
            .sudo()
            .search([("status", "=", "to_approve"), ("date", "<", oldest)])
        )
        for employee, monday in {
            (line.employee_id, line.date - timedelta(days=line.date.weekday())) for line in pending
        }:
            week = self.sudo().search([("employee_id", "=", employee.id), ("week_start", "=", monday)])
            weeks |= week or self.sudo().create({"employee_id": employee.id, "week_start": monday})
        weeks.filtered(lambda w: w.state == "open")._his_refresh_deviation()
        return weeks

    def _his_refresh_deviation(self):
        """Un ecart apparu part a la responsable (48 h) ; un ecart disparu (demande
        approuvee apres coup) se referme. Un ecart deja tranche le reste."""
        hours = self.env["hr.leave"]._his_param("overtime_deviation_hours", 48)
        for week in self.sudo():
            if week.deviation_hours and week.deviation_state == "none":
                manager = week.employee_id.parent_id.user_id.filtered("active")
                if manager and manager != week.employee_id.user_id:
                    week.write(
                        {
                            "deviation_state": "to_answer",
                            "deviation_deadline": fields.Datetime.now() + timedelta(hours=hours),
                        }
                    )
                    week._his_schedule(
                        manager,
                        manager._his_lang_env()._(
                            "%(name)s worked %(hours)s h of overtime nobody approved: justify or reject",
                            name=week.employee_id.name,
                            hours=round(week.deviation_hours, 2),
                        ),
                        fields.Date.context_today(self) + timedelta(days=2),
                    )
                else:
                    week._his_escalate()
            elif not week.deviation_hours and week.deviation_state in ("to_answer", "escalated"):
                week.deviation_state = "none"
                week.activity_ids.unlink()

    def _his_escalate(self):
        for week in self.sudo():
            week.deviation_state = "escalated"
            decider = week.employee_id.company_id._his_hr_user(week._his_decider_role())
            week._his_schedule(
                decider,
                decider._his_lang_env()._(
                    "Overtime of %s not approved in advance and unanswered: justify or reject", week.employee_id.name
                ),
            )

    @api.model
    def _cron_his_deviation_deadline(self):
        self.sudo().search(
            [("deviation_state", "=", "to_answer"), ("deviation_deadline", "<=", fields.Datetime.now())]
        )._his_escalate()

    @api.model
    def _cron_his_auto_validate(self):
        """Reglage « validation automatique » : les semaines finies sans ecart a trancher."""
        if not self.env["ir.config_parameter"].sudo().get_param("his_hr.overtime_auto_validate"):
            return self.browse()
        today = fields.Date.context_today(self)
        weeks = self.sudo().search(
            [
                ("state", "=", "open"),
                ("deviation_state", "in", ("none", "justified", "rejected")),
                ("week_start", "<=", today - timedelta(days=7)),
            ]
        )
        weeks._his_refresh_deviation()
        weeks = weeks.filtered(
            lambda w: w.deviation_state in ("none", "justified", "rejected") and not w._his_blocked()
        )
        weeks.action_his_validate()
        return weeks

    def _his_blocked(self):
        """Ce qui empeche de valider la semaine maintenant (anomalies non tranchees ;
        la paie ajoute les mois verrouilles) ; vide si rien."""
        self.ensure_one()
        anomalies = (
            self.env["his.hr.time.anomaly"]
            .sudo()
            .search_count(
                [
                    ("employee_id", "=", self.employee_id.id),
                    ("work_date", ">=", self.week_start),
                    ("work_date", "<=", self.week_start + timedelta(days=6)),
                    ("state", "in", ("open", "justified")),
                ]
            )
        )
        return _("Settle the attendance anomalies of the week first.") if anomalies else ""

    # --- Ecart (Δ2, Δ3) ---------------------------------------------------------

    def _his_check_deviation_actor(self):
        if self.env.su:
            return
        for week in self.sudo():
            user = self.env.user
            if week.employee_id.user_id == user:
                raise AccessError(_("You cannot decide on your own overtime: another person does it."))
            if week.deviation_state == "to_answer" and user == week.employee_id.parent_id.user_id:
                continue
            if week.deviation_state in ("to_answer", "escalated") and week.with_env(self.env)._his_is_decider():
                continue
            if week.deviation_state not in ("to_answer", "escalated"):
                raise UserError(_("There is no deviation to answer on this week."))
            raise AccessError(_("Only the employee's manager, then HR, answers this deviation."))

    def action_his_justify(self):
        self._his_check_deviation_actor()
        if self.filtered(lambda w: not (w.deviation_comment or "").strip()):
            raise UserError(_("Explain the overtime first."))
        self.sudo().write({"deviation_state": "justified"})
        self.sudo().activity_ids.unlink()

    def action_his_reject(self):
        self._his_check_deviation_actor()
        self.sudo().write({"deviation_state": "rejected"})
        self.sudo().activity_ids.unlink()

    def write(self, vals):
        if not self.env.su:
            if set(vals) - {"deviation_comment"}:
                raise AccessError(_("Use the buttons."))
            # L'explication tient avec la decision : elle ne se reecrit plus apres.
            if "deviation_comment" in vals and self.filtered(
                lambda w: w.state != "open" or w.deviation_state not in ("to_answer", "escalated")
            ):
                raise AccessError(_("The explanation is closed once the deviation is decided."))
        return super().write(vals)

    # --- Validation (Δ4) et contrepartie (Δ5-Δ7) ------------------------------

    def _his_check_pay_lock(self):
        """Point d'accroche : la paie refuse la validation d'une semaine d'un mois verrouille."""

    def action_his_validate(self):
        """Valide les semaines pretes ; celles dont un ecart attend la responsable (y
        compris un ecart apparu depuis le passage du lundi) restent ouvertes et sont
        signalees. Dans une selection, les semaines qu'une autre personne valide sont laissees."""
        weeks = self
        if not self.env.su:
            mine = weeks.filtered(lambda w: w._his_is_decider() and w.sudo().employee_id.user_id != self.env.user)
            if not mine or (len(weeks) == 1 and weeks != mine):
                raise AccessError(_("This overtime week is validated by another person."))
            weeks = mine
            weeks.sudo().employee_id.with_env(self.env)._his_check_time_decision()
        if weeks.filtered(lambda w: w.state != "open"):
            raise UserError(_("This week is already validated."))
        # Des heures arrivees depuis le passage du lundi : l'ecart se recalcule d'abord.
        weeks._his_refresh_deviation()
        waiting = weeks.filtered(lambda w: w.deviation_state in ("to_answer", "escalated"))
        weeks -= waiting
        for week in weeks:
            blocked = week._his_blocked()
            if blocked:
                raise UserError(_("%(reason)s (%(week)s)", reason=blocked, week=week.display_name))
        weeks._his_validate()
        if waiting or len(weeks) < len(self):
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "type": "warning",
                    "message": _(
                        "%(done)s week(s) validated; %(left)s left open (a deviation to answer, or decided by another person).",
                        done=len(weeks),
                        left=len(self) - len(weeks),
                    ),
                    "next": {"type": "ir.actions.client", "tag": "soft_reload"},
                },
            }
        return True

    def _his_validate(self):
        self._his_check_pay_lock()
        for week in self.sudo():
            excess = week.worked_hours - week.approved_hours
            if excess <= HIS_PREAPPROVAL_TOLERANCE_HOURS:
                # Les heures approuvees restent acquises meme si leurs pointages arrivent apres.
                allowed = max(week.worked_hours, week.approved_hours)
            else:
                allowed = week.approved_hours + (excess if week.deviation_state == "justified" else 0.0)
            covered = week._his_fill(allowed)
            normal = sum(hours for line, hours in covered.items() if line.amount_rate < 2)
            rest = sum(hours for line, hours in covered.items() if line.amount_rate >= 2)
            # Le repos d'un jour de repos travaille est deja credite (art. 36) : seules
            # les demandes des jours ouvres a recuperer prennent sur les heures a 150 %.
            to_recover = sum(r.hours for r in week._his_requests() if r.his_recovers and r._his_scheduled_hours())
            week.write(
                {
                    "state": "validated",
                    "allowed_hours": allowed,
                    "recovery_hours": min(to_recover, normal),
                    "rest_credit_hours": rest,
                }
            )
            week._his_apply_to_lines()
            week.activity_ids.unlink()
        self.sudo()._his_after_validate()

    def _his_after_validate(self):
        """Point d'accroche de la recuperation (TO-BE 02c)."""

    def _his_fill(self, allowed):
        """Les heures couvertes de chaque ligne, dans l'ordre des dates, jusqu'a `allowed`."""
        self.ensure_one()
        covered, remaining = {}, allowed
        for line in self._his_lines():
            hours = max(0.0, min(line.duration, remaining))
            remaining -= hours
            covered[line] = hours
        return covered

    def _his_apply_to_lines(self):
        """Pose la decision de la semaine sur ses lignes ; rejoue apres que le coeur
        les a recreees (une presence corrigee)."""
        for week in self.sudo().filtered(lambda w: w.state == "validated"):
            to_recover = week.recovery_hours
            for line, hours in week._his_fill(week.allowed_hours).items():
                line = line.with_context(his_overtime_recompute=False)
                if hours < 0.005:
                    vals = {"status": "refused", "his_recovered_hours": 0.0}
                else:
                    recovered = min(hours, to_recover) if line.amount_rate < 2 else 0.0
                    to_recover -= recovered
                    vals = {"status": "approved", "manual_duration": hours, "his_recovered_hours": recovered}
                changed = {k: v for k, v in vals.items() if line[k] != v}
                if changed:
                    line.write(changed)

    @api.model
    def _his_refresh_for(self, employee, day):
        """Une demande approuvee apres coup : l'ecart de sa semaine se recalcule."""
        monday = day - timedelta(days=day.weekday())
        self.sudo().search(
            [("employee_id", "=", employee.id), ("week_start", "=", monday), ("state", "=", "open")]
        )._his_refresh_deviation()
