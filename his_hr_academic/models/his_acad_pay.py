from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .his_acad_need import check_group
from .his_acad_sheet import PAY_GROUPS

RUN_STATES = [
    ("collecting", "Collecting"),
    ("computed", "Hours Computed"),
    ("gaps", "Gaps to Check"),
    ("correction", "Correction Requested"),
    ("justified", "Gaps Justified"),
    ("table", "Table Generated"),
    ("attached", "Pieces Attached"),
    ("sent_finance", "Sent to Finance"),
]
LINE_KINDS = [
    ("teaching", "Teaching"),
    ("annex01", "Annex 01 (content)"),
    ("annex02", "Annex 02 (in-class)"),
    ("mission", "Mission"),
    ("flat", "Flat Fee"),
]
KIND_BY_FAMILY = {"in_presence": "teaching", "flipped_content": "annex01", "flipped_inclass": "annex02"}
PAYMENT_STATES = [("not_started", "Not Started"), ("ongoing", "Ongoing"), ("paid", "Paid")]
# R6-6: a line is paid once its contract is signed.
PAYABLE_CONTRACT_STATES = ("signed", "copies", "notified", "handed")
PAY_LINE_GROUPS = PAY_GROUPS + ",his_hr_academic.group_acad_finance"
# Changes only through the buttons (sudo): never a run sent to Finance by a plain write (review 6.3 I1).
RUN_PROTECTED = {"state", "sent_on", "company_id", "semester_id"}
# Lines may still be collected until the table is generated (review 6.3 I3).
COLLECTABLE = ("collecting", "computed", "gaps", "correction", "justified")
GAP_ATTENDANCE = "Attendance missing"
GAP_PROGRESS = "Progress under 100 %"
GAP_ANNEX01 = "Annex 01 not completed"
GAP_STALE = "Attendance not in the last Registrar import"


class HisAcadPayRun(models.Model):
    """Process 03 (spec 8.3): the end-of-semester pay of the teachers, computed by Odoo from the
    signed contracts, the Registrar attendance and the FLP milestones (R6-6, R6-7)."""

    _name = "his.acad.pay.run"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.acad.steps.mixin"]
    _description = "Teacher Pay Run"
    _order = "id desc"

    name = fields.Char(compute="_compute_name", store=True)
    company_id = fields.Many2one("res.company", required=True, readonly=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    semester_id = fields.Many2one("his.academic.semester", string="Semester", required=True, readonly=True)
    state = fields.Selection(RUN_STATES, default="collecting", required=True, readonly=True, tracking=True)
    line_ids = fields.One2many("his.acad.pay.line", "run_id", string="Lines")
    total_amount = fields.Float(compute="_compute_total_amount", string="Total (DA)", groups=PAY_LINE_GROUPS)
    sent_on = fields.Date(string="Sent to Finance on", readonly=True)

    _one_run_per_semester = models.Constraint(
        "UNIQUE(company_id, semester_id)", "This semester already has its pay run."
    )

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any({"state", "sent_on"} & set(vals) for vals in vals_list):
            raise AccessError(_("A pay run moves only through its buttons."))
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and RUN_PROTECTED & set(vals):
            raise AccessError(_("A pay run moves only through its buttons."))
        return super().write(vals)

    @api.depends("semester_id")
    def _compute_name(self):
        for run in self:
            run.name = _("Pay %s", run.semester_id.display_name or "")

    @api.depends("line_ids.amount")
    def _compute_total_amount(self):
        for run in self:
            run.total_amount = sum(run.line_ids.mapped("amount"))

    def _his_log(self, step, decision="done", reason=False):
        return self.env["his.acad.step"]._his_log(self, step, decision=decision, reason=reason)

    def _his_check_state(self, *states):
        if self.filtered(lambda run: run.state not in states):
            raise UserError(_("This step does not apply to a pay run in this state."))

    # --- 6.1 / 7.1 : collecte et calcul ------------------------------------------------------

    def action_his_collect(self):
        """R6-6: one pay line per line of a signed contract of the semester (new ones added, lines
        of a contract cancelled since then removed)."""
        check_group(self.env, "hr")
        self._his_check_state(*COLLECTABLE)
        Line = self.env["his.acad.pay.line"].sudo()
        for run in self.sudo():
            sheet_lines = (
                self.env["his.acad.sheet.line"]
                .sudo()
                .search(
                    [
                        ("sheet_id.semester_id", "=", run.semester_id.id),
                        ("contract_id.state", "in", PAYABLE_CONTRACT_STATES),
                        ("contract_id.company_id", "=", run.company_id.id),
                    ]
                )
            )
            teaching = run.line_ids.filtered("sheet_line_id")
            (teaching - teaching.filtered(lambda p, sl=sheet_lines: p.sheet_line_id in sl)).unlink()
            Line.create(
                [
                    {
                        "run_id": run.id,
                        "sheet_line_id": sl.id,
                        "person_id": sl.sheet_id.person_id.id,
                        "employee_id": sl.contract_id.employee_id.id,
                        "contract_id": sl.contract_id.id,
                        "kind": KIND_BY_FAMILY[sl.rate_family],
                        "planned_hours": sl.planned_hours,
                        "hourly_rate": sl.hourly_rate,
                    }
                    for sl in sheet_lines - teaching.sheet_line_id
                ]
            )
            # R6-8: confirmed missions of the semester, amount refreshed at each collect.
            missions = (
                self.env["his.acad.mission"]
                .sudo()
                .search(
                    [
                        ("semester_id", "=", run.semester_id.id),
                        ("company_id", "=", run.company_id.id),
                        ("state", "=", "confirmed"),
                    ]
                )
            )
            mission_lines = run.line_ids.filtered("mission_id")
            (mission_lines - mission_lines.filtered(lambda p, m=missions: p.mission_id in m)).unlink()
            for mission in missions:
                line = mission_lines.filtered(lambda p, m=mission: p.mission_id == m)
                vals = {"amount": mission.amount, "hours_due": 0}
                if line:
                    line.write(vals)
                else:
                    Line.create(
                        {
                            "run_id": run.id,
                            "mission_id": mission.id,
                            "person_id": mission.person_id.id,
                            "kind": "mission",
                            **vals,
                        }
                    )
            run._his_log("Lines collected")

    def action_his_open_flat(self):
        return {
            "type": "ir.actions.act_window",
            "name": _("Add a Flat Fee"),
            "res_model": "his.acad.pay.flat.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_run_id": self.id},
        }

    def action_his_compute(self):
        """R6-6 rules on every line, then `computed` (no open gap), `justified` or `gaps`."""
        check_group(self.env, "hr")
        self._his_check_state("collecting", "computed", "gaps", "correction", "justified")
        for run in self.sudo():
            run.line_ids._his_compute()
            run._his_update_state()
            run._his_log("Hours computed")

    def _his_update_state(self):
        for run in self:
            gaps = run.line_ids.filtered("gap")
            if gaps.filtered(lambda p: p.gap_state == "returned"):
                run.state = "correction"
            elif gaps.filtered(lambda p: p.gap_state == "open"):
                run.state = "gaps"
            else:
                run.state = "justified" if gaps else "computed"


class HisAcadPayLine(models.Model):
    _name = "his.acad.pay.line"
    _description = "Teacher Pay Line"
    _order = "run_id, person_id, id"

    run_id = fields.Many2one("his.acad.pay.run", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="run_id.company_id", store=True)
    person_id = fields.Many2one("his.person", string="Teacher", required=True, readonly=True, index=True)
    employee_id = fields.Many2one("hr.employee", string="Employee", readonly=True)
    sheet_line_id = fields.Many2one("his.acad.sheet.line", string="Teaching Line", readonly=True, index=True)
    contract_id = fields.Many2one("his.acad.contract", string="Contract", readonly=True)
    mission_id = fields.Many2one("his.acad.mission", string="Mission", readonly=True, index=True)
    flat_kind = fields.Selection(
        [
            ("specialty_head", "Specialty Head (per year)"),
            ("module_lead", "Module Lead (per semester)"),
            ("other", "Other"),
        ],
        string="Flat Fee",
        readonly=True,
    )
    module_id = fields.Many2one(related="sheet_line_id.module_id")
    kind = fields.Selection(LINE_KINDS, required=True, readonly=True)
    planned_hours = fields.Float(readonly=True)
    progress = fields.Float(readonly=True, groups=PAY_LINE_GROUPS)
    absences = fields.Integer(readonly=True, groups=PAY_LINE_GROUPS)
    hours_due = fields.Float(readonly=True, groups=PAY_LINE_GROUPS)
    hours_deducted = fields.Float(readonly=True, groups=PAY_LINE_GROUPS)
    hourly_rate = fields.Float(string="DA per Hour", readonly=True, aggregator=None, groups=PAY_LINE_GROUPS)
    amount = fields.Float(string="Amount (DA)", readonly=True, groups=PAY_LINE_GROUPS)
    gap = fields.Boolean(readonly=True)
    gap_reason = fields.Char(readonly=True)
    gap_state = fields.Selection(
        [("open", "To Check"), ("justified", "Justified"), ("returned", "Returned for Correction")],
        readonly=True,
    )
    justification = fields.Text(readonly=True)
    # Les donnees sur lesquelles la justification porte : un changement la remet a verifier.
    justified_inputs = fields.Char(readonly=True, groups=PAY_LINE_GROUPS)
    payment_state = fields.Selection(PAYMENT_STATES, default="not_started", required=True, readonly=True)

    _his_reason_methods = ("action_his_justify", "action_his_return")

    def _his_reason_check(self, method):
        check_group(self.env, "hr")

    def _his_inputs(self):
        sl = self.sheet_line_id
        return f"{bool(sl.att_import_id)}|{sl.att_progress:g}|{sl.att_absences}|{sl.flp_done}"

    def _his_compute(self):
        # The newest Registrar import of each run: a row W3 no longer sends is stale (review 6.2 I2).
        newest = {
            run.id: max(
                run.line_ids.sheet_line_id.att_import_id.filtered("last_seen").mapped("last_seen"), default=None
            )
            for run in self.sudo().run_id
        }
        for line in self.sudo().filtered("sheet_line_id"):
            if line.gap_state in ("justified", "returned") and line.justified_inputs == line._his_inputs():
                continue  # same data: the decision on the gap stands
            company = line.run_id.company_id
            sl = line.sheet_line_id
            vals = {"progress": 0, "absences": 0, "hours_due": 0, "hours_deducted": 0, "gap_reason": False}
            if line.kind == "annex01":
                vals["amount"] = sl.planned_amount
                if not sl.flp_done:
                    vals["gap_reason"] = GAP_ANNEX01
            elif not sl.att_import_id or self._his_stale(sl.att_import_id, newest[line.run_id.id]):
                vals.update(hours_due=line.planned_hours, amount=line.planned_hours * line.hourly_rate)
                vals["gap_reason"] = GAP_ATTENDANCE if not sl.att_import_id else GAP_STALE
            else:
                progress, absences = sl.att_progress, sl.att_absences
                hours_due = line.planned_hours  # above 100 % is never paid as extra
                if progress < 1:
                    if company.his_acad_short_progress == "pro_rata":
                        hours_due = line.planned_hours * progress
                    else:
                        vals["gap_reason"] = GAP_PROGRESS
                deducted = absences * company.his_acad_absence_hours
                vals.update(
                    progress=progress,
                    absences=absences,
                    hours_due=hours_due,
                    hours_deducted=deducted,
                    amount=max(0.0, hours_due - deducted) * line.hourly_rate,
                )
            vals.update(
                gap=bool(vals["gap_reason"]),
                gap_state="open" if vals["gap_reason"] else False,
                justification=False,
                justified_inputs=False,
            )
            line.write(vals)

    @staticmethod
    def _his_stale(row, newest):
        return bool(row.last_seen and newest and row.last_seen < newest - timedelta(days=1))

    def action_his_justify(self, reason=None, amount=None):
        """A gap Faculty Affairs accept, with the reason (and, if they say so, another amount)."""
        check_group(self.env, "hr")
        self.check_access("read")  # record rules (company) before the sudo writes (review 6.3 I2)
        if not (reason or "").strip():
            raise UserError(_("Give the reason for this decision."))
        for line in self.sudo():
            if not line.gap or line.run_id.state not in ("gaps", "correction", "justified"):
                raise UserError(_("Only a gap of a pay run being checked is justified."))
            vals = {"gap_state": "justified", "justification": reason, "justified_inputs": line._his_inputs()}
            if amount is not None:
                vals["amount"] = amount
            line.write(vals)
            line.run_id._his_log("Gap justified", reason=f"{line.person_id.name}: {reason}")
        self.sudo().run_id._his_update_state()

    def action_his_return(self, reason=None):
        """An unjustified gap goes back to whoever enters the attendance (programme heads)."""
        check_group(self.env, "hr")
        self.check_access("read")
        if not (reason or "").strip():
            raise UserError(_("Give the reason for this decision."))
        heads = self.env.ref("his_hr_academic.group_acad_pedagogy").sudo().user_ids
        for line in self.sudo():
            if not line.gap or line.run_id.state not in ("gaps", "correction", "justified"):
                raise UserError(_("Only a gap of a pay run being checked is returned."))
            line.write({"gap_state": "returned", "justification": reason, "justified_inputs": line._his_inputs()})
            run = line.run_id
            run._his_log("Returned for correction", decision="rejected", reason=f"{line.person_id.name}: {reason}")
            for user in heads.filtered(lambda u, run=run: run.company_id in u.company_ids):
                run.activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=user.id,
                    summary=_("Pay: attendance to correct"),
                    note=f"{line.person_id.name} - {line.module_id.display_name or ''}: {reason}",
                )
        self.sudo().run_id._his_update_state()

    def action_his_open_justify(self):
        return self._his_open_reason("action_his_justify", _("Justify the Gap"))

    def action_his_open_return(self):
        return self._his_open_reason("action_his_return", _("Return for Correction"))

    def _his_open_reason(self, method, title):
        return {
            "type": "ir.actions.act_window",
            "name": title,
            "res_model": "his.acad.reason.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_res_model": self._name, "default_res_ids": self.ids, "default_method": method},
        }
