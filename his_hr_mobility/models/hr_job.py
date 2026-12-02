from dateutil.relativedelta import relativedelta
from odoo import api, fields, models
from odoo.addons.his_hr_training.models.common import param

OPEN_REQUEST_STATES = ("draft", "interest", "study", "opinions", "proposal", "director", "approved", "signed")


class HrJob(models.Model):
    _inherit = "hr.job"

    his_suggestion_ids = fields.One2many(
        "his.hr.mobility.suggestion", "job_id", string="Internal Suggestions", groups="his_hr_dossier.group_hr_talent"
    )
    his_no_skills_notice = fields.Boolean(compute="_compute_his_no_skills_notice")

    def _compute_his_no_skills_notice(self):
        for job in self:
            job.his_no_skills_notice = not job.current_job_skill_ids

    def _his_required_levels(self):
        self.ensure_one()
        return {s.skill_id: s.level_progress for s in self.sudo().current_job_skill_ids}

    def _his_matching_score(self, employee, required=None):
        """La formule de hr_recruitment_skills sans le diplome : chaque niveau
        compte jusqu'au double de l'exigence, sur la somme des exigences."""
        self.ensure_one()
        required = self._his_required_levels() if required is None else required
        total = sum(required.values())
        if not total:
            return 0
        got = sum(
            min(s.level_progress, 2 * required[s.skill_id])
            for s in employee.sudo().current_employee_skill_ids
            if s.skill_id in required
        )
        return round(got / total * 100)

    def _his_refresh_suggestions(self):
        """Note les salaries actifs contre les competences du poste et garde ceux
        au-dessus du seuil. Une suggestion ecartee le reste. Rend le nombre de
        nouvelles suggestions ; Talent recoit une tache quand il y en a."""
        threshold = param(self.env, "mobility_match_threshold", 60)
        Suggestion = self.env["his.hr.mobility.suggestion"].sudo()
        Request = self.env["his.hr.mobility.request"].sudo()
        today = fields.Date.context_today(self)
        created = 0
        for job in self.sudo():
            required = job._his_required_levels()
            if not required:
                continue
            busy = Request.search([("target_job_id", "=", job.id), ("state", "in", OPEN_REQUEST_STATES)]).employee_id
            wanted = self.env["hr.skill"].browse([skill.id for skill in required])
            existing = {s.employee_id: s for s in Suggestion.search([("job_id", "=", job.id)])}
            new = 0
            domain = [("company_id", "=", job.company_id.id)] if job.company_id else []
            for emp in self.env["hr.employee"].sudo().search(domain):
                if emp.job_id == job or emp in busy:
                    continue
                skills = emp.current_employee_skill_ids.skill_id
                if not skills & wanted:
                    continue
                score = job._his_matching_score(emp, required)
                sugg = existing.get(emp)
                if score < threshold:
                    # Tombee sous le seuil : elle quitte la liste, sauf si Talent l'a deja traitee.
                    if sugg and sugg.state == "suggested":
                        sugg.unlink()
                    continue
                first = emp._get_first_contract_date()
                delta = relativedelta(today, first) if first and first <= today else None
                vals = {
                    "score": score,
                    "matching_skill_ids": [(6, 0, (skills & wanted).ids)],
                    "missing_skill_ids": [(6, 0, (wanted - skills).ids)],
                    "seniority_months": delta.years * 12 + delta.months if delta else 0,
                }
                if sugg:
                    if sugg.state == "suggested":
                        sugg.write(vals)
                else:
                    Suggestion.create(dict(vals, job_id=job.id, employee_id=emp.id))
                    new += 1
            if new:
                talent = (job.company_id or self.env.company)._his_hr_user("talent")
                job.activity_schedule(
                    "mail.mail_activity_data_todo",
                    summary=talent._his_lang_env()._(
                        "%(count)s internal suggestion(s) for the position %(job)s", count=new, job=job.name
                    ),
                    user_id=talent.id,
                )
            created += new
        return created

    @api.model
    def _his_cron_suggestions(self):
        """Chaque nuit, les postes du personnel encore ouverts."""
        self.sudo().search([("his_staff", "=", True), ("no_of_recruitment", ">", 0)])._his_refresh_suggestions()
