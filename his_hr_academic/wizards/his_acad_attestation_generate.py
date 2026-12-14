from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

from ..models.his_acad_attestation import CLOSED
from ..models.his_acad_need import check_group
from ..models.his_person import TEACHER_TYPES


class HisAcadAttestationGenerate(models.TransientModel):
    """5.1 on request: the attestation of the teacher who asked, for one company. Years Odoo
    does not know are added by hand on the attestation, so it is created even with no row."""

    _name = "his.acad.attestation.generate"
    _description = "Generate an Attestation"

    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    # Faculty Affairs have no read on persons, which a many2many needs: one teacher per request.
    person_id = fields.Many2one(
        "his.person", string="Teacher", required=True, domain=[("type_personne", "in", TEACHER_TYPES)]
    )

    def action_generate(self):
        self.ensure_one()
        check_group(self.env, "hr")
        company, person = self.company_id, self.sudo().person_id
        if company not in self.env.user.company_ids:
            raise AccessError(_("You do not work for this company."))
        # The teacher domain is a view domain only: never attest (nor read the file of) anyone else.
        if person.type_personne not in TEACHER_TYPES:
            raise UserError(_("%(name)s is not a teacher.", name=person.name))
        Attestation = self.env["his.acad.attestation"].sudo()
        if Attestation.search_count(
            [("person_id", "=", person.id), ("company_id", "=", company.id), ("state", "not in", CLOSED)]
        ):
            raise UserError(
                _("%(name)s already has an attestation in progress: finish or cancel it first.", name=person.name)
            )
        # No English "created" note in the chatter: the step log says it (as for renewals, PR 7).
        attestation = Attestation.with_context(mail_create_nolog=True).create(
            {"person_id": person.id, "company_id": company.id}
        )
        attestation._his_snapshot()
        attestation._his_render_files()
        attestation.with_env(self.env)._his_log("Attestation generated")
        return {
            "type": "ir.actions.act_window",
            "name": _("Attestation"),
            "res_model": "his.acad.attestation",
            "view_mode": "form",
            "res_id": attestation.id,
        }
