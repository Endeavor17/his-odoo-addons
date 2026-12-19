from datetime import timedelta

from dateutil.relativedelta import relativedelta
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_date

ISSUES = [
    ("open_anomaly", "Anomaly still to justify"),
    ("undecided", "Justification to decide"),
    ("overtime", "Overtime to approve"),
    ("leave", "Time off to approve"),
    ("unmatched_punch", "Punches without employee"),
    ("no_schedule", "No working schedule"),
    ("missing_rate", "Overtime rate without pay item"),
    ("leave_no_item", "Time off type without pay item"),
]


class HisHrPaySheet(models.Model):
    _name = "his.hr.pay.sheet"
    _description = "Monthly Pay Sheet"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "month desc, id desc"

    name = fields.Char(compute="_compute_name", store=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, readonly=True)
    month = fields.Date(required=True, help="Any day of the month; stored as its first day.")
    state = fields.Selection(
        [("draft", "To Check"), ("locked", "Locked")], default="draft", required=True, readonly=True, tracking=True
    )
    line_ids = fields.One2many("his.hr.pay.line", "sheet_id", readonly=True)
    issue_ids = fields.One2many("his.hr.pay.issue", "sheet_id", string="To Check", readonly=True)
    issue_count = fields.Integer(compute="_compute_issue_count")
    force_reason = fields.Text(string="Locked Despite", readonly=True, tracking=True)
    export_ids = fields.One2many("his.hr.pay.export", "sheet_id", readonly=True)
    exported = fields.Boolean(compute="_compute_exported", store=True)

    _his_month_uniq = models.Constraint("UNIQUE(company_id, month)", "This month already has a pay sheet.")

    @api.depends("month")
    def _compute_name(self):
        for sheet in self:
            sheet.name = _("Pay sheet %s", sheet.month.strftime("%Y-%m")) if sheet.month else False

    @api.depends("month")
    def _compute_display_name(self):
        # Le nom stocke reste la cle de recherche ; le titre suit la langue du lecteur.
        for sheet in self:
            month = format_date(self.env, sheet.month, date_format="MMMM y") if sheet.month else ""
            sheet.display_name = self.env._("Pay sheet %s", month)

    @api.depends("issue_ids")
    def _compute_issue_count(self):
        for sheet in self:
            sheet.issue_count = len(sheet.issue_ids)

    @api.depends("export_ids")
    def _compute_exported(self):
        for sheet in self:
            sheet.exported = bool(sheet.export_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("month"):
                vals["month"] = fields.Date.to_date(vals["month"]).replace(day=1)
        sheets = super().create(vals_list)
        # Sur le resultat : un default_state du contexte ne passe pas par les valeurs.
        if not self.env.su and any(
            s.state != "draft" or s.force_reason or s.exported or s.line_ids or s.issue_ids or s.export_ids
            for s in sheets.sudo()
        ):
            raise AccessError(_("A pay sheet changes through its buttons only."))
        return sheets

    def write(self, vals):
        if "month" in vals:
            raise UserError(_("The month of a pay sheet cannot change."))
        if not self.env.su and any(not f.startswith(("message_", "activity_")) for f in vals):
            raise AccessError(_("A pay sheet changes through its buttons only."))
        return super().write(vals)

    def _his_bounds(self):
        self.ensure_one()
        return self.month, self.month + relativedelta(months=1, days=-1)

    @api.model
    def _his_user_in(self, *xmlids):
        return any(self.env.user.has_group(x) for x in xmlids)

    def _his_check_officer(self):
        if not self._his_user_in("his_hr_dossier.group_hr_attendance", "his_hr_dossier.group_hr_head"):
            raise AccessError(_("Only the attendance officer or the HR Manager computes and locks the pay sheet."))

    # --- Calcul -------------------------------------------------------------

    def _his_employees(self):
        first, last = self._his_bounds()
        employees = (
            self.env["hr.employee"]
            .sudo()
            .with_context(active_test=False)
            .search([("company_id", "=", self.company_id.id)])
        )
        return employees.filtered(lambda e: e._his_on_sheet(first, last))

    def action_compute(self):
        self._his_check_officer()
        return self._his_compute()

    def _his_compute(self):
        for sheet in self.sudo():
            if sheet.state != "draft":
                raise UserError(_("A locked pay sheet is reopened by the HR Manager before it is recomputed."))
            first, last = sheet._his_bounds()
            employees = sheet._his_employees()
            lines, missing, unitemised = [], {}, self.env["hr.leave"]
            for emp in employees:
                quantities, rates, no_item = emp._his_pay_quantities(first, last)
                unitemised |= no_item
                lines += [
                    {"sheet_id": sheet.id, "employee_id": emp.id, "item_id": item.id, "quantity": qty}
                    for item, qty in quantities.items()
                ]
                for rate in rates:
                    missing.setdefault(rate, emp)
            sheet.line_ids.unlink()
            sheet.issue_ids.unlink()
            sheet.env["his.hr.pay.line"].create(lines)
            sheet.env["his.hr.pay.issue"].create(sheet._his_issue_vals(employees, missing, unitemised))
        return True

    def _his_issue_vals(self, employees, missing_rates, unitemised=None):
        """Ce qui doit etre regarde avant de verrouiller (regle 6 du plan)."""
        self.ensure_one()
        first, last = self._his_bounds()
        vals = []

        def add(kind, employee, description):
            vals.append({"sheet_id": self.id, "kind": kind, "employee_id": employee.id, "description": description})

        Anomaly = self.env["his.hr.time.anomaly"].sudo()
        period = [("employee_id", "in", employees.ids), ("work_date", ">=", first), ("work_date", "<=", last)]
        for anomaly in Anomaly.search([*period, ("state", "=", "open")]):
            add("open_anomaly", anomaly.employee_id, anomaly.display_name)
        for anomaly in Anomaly.search([*period, ("state", "=", "justified")]):
            add("undecided", anomaly.employee_id, anomaly.display_name)
        for line in (
            self.env["hr.attendance.overtime.line"]
            .sudo()
            .search(
                [
                    ("employee_id", "in", employees.ids),
                    ("date", ">=", first),
                    ("date", "<=", last),
                    ("status", "=", "to_approve"),
                ]
            )
        ):
            add("overtime", line.employee_id, "%s: %.2f h" % (line.date, line.duration))
        for week in (
            self.env["his.hr.overtime.week"]
            .sudo()
            .search(
                [
                    ("employee_id", "in", employees.ids),
                    ("state", "=", "open"),
                    ("week_start", "<=", last),
                    ("week_start", ">=", first - timedelta(days=6)),
                ]
            )
        ):
            add("overtime", week.employee_id, _("Week of %s not validated", week.week_start))
        for leave in (
            self.env["hr.leave"]
            .sudo()
            .search(
                [
                    ("employee_id", "in", employees.ids),
                    ("state", "in", ("confirm", "validate1")),
                    ("request_date_from", "<=", last),
                    ("request_date_to", ">=", first),
                ]
            )
        ):
            add("leave", leave.employee_id, leave.display_name)
        punches = (
            self.env["his.hr.punch"]
            .sudo()
            .search([("employee_id", "=", False), ("work_date", ">=", first), ("work_date", "<=", last)])
        )
        for pid in sorted(set(punches.mapped("personnel_id"))):
            add("unmatched_punch", self.env["hr.employee"], _("ZK personnel ID %s", pid))
        for emp in employees.filtered(lambda e: not e._get_version(last).resource_calendar_id):
            add("no_schedule", emp, emp.name)
        for rate, emp in missing_rates.items():
            add("missing_rate", emp, _("Rate %s", rate))
        for leave_type, leaves in (unitemised or self.env["hr.leave"]).grouped("holiday_status_id").items():
            for emp in leaves.employee_id:
                add("leave_no_item", emp, leave_type.name)
        return vals

    @api.model
    def _cron_his_monthly(self, today=None):
        """La feuille du mois ecoule, calculee, avec une tache au pointage :
        creee le 1er, ou au premier passage suivant si le cron en a manque un."""
        today = today or fields.Date.context_today(self)
        month = (today - relativedelta(months=1)).replace(day=1)
        for company in self.env["res.company"].sudo().search([]):
            if self.sudo().search_count([("company_id", "=", company.id), ("month", "=", month)]):
                continue
            sheet = self.sudo().create({"company_id": company.id, "month": month})
            sheet._his_compute()
            officer = company._his_hr_user("attendance")
            sheet.activity_schedule(
                "mail.mail_activity_data_todo",
                user_id=officer.id,
                summary=officer._his_lang_env()._("Check and lock the pay sheet of %s", month.strftime("%m/%Y")),
            )

    # --- Verrouillage --------------------------------------------------------

    def action_his_lock(self):
        """Bouton : verrouille, ou demande le motif s'il reste des points."""
        self.ensure_one()
        self._his_check_officer()
        self.action_compute()
        if self.issue_ids:
            return {
                "type": "ir.actions.act_window",
                "name": _("Lock despite the points to check"),
                "res_model": "his.hr.pay.reason",
                "view_mode": "form",
                "target": "new",
                "context": {"default_sheet_id": self.id, "default_mode": "force"},
            }
        return self.action_lock()

    def action_lock(self, force_reason=False):
        self._his_check_officer()
        for sheet in self:
            if sheet.state != "draft":
                raise UserError(_("This pay sheet is already locked."))
            if sheet._his_bounds()[1] >= fields.Date.context_today(self):
                raise UserError(_("A month is locked once it has ended."))
            # Ce qui est verrouille est toujours l'etat du jour.
            sheet._his_compute()
            if sheet.issue_ids and not force_reason:
                raise UserError(_("Points remain to check: resolve them or give the reason to lock anyway."))
            sheet.sudo().write({"state": "locked", "force_reason": force_reason or False})
            if force_reason:
                sheet.message_post(
                    body=_(
                        "Locked despite %(count)s point(s) to check: %(reason)s",
                        count=len(sheet.issue_ids),
                        reason=force_reason,
                    )
                )
            sheet.sudo().activity_ids.action_feedback()
        return True

    def action_his_open_reopen(self):
        return {
            "type": "ir.actions.act_window",
            "name": _("Reopen the month"),
            "res_model": "his.hr.pay.reason",
            "view_mode": "form",
            "target": "new",
            "context": {"default_sheet_id": self.id, "default_mode": "reopen"},
        }

    def action_reopen(self, reason):
        if not self.env.user.has_group("his_hr_dossier.group_hr_head"):
            raise AccessError(_("Only the HR Manager reopens a locked month."))
        if not (reason or "").strip():
            raise UserError(_("Give the reason for reopening the month."))
        for sheet in self:
            if sheet.state != "locked":
                raise UserError(_("Only a locked pay sheet can be reopened."))
            sheet.sudo().write({"state": "draft", "force_reason": False})
            sheet.message_post(body=_("Month reopened: %s", reason))
            sheet.sudo()._his_catch_up_system()
        return True

    def _his_catch_up_system(self):
        """Mois rouvert : les pointages arrives pendant le verrou refont les
        presences, puis les jours sont recontroles."""
        first, last = self._his_bounds()
        Punch = self.env["his.hr.punch"]
        punches = Punch.search(
            [("employee_id.company_id", "=", self.company_id.id), ("work_date", ">=", first), ("work_date", "<=", last)]
        )
        Punch._his_rebuild_attendances({(p.employee_id, p.work_date) for p in punches})
        self.env["his.hr.time.anomaly"]._his_rematch(first, last, self._his_employees())
        # Les semaines deja validees reposent leur decision sur les lignes recreees pendant le verrou.
        self.env["his.hr.overtime.week"].sudo().search(
            [
                ("company_id", "=", self.company_id.id),
                ("state", "=", "validated"),
                ("week_start", "<=", last),
                ("week_start", ">=", first - timedelta(days=6)),
            ]
        )._his_apply_to_lines()

    @api.model
    def _his_locked_months(self, companies, first, last):
        """Feuilles verrouillees qui couvrent une periode."""
        return self.sudo().search(
            [
                ("company_id", "in", companies.ids),
                ("state", "=", "locked"),
                ("month", ">=", first.replace(day=1)),
                ("month", "<=", last),
            ]
        )

    @api.model
    def _his_check_pay_lock(self, companies, first, last):
        """Un mois verrouille refuse les changements faits par une personne ;
        les traitements systeme (sudo) passent, et partent en rappel."""
        if self.env.su:
            return
        locked = self._his_locked_months(companies or self.env.company, first, last or first)
        if locked:
            raise UserError(
                _(
                    "Payroll month %s is locked: the HR Manager reopens it before any change.",
                    ", ".join(m.strftime("%m/%Y") for m in locked.mapped("month")),
                )
            )


class HisHrPayLine(models.Model):
    _name = "his.hr.pay.line"
    _description = "Pay Sheet Line"
    _order = "employee_id, item_id"

    sheet_id = fields.Many2one("his.hr.pay.sheet", required=True, ondelete="cascade", index=True)
    employee_id = fields.Many2one("hr.employee", required=True, index=True)
    item_id = fields.Many2one("his.hr.pay.item", required=True)
    unit = fields.Selection(related="item_id.unit")
    quantity = fields.Float(digits=(16, 2))


class HisHrPayIssue(models.Model):
    _name = "his.hr.pay.issue"
    _description = "Pay Sheet Point to Check"
    _order = "kind, employee_id"

    sheet_id = fields.Many2one("his.hr.pay.sheet", required=True, ondelete="cascade", index=True)
    kind = fields.Selection(ISSUES, required=True)
    employee_id = fields.Many2one("hr.employee")
    description = fields.Char()
