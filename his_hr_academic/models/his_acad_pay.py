import base64
import io
from datetime import timedelta

import xlsxwriter
from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import AccessError, UserError

from .his_acad_need import check_group
from .his_acad_sheet import PAY_GROUPS
from .his_acad_writeback import PAYMENT_VALUES
from .his_person import own_persons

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
FLAT_KINDS = [
    ("domain_head", "Domain Head (per year)"),
    ("specialty_head", "Specialty Head (per year)"),
    ("module_lead", "Module Lead (per semester)"),
    ("other", "Other"),
]
# What a designation is for; it is paid once per semester (module) or academic year (the others).
FLAT_TARGETS = {
    "domain_head": "flat_faculty_id",
    "specialty_head": "flat_specialty_id",
    "module_lead": "flat_module_id",
}
KIND_BY_FAMILY = {"in_presence": "teaching", "flipped_content": "annex01", "flipped_inclass": "annex02"}
PAYMENT_STATES = [("not_started", "Not Started"), ("ongoing", "Ongoing"), ("paid", "Paid")]
# R6-6: a line is paid once its contract is signed.
PAYABLE_CONTRACT_STATES = ("signed", "copies", "notified", "handed")
# Spec 2026-12-17: a module dropped untaught, or replaced by a change offer, is not paid.
PAID_LINE_DOMAIN = ["|", ("drop_state", "=", False), "&", ("drop_state", "=", "dropped"), ("hours_taught", ">", 0)]
PAY_LINE_GROUPS = PAY_GROUPS + ",his_hr_academic.group_acad_finance"
# Changes only through the buttons (sudo): never a run sent to Finance by a plain write (review 6.3 I1).
RUN_FILES = {"table_pdf_id", "table_xlsx_id", "piece_ids"}
RUN_PROTECTED = {"state", "sent_on", "company_id", "semester_id"} | RUN_FILES
# Lines may still be collected until the table is generated (review 6.3 I3).
COLLECTABLE = ("collecting", "computed", "gaps", "correction", "justified")
# R6-4: once the table exists, the Registrar's numbers of its lines no longer move silently.
TABLE_DONE = ("table", "attached", "sent_finance")
PIECE_TYPES = (
    "his_hr_academic.doc_type_acad_id_card",
    "his_hr_academic.doc_type_acad_bank",
    "his_hr_academic.doc_type_acad_moustachir",
)
FLP_PAYMENT_COLUMN = {"annex01": "payment_a1", "annex02": "payment_a2"}


def _da(amount):
    # Narrow no-break space between thousands (a plain space let bidi reorder digit groups, R5-19).
    return f"{amount:,.2f}".replace(",", "\u202f")


GAP_ATTENDANCE, GAP_PROGRESS, GAP_ANNEX01, GAP_STALE = "attendance", "progress", "annex01", "stale"
# A key, translated on screen (a stored English sentence stayed English for every reader).
GAP_REASONS = [
    (GAP_ATTENDANCE, "Attendance missing"),
    (GAP_STALE, "Attendance not in the last Registrar import"),
    (GAP_PROGRESS, "Progress under 100 %"),
    (GAP_ANNEX01, "Annex 01 not completed"),
]


class HisAcadPayRun(models.Model):
    """Process 03 (spec 8.3): the end-of-semester pay of the teachers, computed by Odoo from the
    signed contracts, the Registrar attendance and the FLP milestones (R6-6, R6-7)."""

    _name = "his.acad.pay.run"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.acad.steps.mixin"]
    _description = "Teacher Pay Run"
    _order = "id desc"

    # Computed when read, in the reader's language (a stored name kept its creator's language).
    name = fields.Char(compute="_compute_name")
    company_id = fields.Many2one("res.company", required=True, readonly=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    semester_id = fields.Many2one("his.academic.semester", string="Semester", required=True, readonly=True)
    state = fields.Selection(RUN_STATES, default="collecting", required=True, readonly=True, tracking=True)
    line_ids = fields.One2many("his.acad.pay.line", "run_id", string="Lines")
    total_amount = fields.Float(compute="_compute_total_amount", string="Total (DA)", groups=PAY_LINE_GROUPS)
    sent_on = fields.Date(string="Sent to Finance on", readonly=True)
    table_pdf_id = fields.Many2one("ir.attachment", string="Pay Table (PDF)", readonly=True, copy=False)
    table_xlsx_id = fields.Many2one("ir.attachment", string="Pay Table (Excel)", readonly=True, copy=False)
    piece_ids = fields.Many2many("ir.attachment", string="Pieces for Finance", readonly=True, copy=False)
    total_label = fields.Char(compute="_compute_total_amount", groups=PAY_LINE_GROUPS)

    _one_run_per_semester = models.Constraint(
        "UNIQUE(company_id, semester_id)", "This semester already has its pay run."
    )

    @api.model_create_multi
    def create(self, vals_list):
        runs = super().create(vals_list)
        # On the result: a default_state of the context is not in the values.
        if not self.env.su and any(
            run.state != "collecting" or run.sent_on or any(run[f] for f in RUN_FILES) for run in runs.sudo()
        ):
            raise AccessError(_("A pay run moves only through its buttons."))
        return runs

    def write(self, vals):
        if not self.env.su and RUN_PROTECTED & set(vals):
            raise AccessError(_("A pay run moves only through its buttons."))
        return super().write(vals)

    @api.depends("semester_id")
    @api.depends_context("lang")
    def _compute_name(self):
        for run in self:
            run.name = _("Pay %s", run.semester_id.display_name or "")

    @api.depends("line_ids.amount")
    def _compute_total_amount(self):
        for run in self:
            run.total_amount = sum(run.line_ids.mapped("amount"))
            run.total_label = _da(run.total_amount)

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
                        *PAID_LINE_DOMAIN,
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

    # --- 6.2 / 7.2 / 8.1 : tableau, pieces, Finances ---------------------------------------

    def action_his_table(self):
        """R6-10: the pay table as PDF (template Faculty Affairs can replace) and Excel."""
        check_group(self.env, "hr")
        self._his_check_state("computed", "justified")
        # Never a table from a stale collect: late contracts, missions and rates come in first,
        # and a new gap stops the table (final review I1).
        self.action_his_collect()
        self.action_his_compute()
        ready = self.filtered(lambda run: run.state in ("computed", "justified"))
        for run in (self - ready).sudo():
            run.message_post(
                body=_("New lines or gaps since the last computation: check them, then generate the table.")
            )
        for run in ready.sudo():
            waiting = (
                self.env["his.acad.contract"]
                .sudo()
                .search(
                    [
                        ("semester_id", "=", run.semester_id.id),
                        ("company_id", "=", run.company_id.id),
                        ("state", "not in", (*PAYABLE_CONTRACT_STATES, "cancelled")),
                    ]
                )
            )
            if waiting:
                # A contract signed after the table is not in this run (final review I2): said now.
                run.message_post(
                    body=_(
                        "Not in this pay table, contract not signed yet: %s",
                        ", ".join(sorted(set(waiting.person_id.mapped("name")))),
                    )
                )
        # In sudo: Faculty Affairs have no read on persons; _his_check_print still checks the user.
        Report = self.env["ir.actions.report"].sudo().with_context(lang=his_lang(self.env, "fr_FR"))
        report = self.env.ref("his_hr_academic.report_acad_pay_table")
        Attachment = self.env["ir.attachment"].sudo()
        for run in ready:
            name = "pay_table_%s" % (run.semester_id.display_name or run.id)
            pdf, _filetype = Report._render_py3o(report, run.ids)
            files = [
                Attachment.create(
                    {
                        "name": f"{name}.{ext}",
                        "datas": base64.b64encode(data),
                        "res_model": run._name,
                        "res_id": run.id,
                        "mimetype": mimetype,
                    }
                )
                for data, ext, mimetype in (
                    (pdf, "pdf", "application/pdf"),
                    (
                        run.sudo()._his_xlsx(),
                        "xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    ),
                )
            ]
            run.sudo().write({"state": "table", "table_pdf_id": files[0].id, "table_xlsx_id": files[1].id})
            run._his_log("Pay table generated")

    def _his_xlsx(self):
        """One row per line, a total per teacher and a grand total (R6-10)."""
        self.ensure_one()
        out = io.BytesIO()
        # Names come from outside applications: never a formula or a link in Finance's Excel.
        book = xlsxwriter.Workbook(out, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
        sheet = book.add_worksheet("Pay")
        bold = book.add_format({"bold": True})
        money = book.add_format({"num_format": "#,##0.00"})
        heads = [
            "Teacher",
            "Matricule",
            "Grade",
            "Module / Mission",
            "Kind",
            "Hours Due",
            "Hours Deducted",
            "DA per Hour",
            "Amount (DA)",
        ]
        sheet.write_row(0, 0, heads, bold)
        ranks = dict(self.env["his.person"]._fields["rang_academique"]._description_selection(self.env))
        row = 1
        for person in self.line_ids.person_id.sorted("name"):
            lines = self.line_ids.filtered(lambda line, p=person: line.person_id == p)
            for line in lines:
                sheet.write_row(
                    row,
                    0,
                    [
                        person.name,
                        person.matricule_institutionnel or "",
                        ranks.get(person.rang_academique, ""),
                        line.subject_label,
                        line.kind_label,
                        line.hours_due,
                        line.hours_deducted,
                        line.hourly_rate,
                    ],
                )
                sheet.write_number(row, 8, line.amount, money)
                row += 1
            sheet.write(row, 0, _("Total %s", person.name), bold)
            sheet.write_number(row, 8, sum(lines.mapped("amount")), money)
            row += 1
        sheet.write(row, 0, _("Total"), bold)
        sheet.write_number(row, 8, self.total_amount, money)
        book.close()
        return out.getvalue()

    def action_his_attach(self):
        """R6-11: the ID card, the bank details and the Moustachir agreement signed by hand of every
        teacher on a Vacataire contract, copied onto the run so Finance can open them."""
        check_group(self.env, "hr")
        self._his_check_state("table")
        types = self.env["his.hr.document.type"].sudo().browse([self.env.ref(x).id for x in PIECE_TYPES])
        Attachment = self.env["ir.attachment"].sudo()
        for run in self.sudo():
            pieces, missing = [], []
            contracts = run.line_ids.contract_id.filtered(lambda c: c._his_vacataire_for_semester())
            for employee in contracts.employee_id:  # one file per teacher, whatever the contracts
                docs = employee.his_document_ids.filtered(
                    lambda d: d.state == "accepted" and d.type_id in types and d.file
                )
                if docs.type_id != types:
                    absent = (types - docs.type_id).with_env(self.env).mapped("name")
                    missing.append(f"{employee.person_id.name} ({', '.join(absent)})")
                    continue
                pieces += [
                    (f"{employee.person_id.name} - {d.type_id.name} - {d.file_name or 'piece'}", d.file) for d in docs
                ]
            if missing:
                raise UserError(_("Papers missing for Finance: %s", "; ".join(sorted(missing))))
            copies = Attachment.create(
                [{"name": name, "datas": data, "res_model": run._name, "res_id": run.id} for name, data in pieces]
            )
            run.write({"state": "attached", "piece_ids": [(6, 0, copies.ids)]})
            run._his_log("Pieces attached")

    def action_his_send_finance(self):
        """R6-12: dated, a to-do for every Finance user of the company."""
        check_group(self.env, "hr")
        self._his_check_state("attached")
        finance = self.env.ref("his_hr_academic.group_acad_finance").sudo().user_ids
        for run in self.sudo():
            run.write({"state": "sent_finance", "sent_on": fields.Date.context_today(run)})
            run._his_log("Sent to Finance")
            for user in finance.filtered(lambda u, run=run: run.company_id in u.company_ids):
                run.activity_schedule(
                    "mail.mail_activity_data_todo", user_id=user.id, summary=_("Teacher pay to settle: %s", run.name)
                )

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
    flat_kind = fields.Selection(FLAT_KINDS, string="Flat Fee", readonly=True)
    flat_faculty_id = fields.Many2one("his.faculty", string="Domain", readonly=True)
    flat_specialty_id = fields.Many2one("his.academic.specialty", string="Specialty", readonly=True)
    flat_module_id = fields.Many2one("his.academic.module", string="Module Led", readonly=True)
    flat_key = fields.Char(readonly=True, copy=False, help="Designation and period: a bonus is paid once.")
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
    gap_reason = fields.Selection(GAP_REASONS, readonly=True)
    gap_state = fields.Selection(
        [("open", "To Check"), ("justified", "Justified"), ("returned", "Returned for Correction")],
        readonly=True,
    )
    justification = fields.Text(readonly=True)
    # Les donnees sur lesquelles la justification porte : un changement la remet a verifier.
    justified_inputs = fields.Char(readonly=True, groups=PAY_LINE_GROUPS)
    payment_state = fields.Selection(PAYMENT_STATES, default="not_started", required=True, readonly=True)
    kind_label = fields.Char(compute="_compute_labels")
    subject_label = fields.Char(compute="_compute_labels")
    progress_label = fields.Char(compute="_compute_labels", groups=PAY_LINE_GROUPS)
    hours_label = fields.Char(compute="_compute_labels", groups=PAY_LINE_GROUPS)
    deducted_label = fields.Char(compute="_compute_labels", groups=PAY_LINE_GROUPS)
    rate_label = fields.Char(compute="_compute_labels", groups=PAY_LINE_GROUPS)
    amount_label = fields.Char(compute="_compute_labels", groups=PAY_LINE_GROUPS)

    def _compute_labels(self):
        kinds = dict(self._fields["kind"]._description_selection(self.env))
        flats = dict(self._fields["flat_kind"]._description_selection(self.env))
        for line in self:
            line.kind_label = kinds.get(line.kind, "")
            if line.mission_id:
                mission = line.sudo().mission_id  # Finance reads the line, not the missions
                missions = dict(mission._fields["kind"]._description_selection(self.env))
                subject = "%s x%s" % (missions.get(mission.kind, ""), mission.count)
            elif line.flat_kind:
                target = line[FLAT_TARGETS[line.flat_kind]] if line.flat_kind in FLAT_TARGETS else None
                subject = " – ".join(filter(None, [flats.get(line.flat_kind), target and target.display_name]))
            else:
                subject = " – ".join(filter(None, [line.module_id.code, line.module_id.name]))
            line.subject_label = subject
            line.progress_label = "%g %%" % round(line.progress * 100) if line.sheet_line_id else ""
            line.hours_label = "%g" % line.hours_due
            line.deducted_label = "%g" % line.hours_deducted
            line.rate_label = f"{line.hourly_rate:,.0f}".replace(",", "\u202f")
            line.amount_label = _da(line.amount)

    def action_his_payment(self, state):
        """R6-12: Finance records the payment of a line of a run sent to them; a line from the FLP
        sheet queues its payment status for the sheet (W1b: test copy, dry run on the live sheet)."""
        check_group(self.env, "finance")
        self.check_access("read")
        if state not in dict(PAYMENT_STATES):
            raise UserError(_("Unknown payment status."))
        for line in self.sudo():
            if line.run_id.state != "sent_finance":
                raise UserError(_("A payment is recorded once the pay run is sent to Finance."))
            if line.payment_state == state:
                continue
            line.payment_state = state
            line.run_id._his_log("Payment status changed", reason=f"{line.person_id.name}: {state}")
            column = FLP_PAYMENT_COLUMN.get(line.kind)
            key = line.sheet_line_id.flp_key
            if column and key:
                self.env["his.acad.writeback"]._his_queue(
                    key, column, PAYMENT_VALUES[[k for k, _l in PAYMENT_STATES].index(state)]
                )

    def action_his_remove_flat(self):
        """A flat fee entered by mistake goes, until the table is generated (review 6.4 I2)."""
        check_group(self.env, "hr")
        self.check_access("read")
        for line in self.sudo():
            if line.kind != "flat" or line.run_id.state not in COLLECTABLE:
                raise UserError(_("Only a flat fee of a pay run not yet tabled is removed."))
            line.run_id._his_log("Flat fee removed", reason=f"{line.person_id.name}: {line.amount:g} DA")
            line.unlink()

    def action_his_mark_ongoing(self):
        return self.action_his_payment("ongoing")

    def action_his_mark_paid(self):
        return self.action_his_payment("paid")

    _his_reason_methods = ("action_his_justify", "action_his_return")
    # One line per teaching line and per mission in a run: two collects at once never pay twice.
    _one_line_per_sheet_line = models.UniqueIndex("(run_id, sheet_line_id) WHERE sheet_line_id IS NOT NULL")
    _one_line_per_designation = models.UniqueIndex(
        "(flat_key) WHERE flat_key IS NOT NULL", "This designation is already paid for this period."
    )
    _one_line_per_mission = models.UniqueIndex("(run_id, mission_id) WHERE mission_id IS NOT NULL")

    def _his_reason_check(self, method):
        check_group(self.env, "hr")

    def _his_inputs(self):
        sl = self.sheet_line_id
        inputs = f"{bool(sl.att_import_id)}|{sl.att_progress:g}|{sl.att_absences}|{sl.flp_done}"
        # Only for a dropped line: the stored decisions on other lines stay valid.
        return f"{inputs}|{sl.drop_state}|{sl.hours_taught:g}" if sl.drop_state else inputs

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
            if sl.drop_state == "dropped":
                # The hours taught were measured at the drop, progress and absences included.
                vals.update(hours_due=sl.hours_taught, amount=sl.hours_taught * line.hourly_rate)
            elif line.kind == "annex01":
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
        if self.sudo().person_id & own_persons(self.env):
            raise UserError(_("You cannot justify a gap in your own pay: another Faculty Affairs officer does it."))
        for line in self.sudo():
            if not line.gap or line.run_id.state not in ("gaps", "correction", "justified"):
                raise UserError(_("Only a gap of a pay run being checked is justified."))
            vals = {"gap_state": "justified", "justification": reason, "justified_inputs": line._his_inputs()}
            shown = ""
            if amount is not None:
                ceiling = round(line.sheet_line_id.planned_amount, 2)
                if not 0 <= amount <= ceiling:
                    raise UserError(
                        _("The amount stays between 0 and the %(max)s DA of the contract.", max=_da(ceiling))
                    )
                vals["amount"] = amount
                shown = f" ({amount:.2f} DA)"
            line.write(vals)
            line.run_id._his_log("Gap justified", reason=f"{line.person_id.name}: {reason}{shown}")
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
        return {
            "type": "ir.actions.act_window",
            "name": _("Justify the Gap"),
            "res_model": "his.acad.pay.justify.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_line_ids": [(6, 0, self.ids)]},
        }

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
