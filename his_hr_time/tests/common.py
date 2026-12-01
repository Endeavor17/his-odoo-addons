"""Le monde des tests pointage, le mardi 9 mars 2027 a 10 h : celui des conges,
l'horaire standard de la societe (lun-ven 8-12 / 13-17) en heure d'Alger, un identifiant ZKTeco pour la
salariee (1001) et l'enseignant (1002)."""

from datetime import date, datetime

import pytz
from odoo.addons.his_hr_leave.tests.common import HisLeaveCase
from odoo.tests.common import freeze_time

TZ = pytz.timezone("Africa/Algiers")
MONDAY = date(2027, 3, 8)
# Le lendemain matin : lundi est passe (controle a l'import), samedi a venir.
NOW = "2027-03-09 10:00:00"


def utc(*args):
    """Une heure locale d'Alger, en UTC naif comme l'ORM la stocke."""
    return TZ.localize(datetime(*args)).astimezone(pytz.utc).replace(tzinfo=None)


class HisTimeCase(HisLeaveCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.startClassPatcher(freeze_time(NOW))
        cls.env["ir.config_parameter"].sudo().set_param("his_hr.matching_start_date", "2027-01-01")
        cls.calendar = cls.env.company.resource_calendar_id
        cls.calendar.tz = "Africa/Algiers"
        for emp, pid in ((cls.employee, "1001"), (cls.teacher, "1002")):
            emp.write({"his_zk_personnel_id": pid, "tz": "Africa/Algiers", "resource_calendar_id": cls.calendar.id})
        cls.Punch = cls.env["his.hr.punch"]
        cls.Anomaly = cls.env["his.hr.time.anomaly"]

    def _rows(self, *stamps, pid="1001", device="T1"):
        return [{"personnel_id": pid, "timestamp": s, "device": device} for s in stamps]

    def _punch(self, *stamps, pid="1001"):
        return self.Punch.his_import_rows(self._rows(*stamps, pid=pid))

    def _calendar(self, name, *slots, day_start=0):
        """Un horaire : slots = (jour 0-6, de, a)."""
        return self.env["resource.calendar"].create(
            {
                "name": name,
                "tz": "Africa/Algiers",
                "his_day_start_hour": day_start,
                "attendance_ids": [
                    (0, 0, {"name": "%s %s" % (name, i), "dayofweek": str(d), "hour_from": a, "hour_to": b})
                    for i, (d, a, b) in enumerate(slots)
                ],
            }
        )

    def _anomalies(self, employee, day=MONDAY):
        return self.Anomaly.sudo().search([("employee_id", "=", employee.id), ("work_date", "=", day)])
