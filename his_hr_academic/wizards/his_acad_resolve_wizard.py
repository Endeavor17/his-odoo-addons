from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

from ..models.his_acad_need import check_group


class HisAcadResolveWizard(models.TransientModel):
    """R5-7: Faculty Affairs name the teacher of an FLP row Odoo could not match; the choice is
    kept for that HIS_ID and the row applied again."""

    _name = "his.acad.resolve.wizard"
    _description = "Choose the Teacher of an FLP Row"

    import_id = fields.Many2one("his.acad.import", required=True, ondelete="cascade")
    person_id = fields.Many2one(
        "his.person", string="Teacher", required=True, domain=[("type_personne", "=", "enseignant")]
    )

    def action_confirm(self):
        self.ensure_one()
        check_group(self.env, "hr")
        row = self.import_id.sudo()
        if row.source != "flp" or row.state != "review":
            raise UserError(_("Only an FLP row waiting for a person is resolved here."))
        if self.person_id.sudo().type_personne != "enseignant":
            raise AccessError(_("Choose a teacher."))
        row.write({"resolution": {"person_id": self.person_id.id}, "state": "received", "message": False})
        row._his_apply()
        return {"type": "ir.actions.act_window_close"}
