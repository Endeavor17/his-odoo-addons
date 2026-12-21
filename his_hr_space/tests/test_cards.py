"""Mon espace au quotidien (spec 2026-12-21) : les cartes du jour, de l'equipe, de ce
qui vient, des annonces RH et des documents. Monde fige au mardi 9 mars 2027, 10 h UTC."""

from datetime import date, datetime

from markupsafe import Markup
from odoo import Command
from odoo.tests import tagged

from .common import HisSpaceCase

TZ = "Africa/Algiers"


@tagged("post_install", "-at_install")
class TestCards(HisSpaceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Un horaire HIS : dimanche a jeudi, 8 h - 16 h.
        cls.calendar = cls.env["resource.calendar"].create(
            {
                "name": "HIS day (space test)",
                "tz": TZ,
                "attendance_ids": [Command.clear()]
                + [
                    Command.create(
                        {
                            "name": "%s %s" % (period, day),
                            "dayofweek": day,
                            "hour_from": start,
                            "hour_to": end,
                            "day_period": period,
                        }
                    )
                    for day in ("6", "0", "1", "2", "3")
                    for period, start, end in (("morning", 8, 12), ("afternoon", 12, 16))
                ],
            }
        )
        cls.employee_user.tz = TZ
        cls.employee.write({"resource_calendar_id": cls.calendar.id, "tz": TZ})
        LeaveType = cls.env["hr.leave.type"]
        cls.secret_type = LeaveType.create(
            {
                "name": "Secret Sick Leave (space test)",
                "requires_allocation": False,
                "leave_validation_type": "no_validation",
                "request_unit": "half_day",
            }
        )
        cls.waiting_type = LeaveType.create(
            {"name": "Waiting type (space test)", "requires_allocation": False, "leave_validation_type": "manager"}
        )

    # --- Outils -------------------------------------------------------------------

    def _space(self, user=None):
        self.env.invalidate_all()
        return self.env["his.hr.space"].with_user(user or self.employee_user).create({})

    def _colleague(self, name, department=None, **kw):
        vals = {"name": name, "department_id": (department or self.dept_a).id, "parent_id": self.manager_emp.id}
        vals.update(kw)
        return self.env["hr.employee"].create(vals)

    def _off(self, employee, start, end, leave_type=None, validate=True, **kw):
        leave = self.env["hr.leave"].create(
            {
                "employee_id": employee.id,
                "holiday_status_id": (leave_type or self.secret_type).id,
                "request_date_from": start,
                "request_date_to": end,
                "private_name": "Secret reason (space test)",
                **kw,
            }
        )
        if validate and leave.state != "validate":
            leave._action_validate(check_state=False)
        return leave

    def _my_leave(self, start, end):
        leave = self._leave(start, end)
        leave.with_user(self.manager_user).action_approve()
        self.assertEqual(leave.state, "validate")
        return leave

    # --- Bandeau ------------------------------------------------------------------

    def test_greeting_in_user_timezone(self):
        space = self._space()
        # 10 h UTC = 11 h a Alger.
        self.assertTrue(space.greeting.startswith("Good morning"), space.greeting)
        self.assertIn("Tuesday 9 March", space.greeting)
        tokyo = self._space().with_context(tz="Asia/Tokyo")  # 19 h
        self.assertTrue(tokyo.greeting.startswith("Good evening"), tokyo.greeting)

    # --- Aujourd'hui ------------------------------------------------------------------

    def test_today_working_day(self):
        space = self._space()
        self.assertEqual(space.today_title, "Working day")
        self.assertEqual(space.today_detail, "08:00 - 16:00")

    def test_today_public_holiday(self):
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Holiday (space test)",
                "date_from": datetime(2027, 3, 8, 23, 0),
                "date_to": datetime(2027, 3, 9, 22, 59, 59),
                "company_id": self.env.company.id,
            }
        )
        space = self._space()
        self.assertEqual(space.today_title, "Public holiday")
        self.assertEqual(space.today_detail, "Holiday (space test)")

    def test_today_on_leave(self):
        self._my_leave(date(2027, 3, 9), date(2027, 3, 10))
        space = self._space()
        self.assertEqual(space.today_title, "On leave")
        self.assertEqual(space.today_detail, "Until Wednesday 10 March")

    def test_today_leave_on_another_schedule(self):
        # conge pose sur un autre horaire (echange de poste) : la carte le voit, la page ne plante pas
        leave = self._my_leave(date(2027, 3, 9), date(2027, 3, 10))
        other = self.env["resource.calendar"].create({"name": "Swap schedule (space test)"})
        self.env["resource.calendar.leaves"].sudo().search([("holiday_id", "=", leave.id)]).calendar_id = other
        space = self._space()
        self.assertEqual(space.today_title, "On leave")

    def test_today_half_day_leave(self):
        self._off(
            self.employee,
            date(2027, 3, 9),
            date(2027, 3, 9),
            request_date_from_period="am",
            request_date_to_period="am",
        )
        space = self._space()
        self.assertEqual(space.today_title, "Working day")
        self.assertIn("12:00 - 16:00", space.today_detail)
        self.assertIn("on leave", space.today_detail)

    def test_today_weekend_and_no_calendar(self):
        self.calendar.attendance_ids.filtered(lambda a: a.dayofweek == "1").unlink()
        self.assertEqual(self._space().today_title, "Day off")
        self.calendar.flexible_hours = True
        self.assertFalse(self._space().today_title)

    # --- Soldes -------------------------------------------------------------------

    def test_recovery_balance(self):
        self.assertFalse(self._space().recovery_hours)
        credit = self.env["hr.leave.allocation"].create(
            {
                "employee_id": self.employee.id,
                "holiday_status_id": self.env.ref("his_hr_time.leave_type_recovery").id,
                "number_of_days": 0.75,
                "date_from": date(2027, 3, 1),
                "date_to": date(2027, 4, 1),
            }
        )
        if credit.state != "validate":
            credit.action_approve()
        self.assertAlmostEqual(self._space().recovery_hours, 6, places=1)

    # --- Qui est absent ----------------------------------------------------------------

    def test_whos_out_names_and_dates_only(self):
        out_today = self._colleague("Nadia Out")
        later = self._colleague("Karim Later")
        other_dept = self._colleague("Other Dept", department=self.dept_b, parent_id=self.receiving_emp.id)
        waiting = self._colleague("Waiting Colleague")
        archived = self._colleague("Archived Colleague")
        self._off(out_today, date(2027, 3, 9), date(2027, 3, 10))
        self._off(later, date(2027, 3, 14), date(2027, 3, 15))
        self._off(other_dept, date(2027, 3, 9), date(2027, 3, 9))
        self._off(waiting, date(2027, 3, 9), date(2027, 3, 9), leave_type=self.waiting_type, validate=False)
        self._off(archived, date(2027, 3, 9), date(2027, 3, 9))
        archived.active = False
        html = str(self._space().out_html)
        self.assertIn("Nadia Out", html)
        self.assertIn("until Wed 10 Mar", html)
        self.assertIn("Sun 14 Mar to Mon 15 Mar", html)
        self.assertIn("Karim Later", html)
        self.assertIn("/web/image/hr.employee.public/%s/avatar_128" % out_today.id, html)
        for absent in ("Other Dept", "Waiting Colleague", "Archived Colleague", "Secret", "reason"):
            self.assertNotIn(absent, html)

    def test_whos_out_cap_and_escape(self):
        self._off(self._colleague("<b>Bold</b> Colleague"), date(2027, 3, 9), date(2027, 3, 9))
        for i in range(9):
            self._off(self._colleague("Many %s" % i), date(2027, 3, 9), date(2027, 3, 9))
        html = str(self._space().out_html)
        self.assertNotIn("<b>Bold</b>", html)
        self.assertIn("&lt;b&gt;Bold&lt;/b&gt;", html)
        self.assertIn("+2 more", html)

    def test_nobody_out_hides_card(self):
        self.assertFalse(self._space().out_html)

    # --- Bienvenue ----------------------------------------------------------------

    def test_welcome_first_contract_in_30_days(self):
        self._colleague("New Hire", contract_date_start=date(2027, 3, 1))
        self._colleague("Old Hire", contract_date_start=date(2027, 1, 2))
        self._colleague("Future Hire", contract_date_start=date(2027, 4, 1))
        html = str(self._space().welcome_html)
        self.assertIn("New Hire", html)
        self.assertIn(self.dept_a.name, html)
        self.assertNotIn("Old Hire", html)
        self.assertNotIn("Future Hire", html)

    # --- A venir ----------------------------------------------------------------------

    def test_coming_up_sorted(self):
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Holiday ahead (space test)",
                "date_from": datetime(2027, 3, 17, 23, 0),
                "date_to": datetime(2027, 3, 18, 22, 59, 59),
                "company_id": self.env.company.id,
            }
        )
        self._my_leave(date(2027, 3, 21), date(2027, 3, 22))
        self._my_leave(date(2027, 4, 20), date(2027, 4, 20))
        self._register(self._session(name="Excel session (space test)"), self.employee)
        html = str(self._space().upcoming_html)
        holiday, leave, training = (
            html.find("Holiday ahead (space test)"),
            html.find(self.annual.name),
            html.find("Excel session (space test)"),
        )
        self.assertTrue(0 <= holiday < leave < training, html)
        self.assertNotIn("20 Apr", html)

    def test_coming_up_not_other_registrations(self):
        other = self._colleague("Trainee Other")
        self._register(self._session(name="Other session (space test)"), other)
        self.assertNotIn("Other session", str(self._space().upcoming_html or ""))

    # --- Annonces RH ----------------------------------------------------------------

    def _channel(self):
        channel = self.env["discuss.channel"].create({"name": "HR News (space test)"})
        self.env.company.his_hr_announcement_channel_id = channel
        return channel

    def _post(self, channel, user, body, message_type="comment"):
        channel.sudo().message_post(
            body=body, author_id=user.partner_id.id, message_type=message_type, subtype_xmlid="mail.mt_comment"
        )

    def test_announcements_hr_comments_only(self):
        self.assertFalse(self._space().announcement_html)
        channel = self._channel()
        self._post(channel, self.admin_user, Markup("<p>Office <b>closed</b> on Friday</p>"))
        self._post(channel, self.manager_user, Markup("<p>Not from HR</p>"))
        self._post(channel, self.admin_user, Markup("<p>A notification</p>"), message_type="notification")
        html = str(self._space().announcement_html)
        self.assertIn("Office closed on Friday", html)
        self.assertIn(self.admin_user.name, html)
        self.assertIn("discuss.channel_%s" % channel.id, html)
        self.assertNotIn("Not from HR", html)
        self.assertNotIn("A notification", html)

    def test_announcements_hidden_when_unreadable(self):
        channel = self._channel()
        self._post(channel, self.admin_user, Markup("<p>For HR eyes</p>"))
        channel.group_public_id = self.env.ref("hr.group_hr_user")
        self.assertFalse(self._space().announcement_html)

    # --- Documents ----------------------------------------------------------------

    def test_documents_visible_only(self):
        Type = self.env["his.hr.document.type"]
        shown = Type.create(
            {"name": "Payslip (space)", "stage": "contract", "employee_visible": True, "multiple": True}
        )
        hidden = Type.create({"name": "HR note (space)", "stage": "contract", "employee_visible": False})
        Doc = self.env["his.hr.document"]
        mine = Doc.create({"employee_id": self.employee.id, "type_id": shown.id})
        Doc.create({"employee_id": self.employee.id, "type_id": hidden.id})
        self.assertEqual(self._space().document_ids, mine)

    # --- Mon equipe -------------------------------------------------------------------

    def test_team_card_for_managers_only(self):
        self.assertFalse(self._space().is_manager)
        self._off(self.employee, date(2027, 3, 9), date(2027, 3, 9))
        request = self._request()
        self._task(request, self.manager_user)
        self._task(request, self.manager_user, summary="Again")
        self._task(self._leave(date(2027, 4, 25), date(2027, 4, 25)), self.manager_user)
        action = self.env["his.hr.space"].with_user(self.manager_user).action_his_open()
        space = self.env["his.hr.space"].with_user(self.manager_user).browse(action["res_id"])
        self.assertTrue(space.is_manager)
        self.assertEqual(space.report_count, len(self.manager_emp.child_ids))
        self.assertIn(self.employee.name, str(space.team_out_html))
        counts = {line.res_model: line.count for line in space.waiting_ids}
        self.assertEqual(counts["his.hr.mobility.request"], 2)
        todo = self._todo(self.manager_user)
        for line in space.waiting_ids:
            opened = line.action_his_open()
            self.assertEqual(
                self.Activity.with_user(self.manager_user).search(opened["domain"]),
                todo.filtered(lambda a, m=line.res_model: a.res_model == m),
            )

    def test_mascot_create_does_not_fill_waiting(self):
        self._task(self._request(), self.manager_user)
        self.assertFalse(self._space(self.manager_user).waiting_ids)
