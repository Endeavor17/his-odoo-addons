"""Un mois de paie verrouille (regle 7 du plan) :
- refuse les changements faits par une personne sur ce que la feuille lit ;
- n'est pas modifie par les traitements systeme : les pointages arrives
  pendant le verrou ne refont pas les presences, le recontrole saute ses
  jours, les heures supplementaires gardent leur statut quand le coeur les
  recree, la pre-approbation ne les touche pas. Tout est repris a la
  reouverture par la direction RH."""

from datetime import timedelta

from odoo import _, api, models

# Champs d'un conge qui en changent le decompte sur la paie.
_LEAVE_DECISION = {
    "state",
    "holiday_status_id",
    "employee_id",
    "request_unit_half",
    "request_unit_hours",
    "request_date_from_period",
    "request_date_to_period",
    "request_hour_from",
    "request_hour_to",
}
_LEAVE_DATES = {"request_date_from", "request_date_to", "date_from", "date_to"}
_RECOMPUTE = "his_overtime_recompute"


def _recomputing(env):
    """Le recalcul du coeur (en sudo) ; la cle seule, posee par un appel RPC, n'ouvre rien."""
    return env.su and env.context.get(_RECOMPUTE)


def _locked(company, day):
    return bool(day) and bool(company.env["his.hr.pay.sheet"]._his_locked_months(company, day, day))


def _check(records, date_of):
    Sheet = records.env["his.hr.pay.sheet"]
    if records.env.su or not records:
        return
    for record in records:
        first, last = date_of(record)
        if first:
            Sheet._his_check_pay_lock(record.employee_id.company_id, first, last or first)


def _days(first, last):
    if not first:
        return set()
    return {first + timedelta(days=i) for i in range(((last or first) - first).days + 1)}


class HrLeave(models.Model):
    _inherit = "hr.leave"

    def _his_pay_lock(self):
        _check(self, lambda lv: (lv.request_date_from, lv.request_date_to))

    @api.model_create_multi
    def create(self, vals_list):
        leaves = super().create(vals_list)
        leaves._his_pay_lock()
        return leaves

    def write(self, vals):
        if self.env.su:
            return super().write(vals)
        if _LEAVE_DECISION & vals.keys():
            self._his_pay_lock()
        before = {lv.id: _days(lv.request_date_from, lv.request_date_to) for lv in self}
        res = super().write(vals)
        if _LEAVE_DATES & vals.keys():
            # Seuls les jours ajoutes ou retires comptent : prolonger un long
            # arret ne touche pas au mois deja verrouille.
            Sheet = self.env["his.hr.pay.sheet"]
            for leave in self:
                for day in sorted(before[leave.id] ^ _days(leave.request_date_from, leave.request_date_to)):
                    Sheet._his_check_pay_lock(leave.employee_id.company_id, day, day)
        return res

    def unlink(self):
        self._his_pay_lock()
        return super().unlink()

    def action_approve(self, check_state=True):
        self._his_pay_lock()
        return super().action_approve(check_state=check_state)

    def action_refuse(self):
        self._his_pay_lock()
        return super().action_refuse()

    def _force_cancel(self, *args, **kwargs):
        # Le coeur annule en sudo : le mois verrouille se controle avant.
        self._his_pay_lock()
        return super()._force_cancel(*args, **kwargs)


class HrAttendance(models.Model):
    _inherit = "hr.attendance"

    def _his_pay_lock(self):
        _check(self, lambda att: (att.date, att.date))

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._his_pay_lock()
        return records

    def write(self, vals):
        self._his_pay_lock()
        res = super().write(vals)
        self._his_pay_lock()
        return res

    def unlink(self):
        self._his_pay_lock()
        return super().unlink()

    def _update_overtime(self, attendance_domain=None):
        """Le coeur efface et recree toutes les heures supplementaires de la
        semaine : celles d'un mois verrouille retrouvent leur statut."""
        if not attendance_domain:
            attendance_domain = self._get_overtimes_to_update_domain()
        Line = self.env["hr.attendance.overtime.line"].sudo().with_context(**{_RECOMPUTE: True})
        overtime_domain = self._get_overtime_domain_from_attendance_domain(attendance_domain)
        kept = {}
        for line in Line.search(overtime_domain)._his_locked_lines():
            key = (line.employee_id.id, line.date)
            # Un jour approuve le reste, meme s'il avait aussi une ligne a approuver.
            if kept.get(key) != "approved":
                kept[key] = line.status
        res = super(HrAttendance, self.with_context(**{_RECOMPUTE: True}))._update_overtime(attendance_domain)
        if kept:
            for line in Line.search(overtime_domain)._his_locked_lines():
                status = kept.get((line.employee_id.id, line.date))
                if status and line.status != status:
                    line.status = status
        return res


class HrAttendanceOvertimeLine(models.Model):
    _inherit = "hr.attendance.overtime.line"

    def _his_locked_lines(self):
        return self.filtered(lambda line: _locked(line.employee_id.company_id, line.date))

    def _his_pay_lock(self):
        _check(self, lambda line: (line.date, line.date))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        if not _recomputing(self.env):
            lines._his_pay_lock()
        return lines

    def write(self, vals):
        if _recomputing(self.env):
            return super().write(vals)
        if self.env.su and set(vals) <= {"status", "manual_duration", "his_recovered_hours"}:
            # Decision d'une semaine rejouee par le systeme : jamais sur un mois verrouille.
            return super(HrAttendanceOvertimeLine, self - self._his_locked_lines()).write(vals)
        self._his_pay_lock()
        return super().write(vals)

    def unlink(self):
        if not _recomputing(self.env):
            self._his_pay_lock()
        return super().unlink()


class HisHrPunch(models.Model):
    _inherit = "his.hr.punch"

    @api.model
    def _his_rebuild_attendances(self, pairs):
        # Les pointages d'un mois verrouille sont gardes ; la reouverture les reprend.
        return super()._his_rebuild_attendances({(emp, day) for emp, day in pairs if not _locked(emp.company_id, day)})


class HisHrTimeAnomaly(models.Model):
    _inherit = "his.hr.time.anomaly"

    def _his_pay_lock(self):
        _check(self, lambda a: (a.work_date, a.work_date))

    @api.model_create_multi
    def create(self, vals_list):
        anomalies = super().create(vals_list)
        anomalies._his_pay_lock()
        return anomalies

    def write(self, vals):
        self._his_pay_lock()
        return super().write(vals)

    def action_his_justify(self, reason, note=False, file=False, filename=False):
        self._his_pay_lock()
        return super().action_his_justify(reason, note, file, filename)

    def action_his_accept(self):
        self._his_pay_lock()
        return super().action_his_accept()

    def action_his_refuse(self):
        self._his_pay_lock()
        return super().action_his_refuse()

    @api.model
    def _his_match_day(self, work_date, employees=None, alert=True):
        """Un mois verrouille ne change plus d'anomalies d'office ; les autres
        societes continuent."""
        companies = self.env["res.company"].sudo().search([])
        locked = self.env["his.hr.pay.sheet"]._his_locked_months(companies, work_date, work_date).company_id
        if not locked:
            return super()._his_match_day(work_date, employees, alert)
        pool = employees if employees is not None else self.env["hr.employee"].sudo().search([])
        pool = pool.filtered(lambda e: e.company_id not in locked)
        if not pool:
            return self.browse()
        return super()._his_match_day(work_date, pool, alert)


class HisHrOvertimeWeek(models.Model):
    _inherit = "his.hr.overtime.week"

    def _his_locked_days(self):
        """Les jours des lignes de la semaine qui tombent dans un mois verrouille."""
        self.ensure_one()
        return {d for d in self._his_lines().mapped("date") if _locked(self.employee_id.company_id, d)}

    def _his_check_pay_lock(self):
        # Valider une semaine changerait ce que la feuille verrouillee a lu, ligne par ligne :
        # une semaine a cheval dont les heures tombent dans le mois ouvert se valide.
        Sheet = self.env["his.hr.pay.sheet"]
        for week in self.sudo():
            for day in sorted(week._his_locked_days()):
                Sheet.with_env(self.env)._his_check_pay_lock(week.employee_id.company_id, day, day)
        return super()._his_check_pay_lock()

    def _his_blocked(self):
        if self._his_locked_days():
            return _("Its payroll month is locked.")
        return super()._his_blocked()


class HrLeaveAllocation(models.Model):
    _inherit = "hr.leave.allocation"

    def _his_check_paid_month(self, day):
        # Payer dans un mois verrouille : les heures n'iraient sur aucune feuille.
        for credit in self.sudo():
            self.env["his.hr.pay.sheet"]._his_check_pay_lock(credit.employee_id.company_id, day, day)
        return super()._his_check_paid_month(day)
