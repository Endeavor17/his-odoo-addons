from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from ..models.his_acad_attestation import SIGNED_CONTRACT_STATES
from ..models.his_acad_need import check_group
from ..models.his_person import TEACHER_TYPES


class HisAcadAttestationGenerate(models.TransientModel):
    """R8-6: generates the attestations of a year, for the teachers named or, when none is
    named, for every teacher with something to attest and no live attestation."""

    _name = "his.acad.attestation.generate"
    _description = "Generate Attestations"

    academic_year = fields.Char(required=True, default=lambda self: self._default_year())
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    # One teacher or all: Faculty Affairs have no read on persons, which a many2many needs.
    person_id = fields.Many2one(
        "his.person",
        string="Teacher",
        domain=[("type_personne", "in", TEACHER_TYPES)],
        help="Leave empty to generate for every teacher of the year who has none yet.",
    )

    @api.model
    def _default_year(self):
        semester = self.env["his.academic.semester"].sudo().search([], order="date_start desc", limit=1)
        return semester.academic_year

    def action_generate(self):
        self.ensure_one()
        check_group(self.env, "hr")
        Attestation = self.env["his.acad.attestation"].sudo()
        year, company = (self.academic_year or "").strip(), self.company_id
        if company not in self.env.user.company_ids:
            raise AccessError(_("You do not work for this company."))
        persons = self.sudo().person_id
        named = bool(persons)
        if not named:
            persons = (
                self.env["his.acad.contract"]
                .sudo()
                .search(
                    [
                        ("state", "in", SIGNED_CONTRACT_STATES),
                        ("company_id", "=", company.id),
                        ("semester_id.academic_year", "=", year),
                    ]
                )
                .person_id
            ) | (
                self.env["his.acad.mission"]
                .sudo()
                .search(
                    [
                        ("state", "=", "confirmed"),
                        ("company_id", "=", company.id),
                        ("semester_id.academic_year", "=", year),
                    ]
                )
                .person_id
            )
        live = Attestation.search(
            [
                ("person_id", "in", persons.ids),
                ("academic_year", "=", year),
                ("company_id", "=", company.id),
                ("state", "!=", "cancelled"),
            ]
        )
        if named and live:
            raise UserError(
                _(
                    "%(names)s already has an attestation for %(year)s: regenerate it or cancel it first.",
                    names=", ".join(live.person_id.mapped("name")),
                    year=year,
                )
            )
        created, empty = Attestation, []
        for person in persons - live.person_id:
            lines, missions = Attestation._his_sources(person, year, company)
            if not (lines or missions):
                empty.append(person.name)
                continue
            # No English "created" note in the chatter: the step log says it (as for renewals, PR 7).
            attestation = Attestation.with_context(mail_create_nolog=True).create(
                {"person_id": person.id, "academic_year": year, "company_id": company.id}
            )
            attestation._his_snapshot()
            if named:
                attestation._his_render_files()
            else:
                # A whole year: LibreOffice runs in the cron, the request would time out (review 8.2 I2).
                attestation.files_pending = True
            attestation.with_env(self.env)._his_log("Attestation generated")
            created |= attestation
        if named and empty:
            raise UserError(_("Nothing to attest for %(names)s in %(year)s.", names=", ".join(empty), year=year))
        return {
            "type": "ir.actions.act_window",
            "name": _("Attestations"),
            "res_model": "his.acad.attestation",
            "view_mode": "list,form",
            "domain": [("id", "in", created.ids)],
        }
