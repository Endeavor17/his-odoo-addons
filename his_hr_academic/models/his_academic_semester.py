from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .his_acad_need import check_group


class HisAcademicSemester(models.Model):
    _inherit = "his.academic.semester"

    # R5-6: the semester the FLP sheet's rows belong to (the sheet has no semester column).
    his_flp_current = fields.Boolean(
        string="Receives FLP Rows", copy=False, help="The FLP sheet's rows (Flipped courses) go to this semester."
    )
    _one_flp_semester = models.UniqueIndex("(his_flp_current) WHERE his_flp_current")
    # R6-2: the Registrar tab whose attendance rows belong to this semester (W3).
    his_acad_attendance_tab = fields.Char(
        string="Registrar Attendance Tab",
        copy=False,
        help="Tab name of the Registrar sheet, e.g. FALL 26 I COURSES TRACKING.",
    )
    # R7-1: the Faculty Affairs tab whose courses belong to this semester (W2).
    his_acad_catalogue_tab = fields.Char(
        string="Catalogue Tab",
        copy=False,
        help="Tab name of the Faculty Affairs sheet, e.g. SPRING27 I Teachers Final Affiliation.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        if any(vals.get("his_flp_current") for vals in vals_list):
            self.sudo().search([("his_flp_current", "=", True)]).his_flp_current = False
            self.env.flush_all()
        return super().create(vals_list)

    def write(self, vals):
        if vals.get("his_flp_current"):
            self[-1:]._his_only_flp_semester()
        return super().write(vals)

    def _his_only_flp_semester(self):
        if self:
            others = self.sudo().search([("his_flp_current", "=", True), ("id", "!=", self.id)])
            others.his_flp_current = False
            others.flush_recordset(["his_flp_current"])  # before the new tick, or the index refuses it

    def _his_next_semester(self):
        """R7-5: the first active semester starting after this one ends."""
        self.ensure_one()
        return self.sudo().search([("date_start", ">", self.date_end)], order="date_start", limit=1)

    def action_his_open_renewal(self):
        """10.1 (R7-5): a renewal survey for every teacher of the semester whose contract is signed
        or later (staff who teach too), mailed with the deadline. Pressing again adds only the
        teachers who have none."""
        from .his_acad_renewal import TAUGHT_STATES  # import circulaire au chargement

        check_group(self.env, "hr")
        self.ensure_one()
        if not self.renewal_deadline:
            raise UserError(_("Set the renewal deadline of the semester first."))
        nxt = self._his_next_semester()
        if not nxt:
            raise UserError(_("Create the next semester first: the renewal prepares it."))
        Renewal = self.env["his.acad.renewal"].sudo()
        contracts = (
            self.env["his.acad.contract"]
            .sudo()
            .search([("semester_id", "=", self.id), ("state", "in", TAUGHT_STATES)], order="id")
        )
        known = Renewal.search([("semester_id", "=", self.id)]).person_id
        new = Renewal
        for person in contracts.person_id - known:
            employee = contracts.filtered(lambda c, p=person: c.person_id == p)[:1].employee_id
            new |= Renewal.create(
                {
                    "person_id": person.id,
                    "employee_id": employee.id,
                    "semester_id": self.id,
                    "next_semester_id": nxt.id,
                }
            )
        for renewal in new:
            renewal.with_env(self.env)._his_log("Renewal survey sent")
        new._his_mail("mail_template_acad_renewal_open")
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "message": _("%s renewal survey(s) sent.", len(new)),
                "next": {"type": "ir.actions.act_window_close"},
            },
        }
