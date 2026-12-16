from odoo import _, fields, models
from odoo.exceptions import UserError

from ..models.his_acad_import import TEACHER_COLUMN
from ..models.his_acad_need import check_group
from ..models.his_person import own_persons


class HisAcadResolveWizard(models.TransientModel):
    """R5-7: Faculty Affairs name the teacher of an FLP row Odoo could not match; the choice is
    kept for that HIS_ID and the row applied again."""

    _name = "his.acad.resolve.wizard"
    _description = "Choose the Teacher of an FLP Row"

    import_id = fields.Many2one("his.acad.import", required=True, ondelete="cascade")
    person_id = fields.Many2one(
        "his.person", string="Teacher", required=True, domain=[("type_personne", "in", ("enseignant", "employe"))]
    )

    def action_confirm(self):
        self.ensure_one()
        check_group(self.env, "hr")
        row = self.import_id.sudo()
        if row.source not in TEACHER_COLUMN or row.state != "review" or not row.his_needs_person:
            raise UserError(_("Only a sheet row waiting for a person is resolved here."))
        if self.person_id.sudo().type_personne not in ("enseignant", "employe"):
            raise UserError(_("Choose a teacher."))
        if self.person_id in own_persons(self.env):  # the row feeds that teacher's pay
            raise UserError(_("You cannot name yourself on a sheet row: another Faculty Affairs officer does it."))
        name = " ".join(str((row.payload or {}).get(TEACHER_COLUMN[row.source]) or "").split())
        row.write({"resolution": {"person_id": self.person_id.id, "name": name}, "state": "received", "message": False})
        row._his_apply()
        if row.state != "applied":
            raise UserError(row.message or _("The row could not be applied."))
        return {"type": "ir.actions.act_window_close"}
