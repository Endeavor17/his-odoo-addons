from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

TRACK_FLAGS = {"his_academic", "his_staff"}
# Ce que les Affaires professorales ecrivent sur un appel (en sudo : le coeur lit des
# champs reserves, alias et interviewers). Jamais l'alias : il porterait des interviewers.
FA_CALL_FIELDS = {"name", "his_academic", "description", "no_of_recruitment", "department_id", "active"}


class HrJob(models.Model):
    _inherit = "hr.job"

    his_academic = fields.Boolean(
        string="Academic Recruitment", help="Teaching call: applicants follow the academic track (process 01)."
    )

    @api.constrains("his_academic", "his_staff")
    def _check_one_track(self):
        if self.filtered(lambda j: j.his_academic and j.his_staff):
            raise ValidationError(_("A job is either a teaching call or a staff job, not both."))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            if any(v.get("interviewer_ids") for v in vals_list):
                self._his_acad_check_interviewers()
            # Le coeur cree l'alias de courriel du poste (champ reserve aux administrateurs) :
            # les Affaires professorales creent un appel academique en sudo, champs listes seulement.
            if self._his_acad_fa_only():
                if any(not v.get("his_academic") or set(v) - FA_CALL_FIELDS for v in vals_list):
                    raise AccessError(_("Faculty Affairs create teaching calls with their main fields only."))
                return super(HrJob, self.sudo()).create(vals_list).with_env(self.env)
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and self._his_acad_fa_only():
            pool = self.env.ref("his_hr_academic.job_acad_pool", raise_if_not_found=False)
            if (
                self.filtered(lambda j: not j.his_academic or j == pool)
                or set(vals) - FA_CALL_FIELDS
                or "his_academic" in vals
            ):
                raise AccessError(_("Faculty Affairs change the main fields of their teaching calls only."))
            return super(HrJob, self.sudo()).write(vals)
        if not self.env.su:
            if "interviewer_ids" in vals:
                self._his_acad_check_interviewers()
            # Basculer un poste de piste ferait passer ses candidats d'un perimetre a l'autre.
            if TRACK_FLAGS & set(vals) and self.env["hr.applicant"].sudo().with_context(active_test=False).search_count(
                [("job_id", "in", self.ids)], limit=1
            ):
                raise UserError(_("This job already has applications: its recruitment track cannot change."))
        return super().write(vals)

    def _his_acad_fa_only(self):
        user = self.env.user
        return user.has_group("his_hr_academic.group_acad_hr") and not user.has_group(
            "hr_recruitment.group_hr_recruitment_user"
        )

    def _his_acad_check_interviewers(self):
        # Le coeur ajoute les interviewers au groupe d'interviewer en sudo : hors du role par poste.
        if not self.env.user.has_group("hr_recruitment.group_hr_recruitment_user"):
            raise AccessError(_("Only recruitment officers choose the interviewers."))
