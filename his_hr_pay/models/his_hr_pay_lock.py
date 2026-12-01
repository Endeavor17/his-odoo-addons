"""Un mois de paie verrouille refuse les changements faits par une personne
sur ce que la feuille lit (regle 7 du plan). Les traitements systeme (sudo :
import des pointages, reconstruction) passent : leur effet part en rappel."""

from odoo import api, models


def _check(records, date_of):
    Sheet = records.env["his.hr.pay.sheet"]
    if records.env.su or not records:
        return
    for record in records:
        first, last = date_of(record)
        if first:
            Sheet._his_check_pay_lock(record.employee_id.company_id, first, last or first)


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
        self._his_pay_lock()
        res = super().write(vals)
        if {"request_date_from", "request_date_to", "date_from", "date_to", "employee_id"} & vals.keys():
            self._his_pay_lock()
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


class HrAttendanceOvertimeLine(models.Model):
    _inherit = "hr.attendance.overtime.line"

    def _his_pay_lock(self):
        _check(self, lambda line: (line.date, line.date))

    def write(self, vals):
        self._his_pay_lock()
        return super().write(vals)

    def unlink(self):
        self._his_pay_lock()
        return super().unlink()


class HisHrTimeAnomaly(models.Model):
    _inherit = "his.hr.time.anomaly"

    def _his_pay_lock(self):
        _check(self, lambda a: (a.work_date, a.work_date))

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
        # Un mois verrouille ne change plus d'anomalies d'office.
        Sheet = self.env["his.hr.pay.sheet"]
        if Sheet._his_locked_months(self.env["res.company"].sudo().search([]), work_date, work_date):
            return self.browse()
        return super()._his_match_day(work_date, employees, alert)
