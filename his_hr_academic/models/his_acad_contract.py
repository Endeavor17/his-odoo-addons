import base64
import logging
from datetime import date, timedelta

from odoo import SUPERUSER_ID, _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import AccessError, UserError

from .his_acad_import import _faculty_affairs_user
from .his_acad_need import check_group
from .his_acad_sheet import BEFORE_PRINT, IN_PRESENCE, OPEN_STATES, RATE_FIELDS, SEASONS_AR
from .his_acad_writeback import CONTRACT_VALUES

_logger = logging.getLogger(__name__)

KINDS = [
    ("hr04", "Teaching Contract (HR-04)"),
    ("hr05", "Campus+ Contract (HR-05)"),
    ("hr06", "Amendment (HR-06)"),
]
# Spec 2026-12-17: the teacher's documents first, the contract printed for signing at the end.
STATES = [
    ("created", "File Created"),
    ("checked", "Information Checked"),
    ("sent", "Contract Sent"),
    ("documents", "Documents in Progress"),
    ("complete", "File Complete"),
    ("generated", "Contract Generated"),
    ("convened", "Convened"),
    ("signing", "Being Signed"),
    ("signed", "Signed"),
    ("copies", "Copies Distributed"),
    ("notified", "Teacher Notified"),
    ("handed", "Contract Handed Over"),
    ("cancelled", "Cancelled"),
]
# Changes only through the buttons (sudo).
CONTRACT_PROTECTED = {
    "state",
    "name",
    "person_id",
    "employee_id",
    "semester_id",
    "kind",
    "parent_id",
    "company_id",
    "date_signed",
    "sent_on",
    "last_reminder_on",
    "reminder_count",
    "batch_id",
    "pdf_id",
    "handed_on",
    "handover_ack_id",
}
# Ticked by Faculty Affairs once signed (2.11).
COPY_FIELDS = ("copy_ministry", "copy_teacher", "copy_file")
# The FLP contract column's values (exact dropdown text), and the contract's own name in Arabic.
KIND_VALUE = dict(zip(("hr04", "hr05", "hr06"), CONTRACT_VALUES, strict=True))


def his_acad_director(env, company):
    """The holder of the Academic Affairs director post of the company: the signatory."""
    role = env.ref("his_hr_academic.role_acad_director", raise_if_not_found=False)
    if not role:
        return env["hr.employee"]
    return (
        env["hr.employee"]
        .sudo()
        .search([("job_id.role_ids", "in", role.ids), ("company_id", "=", company.id)], order="id", limit=1)
    )


NO_DATE = "_ _/_ _/_ _ _ _"
REMINDER_DAYS = 3
MAX_REMINDERS = 5
# A contract is cancelled before it is signed; afterwards it is a legal document.
CANCELLABLE = ("created", "checked", "generated", "sent", "documents", "complete", "convened")
SIGNED_STATES = ("signed", "copies", "notified", "handed")


class HisAcadContract(models.Model):
    """2.1-2.13: the teaching contract or amendment of one teacher for one semester,
    from the sheet lines it covers to the signed copy handed over."""

    _name = "his.acad.contract"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.acad.steps.mixin", "his.acad.remind.mixin"]
    _description = "Teaching Contract"
    _order = "id desc"

    name = fields.Char(readonly=True, copy=False, default=lambda self: _("New"))
    person_id = fields.Many2one("his.person", string="Teacher", required=True, readonly=True, index=True)
    # Faculty Affairs and programme heads have no read on persons: the search box looks here.
    person_name = fields.Char(related="person_id.name", store=True, string="Teacher Name")
    employee_id = fields.Many2one("hr.employee", string="Employee", readonly=True, index=True)
    semester_id = fields.Many2one("his.academic.semester", string="Semester", required=True, readonly=True)
    kind = fields.Selection(KINDS, required=True, readonly=True)
    parent_id = fields.Many2one("his.acad.contract", string="Main Contract", readonly=True, index=True)
    line_ids = fields.One2many("his.acad.sheet.line", "contract_id", string="Modules")
    # The lines the contract prints: a module dropped untaught or replaced leaves the document.
    print_line_ids = fields.Many2many("his.acad.sheet.line", compute="_compute_print_line_ids")
    company_id = fields.Many2one("res.company", required=True, readonly=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    total_amount = fields.Monetary(compute="_compute_total_amount", string="Planned Amount")
    state = fields.Selection(STATES, default="created", required=True, readonly=True, tracking=True)
    home_university = fields.Char(help="The teacher's home university, printed on the contract.")
    date_signed = fields.Date(string="Signed On", readonly=True, copy=False)
    # HR, 2026-12-22: only a signature by hand counts; Odoo has no electronic signature.
    teacher_signed_on = fields.Date(
        string="Signed by Hand On",
        copy=False,
        tracking=True,
        help="The day the teacher signed the printed contract by hand. The contract goes to the director after it.",
    )
    sent_on = fields.Date(readonly=True, copy=False)
    last_reminder_on = fields.Date(readonly=True, copy=False)
    reminder_count = fields.Integer(readonly=True, copy=False)
    missing_pieces_label = fields.Text(compute="_compute_missing_pieces")
    piece_ids = fields.Many2many("his.hr.document", string="Pieces", compute="_compute_piece_ids")
    badge_state = fields.Selection(related="employee_id.his_badge_state", string="Badge")
    # R6-13: the least advanced payment status of the contract's lines once sent to Finance.
    his_payment_state = fields.Selection(
        [("not_started", "Not Started"), ("ongoing", "Ongoing"), ("paid", "Paid")],
        string="Payment",
        compute="_compute_his_payment_state",
    )
    batch_id = fields.Many2one("his.acad.batch", string="Signing Batch", readonly=True, index=True, copy=False)
    copy_ministry = fields.Boolean(string="Copy for the Ministry")
    copy_teacher = fields.Boolean(string="Copy for the Teacher")
    copy_file = fields.Boolean(string="Copy for the File")
    pdf_id = fields.Many2one("ir.attachment", string="Contract PDF", readonly=True, copy=False)
    # Kept once in the teacher's HR file, whatever the contract it is uploaded from.
    moustachir_scan = fields.Binary(
        string="Moustachir Agreement (signed scan)",
        compute="_compute_moustachir_scan",
        inverse="_inverse_moustachir_scan",
        groups="his_hr_academic.group_acad_hr",
        help="The agreement signed by hand by the teacher, scanned. Finance needs it to pay.",
    )
    moustachir_scan_name = fields.Char(
        compute="_compute_moustachir_scan",
        inverse="_inverse_moustachir_scan",
        groups="his_hr_academic.group_acad_hr",
    )
    handover_scan = fields.Binary(string="Signed Receipt (scan)", attachment=True, copy=False)
    handed_on = fields.Date(readonly=True, copy=False)
    handover_ack_id = fields.Many2one("his.hr.acknowledgement", string="Receipt", readonly=True, copy=False)
    # Template fields (HR-04/05/06), in Arabic like the contracts.
    teacher_name = fields.Char(compute="_compute_doc_labels")
    grade_label = fields.Char(compute="_compute_doc_labels")
    home_university_label = fields.Char(compute="_compute_doc_labels")
    specialty_label = fields.Char(compute="_compute_doc_labels")
    season_label = fields.Char(compute="_compute_doc_labels")
    academic_year = fields.Char(related="semester_id.academic_year")
    date_start_label = fields.Char(compute="_compute_doc_labels")
    date_end_label = fields.Char(compute="_compute_doc_labels")
    company_name_label = fields.Char(compute="_compute_doc_labels")
    company_address_label = fields.Char(compute="_compute_doc_labels")
    company_accreditation_label = fields.Char(compute="_compute_doc_labels")
    signatory_label = fields.Char(compute="_compute_doc_labels")
    sign_date_label = fields.Char(compute="_compute_doc_labels")
    total_amount_label = fields.Char(compute="_compute_doc_labels")
    parent_kind_label = fields.Char(compute="_compute_doc_labels")
    parent_date_label = fields.Char(compute="_compute_doc_labels")
    annex_label = fields.Char(compute="_compute_doc_labels")
    # HR-04 article 1 (the real contract): modules and weekly hours of the contract's lines.
    modules_label = fields.Char(compute="_compute_doc_labels")
    weekly_total_label = fields.Char(compute="_compute_doc_labels")
    weekly_lecture_label = fields.Char(compute="_compute_doc_labels")
    weekly_td_label = fields.Char(compute="_compute_doc_labels")
    weekly_tp_label = fields.Char(compute="_compute_doc_labels")
    semester_hours_label = fields.Char(compute="_compute_doc_labels")

    _his_reason_methods = ("action_cancel",)

    def _his_moustachir_document(self):
        self.ensure_one()
        doc_type = self.env.ref("his_hr_academic.doc_type_acad_moustachir")
        return self.employee_id.sudo().his_document_ids.filtered(lambda d: d.type_id == doc_type)[:1]

    @api.depends("employee_id")
    def _compute_moustachir_scan(self):
        for contract in self:
            doc = contract._his_moustachir_document()
            contract.moustachir_scan = doc.file
            contract.moustachir_scan_name = doc.file_name

    def _inverse_moustachir_scan(self):
        # The web client saves with bin_size: without this the scan reads as empty and is lost.
        for contract in self.with_context(bin_size=False):
            doc, scan, name = (
                contract._his_moustachir_document(),
                contract.moustachir_scan,
                contract.moustachir_scan_name,
            )
            if not scan:
                if doc.file:
                    raise UserError(_("The signed agreement is replaced by another scan, never removed."))
                continue
            vals = {"file": scan, "file_name": name or "moustachir.pdf"}
            if not doc:
                doc = doc.create(
                    {
                        **vals,
                        "employee_id": contract.employee_id.id,
                        "type_id": self.env.ref("his_hr_academic.doc_type_acad_moustachir").id,
                    }
                )
            elif (doc.file, doc.file_name) == (scan, vals["file_name"]):
                continue
            else:
                doc.write(vals)
            doc.write({"state": "accepted", "checked_by_id": self.env.uid, "checked_on": fields.Date.today()})
            contract._his_log("Moustachir agreement uploaded")

    def _compute_his_payment_state(self):
        order = ["not_started", "ongoing", "paid"]
        lines = (
            self.env["his.acad.pay.line"]
            .sudo()
            .search([("contract_id", "in", self.ids), ("run_id.state", "=", "sent_finance")])
        )
        for contract in self:
            states = lines.filtered(lambda line, c=contract: line.contract_id == c).mapped("payment_state")
            contract.his_payment_state = min(states, key=order.index) if states else False

    @api.depends("line_ids.drop_state", "line_ids.hours_taught")
    def _compute_print_line_ids(self):
        for contract in self:
            contract.print_line_ids = contract.line_ids.filtered("is_printed").sorted("id")

    @api.depends("line_ids.planned_amount", "line_ids.drop_state", "line_ids.hours_taught")
    def _compute_total_amount(self):
        for contract in self:
            total = 0.0
            for line in contract.line_ids:
                if line.drop_state == "dropped":
                    total += line.hours_taught * line.hourly_rate
                elif not line.drop_state:
                    total += line.planned_amount
            contract.total_amount = total

    @api.depends_context("lang")
    def _compute_doc_labels(self):
        def day(value):
            return value.strftime("%d/%m/%Y") if value else NO_DATE

        for contract in self:
            person = contract.person_id.sudo()
            company = contract.company_id.sudo()
            grades = dict(person._fields["rang_academique"]._description_selection(self.env))
            contract.teacher_name = person.nom_arabe or person.name or ""
            contract.grade_label = grades.get(person.rang_academique, "")
            contract.home_university_label = contract.home_university or ""
            contract.specialty_label = person.specialite or ""
            contract.season_label = SEASONS_AR.get(contract.semester_id.season, "")
            contract.date_start_label = day(contract.semester_id.date_start)
            contract.date_end_label = day(contract.semester_id.date_end)
            contract.company_name_label = company.his_name_ar or company.name or ""
            contract.company_address_label = company.his_address_ar or ", ".join(
                filter(None, (company.street, company.city, company.zip))
            )
            contract.company_accreditation_label = (
                "رخصة الاعتماد رقم %s الصادرة بتاريخ %s"
                % (company.his_accreditation_number, day(company.his_accreditation_date))
                if company.his_accreditation_number
                else ""
            )
            director = his_acad_director(self.env, company)
            contract.signatory_label = "%s، المدير البيداغوجي" % director.name if director else "المدير البيداغوجي"
            contract.sign_date_label = day(contract.date_signed)
            contract.total_amount_label = "%s دج" % f"{contract.total_amount:,.2f}".replace(",", "\u202f")
            parent = contract.parent_id
            contract.parent_kind_label = KIND_VALUE.get(parent.kind, "")
            contract.parent_date_label = day(parent.date_signed)  # blank until the main contract is signed
            contract.annex_label = (
                "الملحق 01" if any(line.rate_family == "flipped_content" for line in contract.print_line_ids) else ""
            )
            lines = contract.print_line_ids
            # Each name isolated: two French names keep their order in the Arabic sentence.
            contract.modules_label = "، ".join(
                f"\u2068{name}\u2069" for name in dict.fromkeys(lines.module_id.mapped("name"))
            )
            # Weekly hours: the modules still taught; the semester total adds the hours taught of the dropped.
            open_lines = contract.line_ids.filtered(lambda line: not line.drop_state)
            lecture, td, tp = (sum(open_lines.mapped(f)) for f in ("hours_lecture", "hours_td", "hours_tp"))
            contract.weekly_total_label = "%g" % (lecture + td + tp)
            contract.weekly_lecture_label = "%g" % lecture
            contract.weekly_td_label = "%g" % td
            contract.weekly_tp_label = "%g" % tp
            contract.semester_hours_label = "%g" % sum(line._his_effective_hours() for line in contract.line_ids)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(_("A contract is created by Odoo from the teaching sheet."))
        for vals in vals_list:
            vals["name"] = self.env["ir.sequence"].next_by_code("his.acad.contract") or _("New")
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if set(vals) & CONTRACT_PROTECTED:
                raise AccessError(_("This step changes through its buttons only."))
            check_group(self.env, "hr")
            if "line_ids" in vals:
                # The form only edits rates on existing lines (R5-3); the line checks the rest.
                vals = dict(vals)
                for command in vals.pop("line_ids"):
                    if command[0] != 1 or command[1] not in self.line_ids.ids:
                        raise AccessError(_("This step changes through its buttons only."))
                    line = self.line_ids.browse(command[1])
                    # The form also sends the line's computed values back: only real changes count.
                    changes = {
                        k: v
                        for k, v in command[2].items()
                        if k in RATE_FIELDS or line._fields[k].convert_to_write(line[k], line) != v
                    }
                    if set(changes) - RATE_FIELDS:
                        raise AccessError(_("This step changes through its buttons only."))
                    if changes:
                        line.write(changes)
                if not vals:
                    return True
            if "home_university" in vals:
                self._his_check_state(*BEFORE_PRINT)
            if "teacher_signed_on" in vals:
                self._his_check_state("convened")
                if (fields.Date.to_date(vals["teacher_signed_on"]) or date.min) > fields.Date.context_today(self):
                    raise UserError(_("The day of the signature is not in the future."))
            if set(vals) & set(COPY_FIELDS) or "handover_scan" in vals:
                self._his_check_state(*SIGNED_STATES)
        return super().write(vals)

    def _his_log(self, step, decision="done", reason=False):
        return self.env["his.acad.step"]._his_log(self, step, decision=decision, reason=reason)

    def _his_check_state(self, *states):
        if self.filtered(lambda c: c.state not in states):
            raise UserError(_("This step does not apply to a contract in this state."))

    # --- 2.1 creation -----------------------------------------------------------------

    @api.model
    def _his_from_lines(self, lines):
        """R5-1: lines not yet covered -> main contract (HR-04 if in-presence, else HR-05) or an
        HR-06 amendment of the existing main contract. Idempotent."""
        Contract = self.sudo().with_context(mail_create_nosubscribe=True)
        created = Contract.browse()
        lines = lines.sudo().filtered(lambda line: not line.contract_id)
        groups = {}
        for line in lines:
            key = (line.sheet_id.person_id, line.sheet_id.semester_id)
            groups[key] = groups.get(key, line.browse()) | line
        for (person, semester), group in groups.items():
            # Two sends for one teacher at once: the second waits, then finds the main contract.
            self.env.cr.execute("SELECT id FROM his_person WHERE id = %s FOR UPDATE", [person.id])
            employee = Contract._his_employee(person, semester)
            main = Contract.search(
                [
                    ("person_id", "=", person.id),
                    ("semester_id", "=", semester.id),
                    ("kind", "in", ("hr04", "hr05")),
                    ("state", "!=", "cancelled"),
                ],
                limit=1,
            )
            touched = Contract.browse()
            if main and main.state in OPEN_STATES:
                # Until the contract goes to the director (spec 2026-12-17), lines of its own kind
                # join it, and the other kind joins its open amendment, instead of a new one each.
                same = group.filtered(
                    lambda line, main=main: (
                        (line.mode in IN_PRESENCE) == (main.kind == "hr04") and line.flp_annex != "02"
                    )  # every annex 02 is an amendment (spec 5, Kinds)
                )
                if same:
                    same.contract_id = main
                    same._his_set_rates()
                    main._his_log("Modules added", reason=", ".join(same.module_id.mapped("code")))
                    touched |= main
                    group -= same
                amendment = Contract.search(
                    [("parent_id", "=", main.id), ("kind", "=", "hr06"), ("state", "in", OPEN_STATES)],
                    order="id",
                    limit=1,
                )
                if group and amendment:
                    group.contract_id = amendment
                    group._his_set_rates()
                    amendment._his_log("Modules added", reason=", ".join(group.module_id.mapped("code")))
                    touched |= amendment
                    group = group.browse()
            touched._his_refresh_documents()
            if not group:
                continue
            in_presence = group.filtered(lambda line: line.mode in IN_PRESENCE)
            if main:
                todo = [("hr06", group)]
            elif in_presence:
                todo = [("hr04", in_presence), ("hr06", group - in_presence)]
            else:
                in_class = group.filtered(lambda line: line.flp_annex == "02")
                if not group - in_class:
                    continue  # an annex 02 alone never becomes a main contract: the import reviews it
                todo = [("hr05", group - in_class), ("hr06", in_class)]
            for kind, chunk in todo:
                if not chunk:
                    continue
                contract = Contract.create(
                    {
                        "person_id": person.id,
                        "employee_id": employee.id,
                        "semester_id": semester.id,
                        "kind": kind,
                        "parent_id": main.id if kind == "hr06" else False,
                    }
                )
                chunk.contract_id = contract
                chunk._his_set_rates()
                if kind != "hr06":
                    main = contract
                contract._his_log("File created")
                created |= contract
        return created

    @api.model
    def _his_employee(self, person, semester):
        """R5-2: the teacher's employee; created with a Vacataire version over the semester when
        the person has none. Staff who teach keep their version and contract type."""
        Employee = self.env["hr.employee"].sudo().with_context(active_test=False)
        vacataire = self.env.ref("his_hr_base.contract_type_dz_vacataire", raise_if_not_found=False)
        vals = {
            "contract_type_id": vacataire.id if vacataire else False,
            "contract_date_start": semester.date_start,
            "contract_date_end": semester.date_end,
        }
        employee = Employee.search([("person_id", "=", person.id)], order="active desc, id desc", limit=1)
        if not employee:
            if person.type_personne == "candidat":
                person.type_personne = "enseignant"
            return Employee.create(
                {
                    **vals,
                    "name": person.name,
                    "person_id": person.id,
                    "work_contact_id": person.partner_id.id,
                    "company_id": self.env.company.id,
                }
            )
        version = employee.version_id
        earlier = vacataire and version.contract_type_id == vacataire
        earlier = earlier and (version.contract_date_end or semester.date_start) < semester.date_start
        if not employee.active or earlier:
            # A former employee (staff or teacher) or an earlier semester's vacataire: back as a
            # vacataire with a version for this semester.
            if not employee.active:
                employee.action_unarchive()
            # Core create_version drops sudo (`.sudo(False)`) before writing the new version: it runs
            # as the superuser user, the caller (a programme head) has no right on versions (7.4).
            new = employee.with_user(SUPERUSER_ID).create_version({**vals, "date_version": semester.date_start})
            # create_version returns the existing version when the date is taken, and not in sudo:
            # a programme head sending a returning teacher's sheet has no right on versions (7.4).
            new.sudo().write(vals)
            if employee.his_badge_state == "disabled":
                employee._his_badge_request()  # back after an end of collaboration (review 7.5 I2)
        return employee

    # --- 2.1 check, cancel ------------------------------------------------------------

    def action_check(self):
        check_group(self.env, "hr")
        self._his_check_state("created")
        for line in self.line_ids.filtered(lambda line: line.hourly_rate <= 0):
            # The grid's rate, or its own message naming the grade and the domain.
            line.sudo().hourly_rate = line._his_grid_rate(raise_if_missing=True)
        self.sudo().state = "checked"
        self._his_log("Information checked")
        return True

    # --- 2.2 generation ---------------------------------------------------------------

    def action_generate(self):
        """2.2: the contract or amendment as PDF and Word, attached; the kind queued for the FLP
        contract column when the contract covers FLP rows (R5-9)."""
        check_group(self.env, "hr")
        self._his_check_state("complete")
        if self.line_ids.filtered(lambda line: line.hourly_rate <= 0):
            raise UserError(_("A module has no hourly rate: set it before generating the contract."))
        # A rate the teacher did not accept in an offer: an exception to the grid has its reason here.
        typed = self.line_ids.filtered(lambda line: not line.rate_locked)
        typed._his_check_offer_rates()
        typed._his_log_exceptions()
        for contract in self:
            contract._his_render_files()
            contract.sudo().state = "generated"
            contract._his_log("Contract generated")
        self._his_queue_contract_kind()
        return True

    def _his_queue_contract_kind(self):
        """The contract kind for the FLP rows of a printed contract (R5-9); a row whose latest value
        queued or written is already that kind is left alone, so a reprint queues only the rows
        that joined."""
        Queue = self.env["his.acad.writeback"].sudo()
        for contract in self.sudo():
            value = KIND_VALUE[contract.kind]
            for key in sorted(set(filter(None, contract.line_ids.mapped("flp_key")))):
                latest = Queue.search(
                    [("row_key", "=", key), ("column", "=", "contract"), ("state", "in", ("pending", "done"))],
                    order="id desc",
                    limit=1,
                )
                if latest.value != value:
                    Queue._his_queue(key, "contract", value)

    def _his_render_files(self, by_odoo=False):
        """The contract or amendment as PDF and Word, attached; the contract points to the new PDF
        (the portal and the mail never take another attachment). Earlier prints stay attached.
        `by_odoo`: a reprint Odoo makes after a change, whoever caused it (a programme head, the
        teacher's answer, the FLP import), none of whom may print the contract themselves."""
        self.ensure_one()
        self.invalidate_recordset()  # labels computed before a change of lines are not reused
        Report = self.env["ir.actions.report"]
        if by_odoo:
            Report = Report.with_user(SUPERUSER_ID)
        Report = Report.with_context(lang=his_lang(self.env, "ar_001"))
        Attachment = self.env["ir.attachment"].sudo()
        report = self.env.ref(f"his_hr_academic.report_acad_contract_{self.kind}")
        name = "%s_%s_%s" % (self.kind, self.teacher_name, self.semester_id.display_name)
        pdf, _filetype = Report._render_py3o(report, self.ids)
        docx = Report._his_render_py3o_as(report, self.ids, "docx")
        files = Attachment
        for data, ext, mimetype in (
            (pdf, "pdf", "application/pdf"),
            (docx, "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ):
            files |= Attachment.create(
                {
                    "name": f"{name}.{ext}",
                    "datas": base64.b64encode(data),
                    "res_model": self._name,
                    "res_id": self.id,
                    "mimetype": mimetype,
                }
            )
        self.sudo().pdf_id = files[:1]
        return files[:1]

    def _his_refresh_documents(self):
        """Spec 2026-12-17: a printed contract that changes before the director signs is printed
        again at once; its state does not move."""
        for contract in self.sudo().filtered(lambda c: c.state in ("generated", "convened")):
            # Rates no longer change once printed: a line without its rate is refused, never printed.
            lines = contract.line_ids.filtered(lambda line: not line.drop_state)
            if lines.filtered(lambda line: line.hourly_rate <= 0):
                raise UserError(
                    _("%s: a module has no hourly rate; the printed contract cannot take it.", contract.teacher_name)
                )
            lines.filtered(lambda line: not line.rate_locked)._his_check_offer_rates()
            contract._his_render_files(by_odoo=True)
            contract.teacher_signed_on = False  # the paper signed is no longer the contract
            contract._his_log("Contract regenerated")
            contract._his_queue_contract_kind()
            fa = _faculty_affairs_user(self.env)
            if fa:
                contract.activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=fa.id,
                    summary=fa._his_lang_env()._(
                        "Contract of %s reprinted after a change: print it and have it signed again",
                        contract.teacher_name,
                    ),
                )

    # --- 2.3-2.9 file ------------------------------------------------------------------

    def _his_year_start(self):
        """1 June of the first year of the contract's academic year ("2026-2027" -> 2026-06-01):
        calls in July, contracts by 30 July."""
        self.ensure_one()
        year = (self.semester_id.academic_year or "")[:4]
        return date(int(year), 6, 1) if year.isdigit() else date.min

    def _his_missing_pieces(self):
        """Teacher pieces not accepted yet; none for staff who teach (their HR file is HR's). A
        yearly piece counts only when accepted from 1 June of the contract's academic year."""
        self.ensure_one()
        employee = self.employee_id.sudo()
        if not self._his_vacataire_for_semester():
            return self.env["his.hr.document.type"]
        required = self.env["his.hr.document.type"].sudo().search([("his_academic", "=", True)])
        # A piece accepted after this contract was sent counts too (next year's contract sent in May).
        start = min(self._his_year_start(), self.sent_on or date.max)
        accepted = employee.his_document_ids.filtered(
            lambda d: (
                d.state == "accepted" and (not d.type_id.his_acad_yearly or (d.checked_on and d.checked_on >= start))
            )
        )
        return required - accepted.type_id

    def _his_vacataire_for_semester(self):
        """The version in force at the semester start decides (a returning employee's Vacataire
        version may start later than today)."""
        self.ensure_one()
        vacataire = self.env.ref("his_hr_base.contract_type_dz_vacataire", raise_if_not_found=False)
        versions = (
            self.employee_id.sudo()
            .version_ids.filtered(lambda v: v.date_version <= self.semester_id.date_start)
            .sorted("date_version")
        )
        version = versions[-1:] or self.employee_id.sudo().version_id
        return bool(vacataire) and version.contract_type_id == vacataire

    def _compute_missing_pieces(self):
        for contract in self:
            names = contract._his_missing_pieces().with_context(lang=contract._his_teacher_lang()).mapped("name")
            contract.missing_pieces_label = "\n".join(names)

    def _compute_piece_ids(self):
        Doc = self.env["his.hr.document"]
        for contract in self:
            employee = contract.employee_id
            contract.piece_ids = (
                Doc.search(
                    [("employee_id", "=", employee.id), ("type_id.his_academic", "=", True)]
                )._his_current_pieces()
                if employee
                else Doc
            )

    def _his_teacher_lang(self):
        return his_lang(self.env, self.person_id.sudo().partner_id.lang)

    def _his_portal_user(self):
        """R5-14: the teacher's login; a portal user is created and invited when none exists."""
        partner = self.person_id.sudo().partner_id
        # A staff member who teaches keeps their own login (core links the user's partner to the
        # employee, not always to the person's).
        user = self.employee_id.sudo().user_id or partner.with_context(active_test=False).user_ids[:1]
        if user and not user.active and user.share:
            user.active = True  # a former teacher's portal account opens again
            self._his_invite(user)
        elif user and not user.active:
            raise UserError(
                _("%s's login is archived: an administrator reactivates it before the contract is sent.", partner.name)
            )
        if user:
            return user
        email = (partner.email or "").strip().lower()
        if not email:
            raise UserError(_("%s has no e-mail address: add it on the teacher's record first.", partner.name))
        Users = self.env["res.users"].sudo().with_context(no_reset_password=True)
        if Users.with_context(active_test=False).search_count([("login", "=", email)]):
            raise UserError(_("The login %s is already used by another account.", email))
        user = Users.create(
            {"login": email, "partner_id": partner.id, "group_ids": [(6, 0, self.env.ref("base.group_portal").ids)]}
        )
        self._his_invite(user)
        return user

    def _his_invite(self, user):
        """The portal invitation; when the mail server is down it waits in the mail queue
        instead of blocking the send."""
        lang = self._his_teacher_lang()
        try:
            user.with_context(create_user=1, lang=lang).action_reset_password()
        except UserError as exc:
            _logger.warning("Teacher portal invitation for user %s queued: %s", user.id, exc)
            user.partner_id.signup_prepare(signup_type="signup")
            self.env.ref("auth_signup.portal_set_password_email").sudo().with_context(lang=lang).send_mail(
                user.id, email_values={"email_to": user.email, "recipient_ids": [], "partner_ids": []}
            )

    def action_send(self):
        """2.3: the list of pieces to the teacher, portal opened; the contract itself is printed
        for signing (spec 2026-12-17). 2.4/2.9: the file is complete at once when nothing is
        missing (an earlier semester's file)."""
        check_group(self.env, "hr")
        self._his_check_state("checked")
        for contract in self:
            contract._his_portal_user()
            contract._his_request_pieces()
            self.env.ref("his_hr_academic.mail_template_acad_contract_sent").sudo().with_context(
                lang=contract._his_teacher_lang()
            ).send_mail(contract.id, email_values={"attachment_ids": []})
            contract.sudo().write({"state": "documents", "sent_on": fields.Date.today()})
            contract._his_log("Documents requested")
            contract._his_check_complete()
        return True

    def _his_request_pieces(self):
        """An upload slot for every missing piece: a yearly piece gets a new request unless one is
        already waiting (two contracts of a year)."""
        Doc = self.env["his.hr.document"].sudo()
        for contract in self.sudo():
            employee = contract.employee_id
            for doc_type in contract._his_missing_pieces():
                docs = employee.his_document_ids.filtered(lambda d, t=doc_type: d.type_id == t)
                if not docs or (doc_type.his_acad_yearly and not docs.filtered(lambda d: d.state != "accepted")):
                    Doc.create({"employee_id": employee.id, "type_id": doc_type.id})

    def _his_check_complete(self):
        for contract in self.sudo().filtered(lambda c: c.state == "documents"):
            if contract._his_missing_pieces():
                continue
            contract.state = "complete"
            contract.with_env(self.env)._his_log("File complete")
            fa = _faculty_affairs_user(self.env)
            if fa:
                contract.activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=fa.id,
                    summary=fa._his_lang_env()._(
                        "File of %s complete: generate the contract, then convene the teacher", contract.teacher_name
                    ),
                )

    def _cron_his_acad_piece_reminders(self, today=None):
        """R5-16: every three days a reminder of the missing pieces; after five, Faculty Affairs act."""
        today = today or fields.Date.today()
        template = self.env.ref("his_hr_academic.mail_template_acad_pieces_reminder")
        for contract in self.sudo().search([("state", "=", "documents")]):
            # A piece type added after the send (the 2026-12 list) gets its upload slot.
            contract._his_request_pieces()
            if (contract.last_reminder_on or contract.sent_on or today) > today - timedelta(days=REMINDER_DAYS):
                continue
            if contract.reminder_count < MAX_REMINDERS:
                template.with_context(lang=contract._his_teacher_lang()).send_mail(contract.id)
                contract.write({"reminder_count": contract.reminder_count + 1, "last_reminder_on": today})
            elif contract.reminder_count == MAX_REMINDERS:
                contract.write({"reminder_count": MAX_REMINDERS + 1, "last_reminder_on": today})
                fa = _faculty_affairs_user(self.env)
                if fa:
                    contract.activity_schedule(
                        "mail.mail_activity_data_todo",
                        user_id=fa.id,
                        summary=fa._his_lang_env()._(
                            "%s still misses pieces after five reminders: call the teacher", contract.teacher_name
                        ),
                    )

    def action_badge_handed(self):
        """2.8: Faculty Affairs hand the badge over at the convocation."""
        check_group(self.env, "hr")
        self.employee_id.action_his_badge_handed()
        self._his_log("Badge handed over")
        return True

    def action_convene(self):
        """2.7: the teacher is called in to hand the originals and sign the printed contract."""
        check_group(self.env, "hr")
        self._his_check_state("generated")
        self.sudo().state = "convened"
        self._his_log("Teacher convened")
        return True

    def _his_check_hand_signed(self):
        unsigned = self.filtered(lambda contract: not contract.teacher_signed_on)
        if unsigned:
            raise UserError(
                _(
                    "Not signed by hand by the teacher yet: %s. Have the printed contract signed, then fill in"
                    " Signed by Hand On.",
                    ", ".join(unsigned.mapped("person_name")),
                )
            )

    # --- reminder button (his.acad.remind.mixin) --------------------------------------------

    def _his_remind_ready(self):
        if self.state == "convened":
            return not self.teacher_signed_on
        if self.state != "documents":
            return False
        # A piece sent waits for Faculty Affairs, not for the teacher.
        sent = self.employee_id.sudo().his_document_ids.filtered(lambda doc: doc.state == "uploaded")
        return bool(self._his_missing_pieces() - sent.type_id)

    def _his_remind_send(self):
        name = "mail_template_acad_pieces_reminder"
        if self.state == "convened":
            name = "mail_template_acad_sign_reminder"
        else:
            self.sudo().last_reminder_on = fields.Date.today()  # the automatic one waits three more days
        template = self.env.ref(f"his_hr_academic.{name}").sudo()
        template.with_context(lang=self._his_teacher_lang()).send_mail(self.id)

    # --- 2.10-2.13 signature and handover --------------------------------------------------

    def action_add_to_batch(self):
        """2.10: convened contracts, signed by the teacher, go into the open draft batch (or a new one)."""
        check_group(self.env, "hr")
        self._his_check_state("convened")
        self._his_check_hand_signed()
        Batch = self.env["his.acad.batch"]
        batch = Batch.search([("kind", "=", "contracts"), ("state", "=", "draft")], order="id desc", limit=1)
        batch = batch or Batch.create({"kind": "contracts"})
        self.sudo().batch_id = batch
        self._his_log("Added to the signing batch", reason=batch.name)
        return {"type": "ir.actions.act_window", "res_model": "his.acad.batch", "res_id": batch.id, "view_mode": "form"}

    def action_copies(self):
        """2.11: the three copies (Ministry, teacher, file) are recorded."""
        check_group(self.env, "hr")
        self._his_check_state("signed")
        if self.filtered(lambda c: not all(c[f] for f in COPY_FIELDS)):
            raise UserError(_("Tick the three copies (Ministry, teacher, file) first."))
        self.sudo().state = "copies"
        self._his_log("Copies distributed")
        return True

    def action_notify(self):
        """2.12: the teacher is told the signed contract is ready (copies optional, HR 2026-12-17)."""
        check_group(self.env, "hr")
        self._his_check_state("signed", "copies")
        template = self.env.ref("his_hr_academic.mail_template_acad_contract_signed").sudo()
        for contract in self:
            template.with_context(lang=contract._his_teacher_lang()).send_mail(contract.id)
        self.sudo().state = "notified"
        self._his_log("Teacher notified")
        return True

    def action_handed(self):
        """2.13: the contract is handed over against a paper receipt (his.hr.acknowledgement); the
        steps before it are optional (HR 2026-12-17)."""
        check_group(self.env, "hr")
        self._his_check_state("signed", "copies", "notified")
        Ack = self.env["his.hr.acknowledgement"].sudo()
        for contract in self:
            if not contract.handover_scan:
                raise UserError(_("Attach the scan of the signed receipt first."))
            ack = Ack.create(
                {
                    "name": _("Teaching contract %s handed over", contract.name),
                    "employee_id": contract.employee_id.id,
                    "signer_name": contract.teacher_name or contract.person_id.name,
                    "signer_email": contract.person_id.email,
                    "res_model": contract._name,
                    "res_id": contract.id,
                    "paper_scan": contract.handover_scan,
                }
            )
            ack.action_mark_paper()
            contract.sudo().write({"state": "handed", "handed_on": fields.Date.today(), "handover_ack_id": ack.id})
            contract._his_log("Contract handed over")
        return True

    def action_cancel(self, reason=None):
        check_group(self.env, "hr")
        if not (reason or "").strip():
            raise UserError(_("Give the reason for this decision."))
        self._his_check_state(*CANCELLABLE)
        # A main contract's amendments go with it; the lines stay on the cancelled contract as
        # its history (a new teaching sheet brings them back).
        amendments = self.sudo().search([("parent_id", "in", self.ids), ("state", "!=", "cancelled")])
        self._his_check_state(*CANCELLABLE)
        amendments._his_check_state(*CANCELLABLE)
        todo = self | amendments.with_env(self.env)
        # A change offer the teacher may still accept would land on a cancelled contract.
        for contract in todo.sudo():
            waiting = contract.env["his.acad.sheet"].search(
                [
                    ("source", "=", "change"),
                    ("state", "=", "sent"),
                    ("person_id", "=", contract.person_id.id),
                    ("semester_id", "=", contract.semester_id.id),
                ]
            )
            if waiting:
                raise UserError(
                    _(
                        "%(teacher)s has a change offer waiting for an answer (%(offers)s): take it back"
                        " before cancelling the contract.",
                        teacher=contract.teacher_name,
                        offers=", ".join(waiting.mapped(lambda sheet: sheet.offer_number or sheet.name)),
                    )
                )
        todo._his_log("Contract cancelled", decision="rejected", reason=reason)
        todo.sudo().write({"state": "cancelled", "batch_id": False})  # never signed with its old batch
        # The kind of a cancelled contract must not reach the FLP sheet any more.
        keys = [key for key in todo.sudo().line_ids.mapped("flp_key") if key]
        if keys:
            self.env["his.acad.writeback"].sudo().search(
                [("row_key", "in", keys), ("column", "=", "contract"), ("state", "=", "pending")]
            ).state = "superseded"
        return True

    def action_open_cancel(self):
        return self._his_open_reason("action_cancel", _("Cancel the Contract"))
