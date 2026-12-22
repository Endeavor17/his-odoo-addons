from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .his_acad_pay import PAY_LINE_GROUPS
from .his_person import TEACHER_TYPES, check_payee

MISSION_KINDS = [
    ("internship_report", "Internship Report"),
    ("pfe", "End-of-Studies Project (PFE)"),
    ("licence_dissertation", "Licence Dissertation"),
    ("licence_1275", "Licence Project (1275)"),
    ("master_dissertation", "Master Dissertation"),
    ("master_1275", "Master Project (1275)"),
    ("jury_licence", "Jury (Licence)"),
    ("jury_master", "Jury (Master)"),
]
JURY_KINDS = ("jury_licence", "jury_master")
# HR, 2026-12-22: Quality Assurance keeps the internship reports, the PFE manager has the other kinds.
QUALITY_KINDS = ("internship_report",)
ROLES = [("supervisor", "Supervisor"), ("jury_president", "Jury President"), ("examiner", "Examiner")]
DOMAIN_GROUPS = [("mi_st", "MI / ST"), ("eco", "ECO"), ("shs_dsp", "SHS / DSP")]
# Changes only through the buttons (sudo).
MISSION_PROTECTED = {"state", "confirmed_amount"}


class HisAcadMissionRate(models.Model):
    """R6-8: supervision fee per hour and hours by domain group; flat fee per jury. Seeded from
    spec 10, kept by Faculty Affairs."""

    _name = "his.acad.mission.rate"
    _description = "Mission Rate"
    _order = "kind, domain_group"

    kind = fields.Selection(MISSION_KINDS, required=True)
    domain_group = fields.Selection(DOMAIN_GROUPS, help="Blank for the jury kinds (one flat fee).")
    fee = fields.Float(string="Fee (DA)", required=True, help="Per hour for supervision, per jury for the jury kinds.")
    hours = fields.Float(help="Hours paid per supervised work; 0 for the jury kinds.")

    _kind_domain_unique = models.UniqueIndex("(kind, COALESCE(domain_group, ''))")
    _amounts_positive = models.Constraint("CHECK(fee >= 0 AND hours >= 0)", "A mission fee or hours is never negative.")

    @api.model_create_multi
    def create(self, vals_list):
        rates = super().create(vals_list)
        self.env["his.acad.step"]._his_log_rate(rates, "Rate added", ("kind", "domain_group", "fee", "hours"))
        return rates

    def write(self, vals):
        with self.env["his.acad.step"]._his_log_rate_change(self, vals):
            return super().write(vals)

    def unlink(self):
        self.env["his.acad.step"]._his_log_rate(self, "Rate removed", ("kind", "domain_group", "fee", "hours"))
        return super().unlink()

    @api.model
    def _his_amount(self, kind, domain_group, count):
        rate = self.sudo().search(
            [("kind", "=", kind), ("domain_group", "=", False if kind in JURY_KINDS else domain_group)], limit=1
        )
        if not rate:
            raise UserError(
                _(
                    "No mission rate for %(kind)s / %(domain)s: Faculty Affairs add it under Configuration.",
                    kind=kind,
                    domain=domain_group or "-",
                )
            )
        return rate.fee * count if kind in JURY_KINDS else rate.fee * rate.hours * count


class HisAcadMission(models.Model):
    """R6-8: supervision and jury missions, entered and confirmed by the manager of their kind."""

    _name = "his.acad.mission"
    _inherit = ["mail.thread"]
    _description = "Teacher Mission"
    _order = "semester_id desc, person_id"

    person_id = fields.Many2one(
        "his.person", string="Teacher", required=True, domain=[("type_personne", "in", TEACHER_TYPES)]
    )
    semester_id = fields.Many2one("his.academic.semester", string="Semester", required=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    kind = fields.Selection(MISSION_KINDS, required=True)
    role = fields.Selection(ROLES, default="supervisor", required=True)
    domain_group = fields.Selection(DOMAIN_GROUPS)
    count = fields.Integer(default=1, required=True)
    state = fields.Selection(
        [("draft", "Draft"), ("confirmed", "Confirmed")], default="draft", required=True, readonly=True, tracking=True
    )
    amount = fields.Float(string="Amount (DA)", compute="_compute_amount", groups=PAY_LINE_GROUPS)
    # Fixed at the confirmation: a later change of the grid is for the next missions.
    confirmed_amount = fields.Float(string="Confirmed Amount (DA)", readonly=True, copy=False, groups=PAY_LINE_GROUPS)

    _count_positive = models.Constraint("CHECK(count > 0)", "A mission counts at least one work.")

    @api.depends("kind", "domain_group", "count", "state", "confirmed_amount")
    def _compute_amount(self):
        Rate = self.env["his.acad.mission.rate"]
        for mission in self:
            if mission.state == "confirmed":
                mission.amount = mission.sudo().confirmed_amount
                continue
            ready = mission.kind and (mission.domain_group or mission.kind in JURY_KINDS)
            mission.amount = Rate._his_amount(mission.kind, mission.domain_group, mission.count) if ready else 0

    def _his_check_kind(self):
        if self.env.su:
            return
        user = self.env.user
        for mission in self:
            key = "quality" if mission.kind in QUALITY_KINDS else "pfe"
            if not user.has_group(f"his_hr_academic.group_acad_{key}"):
                raise AccessError(
                    _("Quality Assurance enters the internship reports, the PFE manager every other mission.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any(MISSION_PROTECTED & set(vals) for vals in vals_list):
            raise AccessError(_("A mission is confirmed with its button."))
        missions = super().create(vals_list)
        missions._his_check_kind()
        if not self.env.su and any(m.state != "draft" or m.confirmed_amount for m in missions.sudo()):
            raise AccessError(_("A mission is confirmed with its button."))
        check_payee(missions.person_id)
        return missions

    def write(self, vals):
        if not self.env.su:
            if MISSION_PROTECTED & set(vals):
                raise AccessError(_("A mission is confirmed with its button."))
            if self.filtered(lambda m: m.state == "confirmed"):
                raise UserError(_("A confirmed mission is not changed."))
            self._his_check_kind()
        res = super().write(vals)
        if "kind" in vals:
            self._his_check_kind()
        if "person_id" in vals:
            check_payee(self.person_id)
        return res

    def action_his_confirm(self):
        self.check_access("write")
        self._his_check_kind()
        check_payee(self.person_id)
        from .his_acad_pay import TABLE_DONE  # import circulaire au chargement

        for mission in self.sudo():
            # A mission confirmed after its pay table would never be paid (review 6.4 I3).
            if (
                self.env["his.acad.pay.run"]
                .sudo()
                .search_count(
                    [
                        ("semester_id", "=", mission.semester_id.id),
                        ("company_id", "=", mission.company_id.id),
                        ("state", "in", TABLE_DONE),
                    ],
                    limit=1,
                )
            ):
                raise UserError(_("The pay table of this semester is already generated: ask Faculty Affairs."))
            if not mission.domain_group and mission.kind not in JURY_KINDS:
                raise UserError(_("Give the domain group of the supervised work."))
            mission.write({"confirmed_amount": mission.amount, "state": "confirmed"})
            self.env["his.acad.step"]._his_log(mission, "Mission confirmed")
