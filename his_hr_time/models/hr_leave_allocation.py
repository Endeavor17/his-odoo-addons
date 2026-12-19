from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

GROUP_ADMIN = "his_hr_dossier.group_hr_admin"
GROUP_DIRECTOR = "his_hr_dossier.group_hr_director"


class HrLeaveType(models.Model):
    _inherit = "hr.leave.type"

    his_manager_only = fields.Boolean(
        string="Set by Manager or HR Only", help="The employee never requests it: the manager or HR sets the day."
    )


def _his_manager_only(env, records, type_id=None):
    """Vrai si l'un des enregistrements, ou le type vise, est un type pose par la responsable ou la RH."""
    types = records.sudo().holiday_status_id | env["hr.leave.type"].sudo().browse(type_id or [])
    return bool(types.filtered("his_manager_only"))


class HrLeave(models.Model):
    """Une recuperation ne se demande pas, ne se modifie pas et ne s'annule pas a la
    main : la responsable ou la RH la pose (assistant), la direction l'impose."""

    _inherit = "hr.leave"

    his_allocation_id = fields.Many2one("hr.leave.allocation", string="Recovery Credit", readonly=True, index=True)

    def _his_refuse_manual(self, type_id=None):
        if not self.env.su and _his_manager_only(self.env, self, type_id):
            raise AccessError(_("This time off is set by the manager or HR, not requested."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._his_refuse_manual(vals.get("holiday_status_id") or self.env.context.get("default_holiday_status_id"))
        leaves = super().create(vals_list)
        leaves._his_refuse_manual()
        return leaves

    def write(self, vals):
        self._his_refuse_manual(vals.get("holiday_status_id"))
        return super().write(vals)

    def unlink(self):
        self._his_refuse_manual()
        return super().unlink()

    def _action_user_cancel(self, reason=None):
        # L'annulation par le salarie passe en sudo dans le coeur : un jour impose par la direction reste.
        self._his_refuse_manual()
        return super()._action_user_cancel(reason)


# Poses par le systeme et les assistants seulement.
HIS_CREDIT_FIELDS = {
    "his_week_id",
    "his_origin",
    "his_plan_by",
    "his_reminded",
    "his_derogation",
    "his_paid_hours",
    "his_paid_date",
}


class HrLeaveAllocation(models.Model):
    """Un credit de recuperation (TO-BE 02c) : ne d'une semaine d'heures supplementaires
    validee, a planifier sous 15 jours, a prendre sous 30 jours ; au-dela, la direction
    decide (report, date imposee ou paiement)."""

    _inherit = "hr.leave.allocation"

    his_week_id = fields.Many2one("his.hr.overtime.week", string="Overtime Week", readonly=True, index=True)
    his_origin = fields.Selection(
        [("overtime", "Overtime"), ("rest_day", "Rest Day Worked")], string="Recovery Origin", readonly=True
    )
    his_plan_by = fields.Date(string="Plan By", readonly=True)
    his_reminded = fields.Boolean(string="Manager Reminded", readonly=True)
    his_derogation = fields.Selection(
        [("asked", "Asked"), ("postponed", "Postponed"), ("imposed", "Date Imposed"), ("paid", "Paid")],
        string="Derogation",
        readonly=True,
        tracking=True,
    )
    his_paid_hours = fields.Float(string="Paid Hours", readonly=True)
    his_paid_date = fields.Date(string="Paid On", readonly=True)
    his_leave_ids = fields.One2many("hr.leave", "his_allocation_id", string="Recovery Days")
    his_remaining_hours = fields.Float(string="Hours Left", compute="_compute_his_remaining_hours")

    # --- Un credit ne se cree ni ne se modifie a la main (sinon des heures payees sans la direction).

    def _his_refuse_manual(self, vals=None):
        if self.env.su:
            return
        vals = vals or {}
        if HIS_CREDIT_FIELDS & vals.keys() or _his_manager_only(self.env, self, vals.get("holiday_status_id")):
            raise AccessError(_("Recovery credits come from validated overtime weeks; they are not edited by hand."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._his_refuse_manual(
                {
                    **vals,
                    "holiday_status_id": vals.get("holiday_status_id")
                    or self.env.context.get("default_holiday_status_id"),
                }
            )
        recovery_credits = super().create(vals_list)
        recovery_credits._his_refuse_manual()
        return recovery_credits

    def write(self, vals):
        self._his_refuse_manual(vals)
        return super().write(vals)

    def unlink(self):
        self._his_refuse_manual()
        return super().unlink()

    def _his_check_recovery(self):
        if self.sudo().filtered(lambda c: not c.holiday_status_id.his_manager_only):
            raise UserError(_("This is not a recovery credit."))

    def _his_lock(self):
        """Une ecriture sur la ligne du credit : deux decisions en meme temps (pose et
        date imposee) ne prennent pas les memes heures, la seconde est rejouee apres la premiere."""
        self.env.cr.execute(
            "UPDATE hr_leave_allocation SET write_date = (now() at time zone 'UTC') WHERE id IN %s", [tuple(self.ids)]
        )

    def _his_check_paid_month(self, day):
        """Point d'accroche : la paie refuse un paiement date d'un mois verrouille."""

    @api.depends("number_of_hours_display", "his_paid_hours", "his_leave_ids.number_of_hours", "his_leave_ids.state")
    def _compute_his_remaining_hours(self):
        for credit in self:
            taken = sum(
                credit.sudo().his_leave_ids.filtered(lambda lv: lv.state == "validate").mapped("number_of_hours")
            )
            credit.his_remaining_hours = max(0.0, credit.number_of_hours_display - taken - credit.his_paid_hours)

    # --- Qui agit -------------------------------------------------------------

    def _his_manager(self):
        self.ensure_one()
        return self.sudo().employee_id.parent_id.user_id.filtered("active")

    def _his_check_planner(self):
        """La responsable du salarie ou l'administration RH ; jamais le salarie lui-meme."""
        self._his_check_recovery()
        if self.env.su:
            return
        user = self.env.user
        for credit in self.sudo():
            if credit.employee_id.user_id == user:
                raise AccessError(_("Your manager sets your recovery days."))
            if user != credit._his_manager() and not user.has_group(GROUP_ADMIN):
                raise AccessError(_("Only the employee's manager or HR plans this recovery."))

    def _his_schedule(self, user, summary):
        self.activity_schedule(
            "mail.mail_activity_data_todo",
            user_id=user.id,
            date_deadline=fields.Date.context_today(self),
            summary=summary,
        )

    # --- Absence ----------------------------------------------------------------

    def _his_create_leave(self, day, hours):
        """Une absence « Recuperation » validee ce jour-la, depuis la premiere heure de
        l'horaire, au plus les heures prevues ce jour et le solde."""
        self.ensure_one()
        self._his_check_recovery()
        self._his_lock()
        credit = self.sudo()
        if hours <= 0:
            raise UserError(_("Give the number of hours to recover."))
        if day > credit.date_to:
            raise UserError(
                _("The recovery must be taken by %s: ask the executive director for a derogation.", credit.date_to)
            )
        if hours > credit.his_remaining_hours + 0.005:
            raise UserError(_("Only %s hours are left to recover.", round(credit.his_remaining_hours, 2)))
        expected, _window = self.env["his.hr.time.anomaly"].sudo()._his_expected_intervals(credit.employee_id, day)
        intervals = list(expected or [])
        if not intervals:
            raise UserError(_("Nothing is scheduled on %s: choose a working day.", day))
        # Les heures se posent sur les tranches de l'horaire, pauses sautees (8 h + 5 h : jusqu'a 14 h).
        start_hour, end_hour, left = None, None, hours
        for start, stop, _rec in intervals:
            if start_hour is None:
                start_hour = start.hour + start.minute / 60.0
            span = (stop - start).total_seconds() / 3600.0
            end = start + timedelta(hours=min(left, span))
            end_hour = end.hour + end.minute / 60.0 or 24.0
            left -= min(left, span)
            if left <= 0.005:
                break
        leave = (
            self.env["hr.leave"]
            .sudo()
            .create(
                {
                    "employee_id": credit.employee_id.id,
                    "holiday_status_id": credit.holiday_status_id.id,
                    "request_date_from": day,
                    "request_date_to": day,
                    "request_unit_hours": True,
                    "request_hour_from": start_hour,
                    "request_hour_to": end_hour,
                    "his_allocation_id": credit.id,
                }
            )
        )
        # L'absence se compte sur l'horaire habituel : un jour d'horaire change (poste
        # echange) ne compterait pas les heures posees, et le solde serait faux.
        placed = hours - max(left, 0.0)
        if abs(leave.number_of_hours - placed) > 0.01:
            raise UserError(
                _(
                    "On %(day)s the time off would count %(counted)s h instead of %(placed)s h (the schedule"
                    " of that day differs from the usual one): choose another day.",
                    day=day,
                    counted=round(leave.number_of_hours, 2),
                    placed=round(placed, 2),
                )
            )
        return leave

    # --- Credits (crees a la validation d'une semaine) ----------------------------

    @api.model
    def _his_credit(self, week, origin, hours):
        param = self.env["hr.leave"]._his_param
        today = fields.Date.context_today(self)
        employee = week.employee_id
        credit = self.sudo().create(
            {
                "name": _("Recovery of the week of %s", week.week_start),
                "employee_id": employee.id,
                "holiday_status_id": self.env.ref("his_hr_time.leave_type_recovery").id,
                "number_of_days": hours / (employee._get_hours_per_day(today) or 8.0),
                "date_from": today,
                "date_to": today + timedelta(days=param("recovery_take_days", 30)),
                "his_plan_by": today + timedelta(days=param("recovery_plan_days", 15)),
                "his_week_id": week.id,
                "his_origin": origin,
            }
        )
        if credit.state != "validate":
            credit.action_approve()
        return credit

    # --- Passage quotidien (Δ3, Δ5) ----------------------------------------------

    @api.model
    def _cron_his_recovery(self):
        today = fields.Date.context_today(self)
        reminder = self.env["hr.leave"]._his_param("recovery_reminder_days", 7)
        rtype = self.env.ref("his_hr_time.leave_type_recovery")
        recovery_credits = (
            self.sudo()
            .search(
                [
                    ("holiday_status_id", "=", rtype.id),
                    ("state", "=", "validate"),
                    ("his_derogation", "in", (False, "postponed", "imposed")),
                ]
            )
            .filtered(lambda c: c.his_remaining_hours > 0.005)
        )
        for credit in recovery_credits:
            if credit.date_to and credit.date_to < today:
                credit._his_ask_derogation()
            elif (
                not credit.his_reminded
                and not credit.his_leave_ids
                and credit.date_from + timedelta(days=reminder) <= today
            ):
                user = credit._his_manager() or credit.employee_id.company_id._his_hr_user("admin")
                credit._his_schedule(
                    user,
                    user._his_lang_env()._(
                        "Fix the recovery days of %(name)s (%(hours)s h, by %(date)s)",
                        name=credit.employee_id.name,
                        hours=round(credit.his_remaining_hours, 2),
                        date=credit.his_plan_by,
                    ),
                )
                credit.his_reminded = True
        tomorrow = today + timedelta(days=1)
        for leave in (
            self.env["hr.leave"]
            .sudo()
            .search(
                [("holiday_status_id", "=", rtype.id), ("state", "=", "validate"), ("request_date_from", "=", tomorrow)]
            )
        ):
            user = leave.employee_id.user_id
            if user and not leave.activity_ids.filtered(lambda a, u=user: a.user_id == u):
                leave.activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=user.id,
                    date_deadline=tomorrow,
                    summary=user._his_lang_env()._("Recovery time off tomorrow"),
                )

    def _his_ask_derogation(self):
        for credit in self.sudo():
            credit.his_derogation = "asked"
            director = credit.employee_id.company_id._his_hr_user("director")
            credit._his_schedule(
                director,
                director._his_lang_env()._(
                    "Recovery of %(name)s cannot be taken in time (%(hours)s h): postpone, impose a date or pay",
                    name=credit.employee_id.name,
                    hours=round(credit.his_remaining_hours, 2),
                ),
            )

    def action_his_ask_derogation(self):
        self._his_check_planner()
        if self.filtered(lambda c: c.his_remaining_hours <= 0.005 or c.his_derogation == "asked"):
            raise UserError(_("There is nothing left to decide on this recovery."))
        self._his_ask_derogation()

    def action_his_plan(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "his.hr.recovery.plan",
            "view_mode": "form",
            "target": "new",
            "context": {"default_allocation_id": self.id, "default_hours": self.his_remaining_hours},
        }

    def action_his_decide(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "his.hr.recovery.derogation",
            "view_mode": "form",
            "target": "new",
            "context": {"default_allocation_id": self.id, "default_hours": self.his_remaining_hours},
        }


class HisHrOvertimeWeek(models.Model):
    _inherit = "his.hr.overtime.week"

    def _his_after_validate(self):
        res = super()._his_after_validate()
        Credit = self.env["hr.leave.allocation"]
        today = fields.Date.context_today(self)
        for week in self.sudo():
            credit = week.recovery_hours > 0.005 and Credit._his_credit(week, "overtime", week.recovery_hours)
            if week.rest_credit_hours > 0.005:
                Credit._his_credit(week, "rest_day", week.rest_credit_hours)
            if not credit:
                continue
            for request in week._his_requests().filtered(lambda r: r.his_recovers and r.recovery_date):
                if request.recovery_date >= today and credit.his_remaining_hours > 0.005:
                    try:
                        with self.env.cr.savepoint():
                            credit._his_create_leave(
                                request.recovery_date, min(request.hours, credit.his_remaining_hours)
                            )
                        continue
                    except UserError:
                        pass
                user = credit._his_manager() or credit.employee_id.company_id._his_hr_user("admin")
                credit._his_schedule(
                    user,
                    user._his_lang_env()._(
                        "The recovery date of %s could not be kept: fix another day", credit.employee_id.name
                    ),
                )
        return res
