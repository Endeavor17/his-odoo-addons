import logging
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
from odoo import _, api, fields, models
from odoo.exceptions import AccessError

_logger = logging.getLogger(__name__)


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    his_annual_accruing = fields.Float(
        string="Annual Leave Accruing",
        compute="_compute_his_annual_accruing",
        groups="hr.group_hr_user,his_hr_leave.group_hr_employee",
        help="Earned in the current reference year, usable from the next 1 July.",
    )

    his_fitness = fields.Selection(
        [("fit", "Fit"), ("fit_restricted", "Fit With Restrictions"), ("unfit", "Unfit")],
        string="Fitness for Work",
        compute="_compute_his_fitness",
        groups="his_hr_dossier.group_hr_team_manager,hr.group_hr_user",
    )
    his_fitness_date = fields.Date(
        string="Fitness Checked On",
        compute="_compute_his_fitness",
        groups="his_hr_dossier.group_hr_team_manager,hr.group_hr_user",
    )

    @api.depends_context("uid")
    def _compute_his_fitness(self):
        """La RH pour tous ; une responsable pour son equipe seulement (comme le profil public)."""
        Visit = self.env["his.hr.medical.visit"].sudo()
        user = self.env.user
        everyone = self.env.su or user.has_group("hr.group_hr_user")
        me = user.employee_ids
        team = self.sudo().search([("id", "child_of", me.ids)]) - me if me and not everyone else self.browse()
        for emp in self:
            visit = Visit.browse()
            if everyone or emp.id in team.ids:
                visit = Visit.search([("employee_id", "=", emp.id), ("result", "!=", False)], limit=1)
            emp.his_fitness = visit.result
            emp.his_fitness_date = visit.date

    # --- Droit annuel (Loi 90-11 art. 41) : 2,5 jours par mois, 30 au plus --

    @api.model
    def _his_reference_period(self, on_date):
        month = int(self.env["ir.config_parameter"].sudo().get_param("his_hr.leave_reference_month", 7) or 7)
        year = on_date.year if on_date.month >= month else on_date.year - 1
        start = date(year, month, 1)
        return start, start + relativedelta(years=1) - timedelta(days=1)

    def _his_non_accruing_days(self, date_from, date_to):
        """Jours qui n'ouvrent pas droit au conge annuel (conge sans solde ici ;
        le pointage ajoute les absences injustifiees)."""
        self.ensure_one()
        leaves = (
            self.env["hr.leave"]
            .sudo()
            .search(
                [
                    ("employee_id", "=", self.id),
                    ("state", "=", "validate"),
                    ("holiday_status_id.his_non_accruing", "=", True),
                    ("request_date_from", "<=", date_to),
                    ("request_date_to", ">=", date_from),
                ]
            )
        )
        return float(
            sum((min(lv.request_date_to, date_to) - max(lv.request_date_from, date_from)).days + 1 for lv in leaves)
        )

    def _his_entitlement(self, date_from, date_to):
        """30 jours x jours ouvrant droit / longueur de l'annee de reference,
        arrondi a la demi-journee."""
        self.ensure_one()
        emp = self.sudo()
        # Enseignant a l'heure : aucun conge acquis. Statut du jour, pas de la periode :
        # un salarie garde son type de contrat quand il enseigne (spec 7.2), le cas est rare.
        if emp.his_is_vacataire:
            return 0.0
        start = max(date_from, emp.contract_date_start or date_from)
        end = min(date_to, emp.contract_date_end or date_to)
        if end < start:
            return 0.0
        eligible = (end - start).days + 1 - self._his_non_accruing_days(start, end)
        period_start, period_end = self._his_reference_period(date_from)
        full_year = (period_end - period_start).days + 1
        return min(30.0, round(30 * max(0.0, eligible) / full_year * 2) / 2)

    def _compute_his_annual_accruing(self):
        today = fields.Date.context_today(self)
        for emp in self:
            start, _end = emp._his_reference_period(today)
            emp.his_annual_accruing = emp._his_entitlement(start, today)

    @api.model
    def _cron_his_annual_allocation(self, today=None):
        """Chaque 1er juillet : le droit de l'annee de reference ecoulee,
        utilisable jusqu'au 30 juin suivant (pas de report au-dela)."""
        today = today or fields.Date.context_today(self)
        start, end = self._his_reference_period(today)
        if today.month != start.month:
            return
        prev_start = start - relativedelta(years=1)
        prev_end = start - timedelta(days=1)
        annual = self.env.ref("his_hr_leave.leave_type_annual")
        Allocation = self.env["hr.leave.allocation"].sudo()
        for emp in self.sudo().search([]):
            if Allocation.search_count(
                [("employee_id", "=", emp.id), ("holiday_status_id", "=", annual.id), ("date_from", "=", start)]
            ):
                continue
            days = emp._his_entitlement(prev_start, prev_end)
            if days <= 0:
                continue
            allocation = Allocation.create(
                {
                    "name": _("Annual leave %(start)s - %(end)s", start=prev_start.year, end=prev_end.year),
                    "employee_id": emp.id,
                    "holiday_status_id": annual.id,
                    "number_of_days": days,
                    "date_from": start,
                    "date_to": end,
                }
            )
            allocation.action_approve()

    def _his_ensure_user(self):
        """Le compte du salarie : identifiant = courriel pro, sinon matricule.

        Rend (utilisateur, False) ou (vide, motif). Un salarie qui a deja un
        compte le garde, sans motif."""
        self.ensure_one()
        emp = self.sudo()
        Users = self.env["res.users"].sudo()
        if emp.user_id:
            return emp.user_id, False
        login = (emp.work_email or emp.matricule_institutionnel or "").strip()
        if not login:
            return Users, "no email and no matricule"
        if Users.with_context(active_test=False).search_count([("login", "=", login)]):
            return Users, "login %s already used" % login
        user = Users.with_context(no_reset_password=True).create(
            {
                "name": emp.name,
                "login": login,
                "email": emp.work_email or False,
                "company_id": emp.company_id.id,
                "company_ids": [(6, 0, emp.company_id.ids)],
                "group_ids": [(6, 0, self.env.ref("base.group_user").ids)],
            }
        )
        emp.user_id = user
        if emp.work_email:
            try:
                user.action_reset_password()
            except Exception:  # pylint: disable=broad-exception-caught
                # Pas de serveur de courriel : le compte reste, la fiche papier prend le relais.
                _logger.warning("Invitation not sent to %s", login, exc_info=True)
        return user, False

    def action_his_create_users(self):
        # Cree des comptes en sudo : reserve a l'Administration RH.
        if not self.env.user.has_group("his_hr_dossier.group_hr_admin"):
            raise AccessError(_("Only HR Administration creates employee accounts."))
        created, skipped = 0, []
        for emp in self:
            had = emp.sudo().user_id
            user, reason = emp._his_ensure_user()
            if reason:
                skipped.append("%s: %s" % (emp.name, reason))
            elif user and not had:
                created += 1
        message = _("%(count)s account(s) created.", count=created)
        if skipped:
            message += "\n" + _("Skipped:") + "\n" + "\n".join(skipped)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"title": _("Employee accounts"), "message": message, "sticky": bool(skipped)},
        }
