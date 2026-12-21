from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.titles import his_title
from odoo.exceptions import AccessError, UserError, ValidationError

from .his_hr_doc_mixin import fsi, ltr

GROUP_ADMIN = "his_hr_dossier.group_hr_admin"
GROUP_MANAGER = "his_hr_dossier.group_hr_team_manager"
GROUP_DIRECTOR = "his_hr_dossier.group_hr_director"
GROUP_HEAD = "his_hr_dossier.group_hr_head"
MISSION_TYPE = "his_hr_documents.leave_type_business_mission"
# Set by the buttons only.
FLAG_FIELDS = {"state", "requested_by_id", "job_id", "his_doc_ref", "document_id", "leave_id", "date_decided"}
# What the order says: frozen once sent to the decider (a later return is a new order).
FROZEN_FIELDS = {
    "employee_id",
    "destination",
    "purpose",
    "transport",
    "transport_note",
    "date_departure",
    "date_return",
}
TRANSPORTS = [
    ("company_vehicle", "Company Vehicle"),
    ("own_vehicle", "Own Vehicle"),
    ("public_transport", "Public Transport"),
    ("plane", "Plane"),
    ("other", "Other"),
]
# HR's form (D6) in Arabic.
TRANSPORTS_AR = {
    "company_vehicle": "سيارة المؤسسة",
    "own_vehicle": "سيارة شخصية",
    "public_transport": "النقل العمومي",
    "plane": "الطائرة",
}


class HisHrMission(models.Model):
    """P2 (spec 4, 9.7): an employee sent outside for work. Filed by the manager or HR Administration, decided by
    the Executive Director; approval numbers the order (D6), files it and puts a validated Business Mission time
    off over the dates."""

    _name = "his.hr.mission"
    _description = "Mission Order"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.hr.doc.mixin"]
    _order = "date_departure desc, id desc"

    employee_id = fields.Many2one("hr.employee", required=True, index=True, tracking=True)
    company_id = fields.Many2one(related="employee_id.company_id", store=True)
    department_id = fields.Many2one(related="employee_id.department_id", store=True)
    job_id = fields.Many2one("hr.job", string="Job", readonly=True, help="The employee's job on the approval day.")
    destination = fields.Char(required=True, tracking=True)
    purpose = fields.Text(required=True)
    transport = fields.Selection(TRANSPORTS, required=True, default="company_vehicle", tracking=True)
    transport_note = fields.Char(string="Transport Details")
    date_departure = fields.Datetime(string="Departure", required=True, tracking=True)
    date_return = fields.Datetime(string="Return", required=True, tracking=True)
    actual_return = fields.Datetime(string="Actual Return", copy=False)
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("waiting", "Waiting for the Executive Director"),
            ("approved", "Approved"),
            ("done", "Done"),
            ("refused", "Refused"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        readonly=True,
        tracking=True,
        index=True,
    )
    requested_by_id = fields.Many2one("res.users", default=lambda self: self.env.user, readonly=True)
    date_decided = fields.Date(string="Decided On", readonly=True, copy=False)
    refusal_reason = fields.Text(copy=False)
    cancel_reason = fields.Text(string="Cancellation Reason", copy=False)
    his_doc_ref = fields.Char(string="Reference", readonly=True, copy=False)
    document_id = fields.Many2one("his.hr.document", string="Order in the File", readonly=True, copy=False)
    leave_id = fields.Many2one("hr.leave", string="Mission Time Off", readonly=True, copy=False)
    his_can_decide = fields.Boolean(compute="_compute_his_can")
    his_can_done = fields.Boolean(compute="_compute_his_can")

    # D6 fields.
    his_doc_ref_ar = fields.Char(compute="_compute_his_doc_mission")
    his_doc_address_ar = fields.Char(compute="_compute_his_doc_mission")
    his_doc_destination = fields.Char(compute="_compute_his_doc_mission")
    his_doc_purpose = fields.Char(compute="_compute_his_doc_mission")
    his_doc_transport = fields.Char(compute="_compute_his_doc_mission")
    his_doc_departure = fields.Char(compute="_compute_his_doc_mission")
    his_doc_return = fields.Char(compute="_compute_his_doc_mission")
    his_doc_date = fields.Char(compute="_compute_his_doc_mission")

    _his_dates = models.Constraint("CHECK(date_return > date_departure)", "The return must be after the departure.")

    @api.depends("employee_id", "destination", "date_departure")
    def _compute_display_name(self):
        for mission in self:
            day = mission.date_departure and mission.date_departure.date()
            mission.display_name = his_title(
                mission, self.env._("Mission"), mission.employee_id, mission.destination, day
            )

    @api.depends_context("uid")
    @api.depends("state", "employee_id", "requested_by_id")
    def _compute_his_can(self):
        for mission in self:
            mission.his_can_decide = mission.state == "waiting" and not mission._his_decider_refusal()
            mission.his_can_done = mission.state == "approved" and (
                self.env.user == mission.sudo().employee_id.user_id or self.env.user.has_group(GROUP_ADMIN)
            )

    def _compute_his_doc_mission(self):
        for mission in self:
            sudo = mission.sudo()
            company = mission._his_doc_company().sudo()
            transport = TRANSPORTS_AR.get(sudo.transport, "")
            if sudo.transport_note:
                transport = f"{transport} ({fsi(sudo.transport_note)})" if transport else fsi(sudo.transport_note)
            mission.his_doc_ref_ar = ltr((sudo.his_doc_ref or "").removeprefix("N° "))
            mission.his_doc_address_ar = fsi(company.his_address_ar or company.his_doc_address)
            mission.his_doc_destination = fsi(sudo.destination)
            mission.his_doc_purpose = fsi(sudo.purpose)
            mission.his_doc_transport = transport
            mission.his_doc_departure = ltr(mission._his_doc_moment(sudo.date_departure))
            mission.his_doc_return = ltr(mission._his_doc_moment(sudo.date_return))
            mission.his_doc_date = ltr(self._his_doc_day(sudo.date_decided))

    def _his_doc_moment(self, value):
        local = self._his_doc_local(value)
        return local.strftime("%d/%m/%Y %H:%M") if local else ""

    def _his_doc_job(self, employee):
        # Frozen at approval: the order keeps the job it was given for.
        return self.sudo().job_id.with_context(lang=employee.env.lang).name or super()._his_doc_job(employee)

    # --- Who files, who decides -------------------------------------------------

    def _his_decider(self):
        """The Executive Director signs the order, the HR Manager when the Director is sent or filed it; nobody
        decides an order that sends them or that they filed. False when both are excluded."""
        self.ensure_one()
        mission = self.sudo()
        involved = mission.employee_id.user_id | mission.requested_by_id
        for role, group in (("director", GROUP_DIRECTOR), ("head", GROUP_HEAD)):
            if not any(user.has_group(group) for user in involved):
                return role
        return False

    def _his_no_decider(self):
        return _(
            "Nobody can decide this mission order: the Executive Director and the HR Manager are the employee or "
            "the person who filed it. Have someone else file it."
        )

    def _his_decider_refusal(self):
        self.ensure_one()
        if self.env.su:
            return False
        mission = self.sudo()
        if self.env.user in (mission.employee_id.user_id | mission.requested_by_id):
            return _("You cannot decide on a mission order you filed or that sends you.")
        decider = self._his_decider()
        if not decider:
            return self._his_no_decider()
        if not self.env.user.has_group(GROUP_HEAD if decider == "head" else GROUP_DIRECTOR):
            return _("This mission order is decided by the Executive Director (by the HR Manager for theirs).")
        return False

    def _his_check_decider(self):
        for mission in self:
            refusal = mission._his_decider_refusal()
            if refusal:
                raise AccessError(refusal)

    def _his_schedule(self, user, summary):
        self.activity_schedule(
            "mail.mail_activity_data_todo",
            user_id=user.id,
            date_deadline=fields.Date.context_today(self),
            summary=summary,
        )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            for key in FLAG_FIELDS:
                vals.pop(key, None)
            vals["requested_by_id"] = self.env.uid
        missions = super().create(vals_list)
        if not self.env.su:
            user = self.env.user
            for mission in missions.sudo():
                if user == mission.employee_id.user_id:
                    raise AccessError(_("A mission order is given by your manager or HR, not by yourself."))
                if not user.has_group(GROUP_ADMIN) and not user.has_group(GROUP_MANAGER):
                    raise AccessError(_("Only the employee's manager or HR Administration files a mission order."))
        return missions

    def write(self, vals):
        if not self.env.su:
            if FLAG_FIELDS & vals.keys():
                raise AccessError(_("Use the buttons."))
            if FROZEN_FIELDS & vals.keys() and self.filtered(lambda m: m.state != "draft"):
                raise UserError(_("A sent mission order cannot be changed: cancel it and make a new one."))
            user = self.env.user
            # The employee, whatever their role, writes only their actual return on their own order.
            own = self.filtered(lambda m: m.sudo().employee_id.user_id == user)
            if own and set(vals) - {"actual_return"}:
                raise AccessError(_("On your own mission order you only write your actual return."))
            if (self - own) and not user.has_group(GROUP_ADMIN) and not user.has_group(GROUP_MANAGER):
                # The Executive Director writes the reason of their decision.
                allowed = {"refusal_reason", "cancel_reason"} if user.has_group(GROUP_DIRECTOR) else set()
                if set(vals) - allowed:
                    raise AccessError(_("You can only write the reason of your decision."))
        return super().write(vals)

    # --- Buttons ------------------------------------------------------------------

    def action_his_submit(self):
        for mission in self:
            if mission.state != "draft":
                raise UserError(_("Only a draft mission order is sent for a decision."))
            if mission.sudo().requested_by_id != self.env.user and not self.env.user.has_group(GROUP_ADMIN):
                raise AccessError(_("Only the person who filed the mission order sends it."))
            if not mission._his_decider():
                raise UserError(mission._his_no_decider())
        for mission in self.sudo():
            mission.state = "waiting"
            company = mission.employee_id.company_id or self.env.company
            decider = company._his_hr_user(mission._his_decider())
            mission._his_schedule(
                decider, decider._his_lang_env()._("Mission order of %s: approve or refuse", mission.employee_id.name)
            )

    def action_his_approve(self):
        self._his_check_decider()
        if self.filtered(lambda m: m.state != "waiting"):
            raise UserError(_("Only a mission order waiting for a decision can be approved."))
        doc_type = self.env.ref("his_hr_documents.doc_type_mission_order")
        today = fields.Date.context_today(self)
        for mission in self.sudo():
            employee = mission.employee_id
            company = employee.company_id or self.env.company
            # The time off first: an overlap stops everything before a number is taken.
            leave = mission._his_mission_leave(mission.date_departure, mission.date_return)
            mission.write(
                {
                    "state": "approved",
                    "date_decided": today,
                    "job_id": employee.job_id.id,
                    "leave_id": leave.id,
                    "his_doc_ref": company.with_company(company)._his_doc_next_ref(today),
                }
            )
            mission.document_id = mission._his_doc_store(
                "his_hr_documents.report_mission_order", doc_type, mission._his_doc_name()
            )
            mission.activity_ids.unlink()
            hr_admin = company._his_hr_user("admin")
            mission._his_doc_notify(
                _("Mission order %s approved.", mission.his_doc_ref),
                employee.user_id.partner_id | mission.requested_by_id.partner_id | hr_admin.partner_id,
                mission.document_id,
            )
        return True

    def _his_doc_name(self):
        return "%s - %s - %s" % (
            self.env._("Mission order"),
            self.employee_id.name,
            (self.his_doc_ref or "").removeprefix("N° ").replace("/", "-"),
        )

    def _his_mission_leave(self, start, end):
        """A validated Business Mission time off over the mission days (spec 9.7); none when they hold no working
        time. An overlap with another time off or permit stops the approval and names it."""
        self.ensure_one()
        employee = self.employee_id.sudo()
        tz = self._his_doc_tz()
        Leave = self.env["hr.leave"].sudo().with_context(mail_create_nolog=True, tz=tz.zone)
        vals = {
            "employee_id": employee.id,
            "holiday_status_id": self.env.ref(MISSION_TYPE).id,
            "request_date_from": self._his_doc_local(start).date(),
            "request_date_to": self._his_doc_local(end).date(),
            "private_name": self.env._("Mission: %s", self.destination),
        }
        # The time off covers whole days: overlaps are looked for over them, not only the mission's hours.
        draft = Leave.new(vals)
        overlap = Leave.search(
            [
                ("employee_id", "=", employee.id),
                ("state", "not in", ("refuse", "cancel")),
                ("date_from", "<", max(end, draft.date_to or end)),
                ("date_to", ">", min(start, draft.date_from or start)),
                ("id", "!=", self.leave_id.id),
            ],
            limit=1,
        )
        if overlap:
            raise UserError(
                _(
                    "This mission overlaps %(leave)s (%(state)s): cancel or change it first.",
                    leave=overlap.display_name,
                    state=dict(overlap._fields["state"]._description_selection(self.env))[overlap.state],
                )
            )
        # After the overlap check, the only time off left to count is public holidays: they are no working time.
        if not employee._get_work_days_data_batch(start, end)[employee.id].get("hours"):
            return Leave.browse()
        leave = Leave.create(vals)
        leave.action_approve(check_state=False)
        return leave

    def action_his_refuse(self):
        self._his_check_decider()
        if self.filtered(lambda m: m.state != "waiting"):
            raise UserError(_("Only a mission order waiting for a decision can be refused."))
        if self.filtered(lambda m: not m.refusal_reason):
            raise UserError(_("Write the reason for the refusal first."))
        for mission in self.sudo():
            mission.write({"state": "refused", "date_decided": fields.Date.context_today(self)})
            mission.activity_ids.unlink()
            mission.message_post(
                body=_("Refused: %s", mission.refusal_reason),
                partner_ids=mission.requested_by_id.partner_id.ids,
                subtype_xmlid="mail.mt_note",
            )

    def action_his_cancel(self):
        """Before the decision: the person who filed it or HR. After approval: HR Administration or the decider,
        with a reason; the time off is cancelled, the order stays in the file, marked cancelled."""
        user = self.env.user
        for mission in self:
            sudo = mission.sudo()
            if mission.state in ("draft", "waiting"):
                if not self.env.su and user != sudo.requested_by_id and not user.has_group(GROUP_ADMIN):
                    raise AccessError(_("Only the person who filed the mission order, or HR, cancels it."))
            elif mission.state == "approved":
                if not self.env.su and not user.has_group(GROUP_ADMIN) and mission._his_decider_refusal():
                    raise AccessError(_("Only HR Administration or the person who decides cancels an approved order."))
                if not mission.cancel_reason:
                    raise UserError(_("Write the reason for the cancellation first."))
            else:
                raise UserError(_("This mission order is closed."))
        for mission in self.sudo():
            if mission.leave_id.state not in (False, "cancel", "refuse"):
                mission.leave_id._force_cancel(mission.cancel_reason, notify_responsibles=False)
            if mission.document_id:
                mission.document_id.file_name = "%s (%s).pdf" % (mission._his_doc_name(), self.env._("cancelled"))
            mission.state = "cancelled"
            mission.activity_ids.unlink()
            if mission.cancel_reason:
                mission.message_post(
                    body=_("Cancelled: %s", mission.cancel_reason),
                    partner_ids=(mission.employee_id.user_id.partner_id | mission.requested_by_id.partner_id).ids,
                    subtype_xmlid="mail.mt_note",
                )

    def action_his_done(self):
        """Back from the mission: the employee or HR confirms the actual return. Earlier: the time off is shortened;
        later: a new order (the signed one is never rewritten)."""
        for mission in self:
            if mission.state != "approved":
                raise UserError(_("Only an approved mission order is closed."))
            if not mission.his_can_done and not self.env.su:
                raise AccessError(_("The employee or HR Administration confirms the return."))
            actual = mission.actual_return or mission.date_return
            if actual > mission.date_return:
                raise ValidationError(
                    _("A return later than planned is a new mission order: the signed one is not changed.")
                )
            if actual <= mission.date_departure:
                raise ValidationError(_("The actual return must be after the departure."))
        for mission in self.sudo():
            actual = mission.actual_return or mission.date_return
            old = mission.leave_id
            if old and mission._his_doc_local(actual).date() < mission._his_doc_local(mission.date_return).date():
                old._force_cancel(self.env._("Back earlier from the mission."), notify_responsibles=False)
                mission.leave_id = mission._his_mission_leave(mission.date_departure, actual)
            mission.write({"state": "done", "actual_return": actual})
