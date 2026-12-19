from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz
from odoo import fields, models
from odoo.tools.float_utils import float_compare, float_round


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    his_on_pay_sheet = fields.Boolean(
        related="version_id.his_on_pay_sheet", inherited=True, readonly=False, groups="hr.group_hr_user"
    )

    def _his_on_sheet(self, first, last):
        """Sous contrat pendant le mois et sur la feuille (pas les vacataires)."""
        self.ensure_one()
        version = self.sudo()._get_version(last)
        if not version.his_on_pay_sheet:
            return False
        start, end = version.contract_date_start, version.contract_date_end
        # Sans date de debut (dossier ancien) : sous contrat, comme le pointage.
        return (not start or start <= last) and (not end or end >= first)

    def _his_day_bounds(self, first, last):
        """[premier jour 0 h, lendemain du dernier 0 h[ en heure du salarie."""
        tz = pytz.timezone(self.sudo().resource_calendar_id.tz or self.tz or "Africa/Algiers")
        return (
            tz.localize(datetime.combine(first, time.min)),
            tz.localize(datetime.combine(last + timedelta(days=1), time.min)),
        )

    def _his_working_days(self, first, last, public_holidays_off):
        if last < first:
            return 0.0
        start, stop = self._his_day_bounds(first, last)
        if public_holidays_off:
            # Seuls les jours feries (sans ressource) sont deduits, pas les conges.
            data = self.sudo()._get_work_days_data_batch(
                start, stop, domain=[("time_type", "=", "leave"), ("resource_id", "=", False)]
            )
        else:
            data = self.sudo()._get_work_days_data_batch(start, stop, compute_leaves=False)
        return data[self.id]["days"]

    def _his_leave_days(self, leave, first, last):
        """Jours d'un conge a l'interieur du mois (regle 2 du plan) : ceux de
        l'element (jours calendaires pour les types concernes) et les jours
        ouvres qu'il retire des jours travailles (unites differentes)."""
        leave_type = leave.holiday_status_id
        a, b = max(leave.request_date_from, first), min(leave.request_date_to, last)
        if b < a:
            return 0.0, 0.0
        workdays = self._his_working_days(a, b, public_holidays_off=True)
        if leave_type.his_calendar_days:
            days = {a + timedelta(days=i) for i in range((b - a).days + 1)}
            if not leave_type.include_public_holidays_in_duration:
                days -= leave._his_public_holidays(a, b)
            count = float(len(days))
        else:
            count = workdays
        if leave.request_unit_half:
            half = 0.5 * (a == leave.request_date_from and leave.request_date_from_period == "pm")
            half += 0.5 * (b == leave.request_date_to and leave.request_date_to_period == "am")
            count, workdays = count - half, workdays - half
        return max(0.0, count), max(0.0, workdays)

    def _his_unused_recovery(self, first, last, quantities):
        """Recuperation non prise, payee sur decision de la direction (02c Δ5-Δ6), par origine."""
        ref = self.env.ref
        items = {
            "overtime": ref("his_hr_pay.item_recovery_unused_overtime"),
            "rest_day": ref("his_hr_pay.item_recovery_unused_rest"),
        }
        for credit in (
            self.env["hr.leave.allocation"]
            .sudo()
            .search(
                [
                    ("employee_id", "=", self.id),
                    ("holiday_status_id", "=", ref("his_hr_time.leave_type_recovery").id),
                    ("state", "=", "validate"),
                    ("his_derogation", "=", "paid"),
                    ("his_paid_date", ">=", first),
                    ("his_paid_date", "<=", last),
                ]
            )
        ):
            if credit.his_origin in items and float_compare(credit.his_paid_hours, 0, 2) > 0:
                quantities[items[credit.his_origin]] += credit.his_paid_hours

    def _his_pay_quantities(self, first, last):
        """Quantites du mois par element de paie, et les taux d'heures
        supplementaires sans element (a signaler)."""
        self.ensure_one()
        emp = self.sudo()
        ref = self.env.ref
        quantities = defaultdict(float)
        leave_days = absence_days = 0.0
        unitemised = self.env["hr.leave"]

        recovery = ref("his_hr_time.leave_type_recovery")
        for leave in (
            self.env["hr.leave"]
            .sudo()
            .search(
                [
                    ("employee_id", "=", emp.id),
                    ("state", "=", "validate"),
                    ("request_date_from", "<=", last),
                    ("request_date_to", ">=", first),
                    # Une recuperation est du travail deja fait : comptee comme travaillee (02c).
                    ("holiday_status_id", "!=", recovery.id),
                ]
            )
        ):
            item = leave.holiday_status_id.his_pay_item_id
            if not item:
                unitemised |= leave
            if leave.holiday_status_id.request_unit == "hour" or leave.request_unit_hours:
                if item and first <= leave.request_date_from <= last:
                    quantities[item] += leave.number_of_hours
                continue
            days, workdays = emp._his_leave_days(leave, first, last)
            # Sans element : les jours restent retires des jours travailles, et c'est signale.
            if item:
                quantities[item] += days
            leave_days += workdays

        day_minutes = (emp.resource_calendar_id.hours_per_day or 8.0) * 60
        for anomaly in (
            self.env["his.hr.time.anomaly"]
            .sudo()
            .search([("employee_id", "=", emp.id), ("work_date", ">=", first), ("work_date", "<=", last)])
        ):
            if anomaly.kind == "absence":
                if anomaly.state == "accepted":
                    item = anomaly.reason_id.his_pay_item_id or ref("his_hr_pay.item_absence_unpaid")
                elif anomaly.state in ("unjustified", "refused"):
                    item = ref("his_hr_pay.item_absence_unjustified")
                else:
                    continue
                days = float_round(anomaly.minutes / day_minutes * 2, 0, rounding_method="HALF-UP") / 2
                quantities[item] += days
                absence_days += days
            elif anomaly.kind in ("late", "early") and anomaly.state in ("unjustified", "refused"):
                quantities[ref("his_hr_pay.item_late_minutes")] += anomaly.minutes

        missing_rates = set()
        items = self.env["his.hr.pay.item"].sudo().search([("overtime_rate", ">", 0)])
        for line in (
            self.env["hr.attendance.overtime.line"]
            .sudo()
            .search(
                [
                    ("employee_id", "=", emp.id),
                    ("status", "=", "approved"),
                    ("date", ">=", first),
                    ("date", "<=", last),
                    ("amount_rate", ">", 0),  # heures a recuperer (regle non payee) : hors paie
                ]
            )
        ):
            item = items.filtered(lambda i, line=line: float_compare(i.overtime_rate, line.amount_rate, 2) == 0)[:1]
            paid = line.manual_duration - line.his_recovered_hours  # le reste est recupere en repos (02b)
            if float_compare(paid, 0, 2) <= 0:
                continue
            if item:
                quantities[item] += paid
            else:
                missing_rates.add(line.amount_rate)

        self._his_unused_recovery(first, last, quantities)

        version = emp._get_version(last)
        start = max(first, version.contract_date_start or first)
        end = min(last, version.contract_date_end or last)
        # Sans horaire (point a verifier sur la feuille) : pas de jours travailles calcules.
        scheduled = emp._his_working_days(start, end, public_holidays_off=True) if version.resource_calendar_id else 0.0
        quantities[ref("his_hr_pay.item_worked_days")] = max(0.0, scheduled - leave_days - absence_days)
        return (
            {item: qty for item, qty in quantities.items() if float_compare(qty, 0, 2)},
            missing_rates,
            unitemised,
        )
