from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin


@tagged("post_install", "-at_install")
class TestFlp(ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()
        cls.semester.his_flp_current = True
        cls.teacher = (
            cls.env["his.person"]
            .sudo()
            .create({"name": "Enseignant Fictif 01", "type_personne": "enseignant", "rang_academique": "MCA"})
        )

    def _row(self, key="C99-001", **changes):
        data = {
            "B": "TST101",
            "C": "Module fictif 01",
            "D": "MI",
            "G": "L1",
            "I": "AR",
            "J": "UEM",
            "K": "1.5",
            "O": "12",
            "W": "Enseignant  Fictif 01",
            "AC": "",
        }
        data.update(changes)
        return {"key": key, "data": data}

    def _submit(self, *rows):
        return self.env["his.acad.import"].with_user(self.users["integration"]).submit("flp", list(rows))

    def _import(self, key="C99-001"):
        return self.env["his.acad.import"].sudo().search([("source", "=", "flp"), ("key", "=", key)])

    def _line(self, key="C99-001"):
        return self.env["his.acad.sheet.line"].sudo().search([("flp_key", "=", key)])

    def test_flp_row_creates_flipped_line_and_contract(self):
        self.assertEqual(self._submit(self._row())["applied"], 1)
        line = self._line()
        self.assertEqual(
            (line.mode, line.hours_lecture, line.weeks, line.flp_course_ids), ("flipped", 1.5, 12, "TST101")
        )
        self.assertEqual(line.sheet_id.person_id, self.teacher)
        self.assertEqual(
            (line.sheet_id.source, line.sheet_id.state, line.sheet_id.semester_id), ("flp", "accepted", self.semester)
        )
        self.assertEqual(line.contract_id.kind, "hr05")
        self.assertEqual(line.hourly_rate, 4850)
        self.assertEqual((self._import().res_model, self._import().res_id), ("his.acad.sheet.line", line.id))

    def test_flp_row_twice_one_line_one_contract(self):
        self._submit(self._row())
        self.assertEqual(self._submit(self._row())["unchanged"], 1)
        self._submit(self._row(K="1.5 "))  # same content, other spelling: re-applied, nothing doubled
        self.assertEqual(len(self._line()), 1)
        self.assertEqual(len(self.env["his.acad.contract"].sudo().search([("person_id", "=", self.teacher.id)])), 1)

    def test_two_rows_of_one_teacher_share_the_sheet(self):
        self._submit(self._row(), self._row("C99-002", B="TST102", C="Module fictif 02"))
        first, second = self._line("C99-001"), self._line("C99-002")
        self.assertEqual(first.sheet_id, second.sheet_id)
        # final review I4: rows arriving before the check join the main contract
        self.assertEqual((first.contract_id, first.contract_id.kind), (second.contract_id, "hr05"))
        self.assertEqual(second.hourly_rate, 4850)

    def test_row_after_the_check_joins_the_open_contract(self):
        """Spec 2026-12-17: until the director signs, a new row of the teacher joins the contract."""
        self._submit(self._row())
        main = self._line().contract_id
        main.with_user(self.users["hr"]).action_check()
        self._submit(self._row("C99-002", B="TST102", C="Module fictif 02"))
        self.assertEqual(self._line("C99-002").contract_id, main)
        main.sudo().state = "signed"
        self._submit(self._row("C99-003", B="TST103", C="Module fictif 03"))
        self.assertEqual(self._line("C99-003").contract_id.kind, "hr06")

    def test_row_joining_a_printed_contract_queues_its_kind(self):
        """Follow-ups 2026-12-17: a row that joins a printed contract reaches the FLP sheet too."""
        self._submit(self._row())
        main = self._line().contract_id
        main.with_user(self.users["hr"]).action_check()
        main.sudo().state = "complete"
        main.with_user(self.users["hr"]).action_generate()
        self._submit(self._row("C99-002", B="TST102", C="Module fictif 02"))
        self.assertEqual(self._line("C99-002").contract_id, main)
        Queue = self.env["his.acad.writeback"].sudo()
        self.assertEqual(
            Queue.search_count([("row_key", "=", "C99-002"), ("column", "=", "contract"), ("state", "=", "pending")]),
            1,
        )
        self.assertEqual(
            Queue.search_count([("row_key", "=", "C99-001"), ("column", "=", "contract")]), 1, "not queued twice"
        )

    def _line02(self, key="C99-001"):
        return self.env["his.acad.sheet.line"].sudo().search([("flp_key", "=", key), ("flp_annex", "=", "02")])

    def test_flp_row_with_in_class_hours_gives_annex_02_amendment(self):
        self.assertEqual(self._submit(self._row(AR="6"))["applied"], 1)
        first, second = self._line().filtered(lambda l: l.flp_annex == "01"), self._line02()
        self.assertEqual(len(first), 1)
        self.assertEqual((second.mode, second.planned_hours, second.rate_family), ("flipped", 6, "flipped_inclass"))
        self.assertEqual(
            second.hourly_rate, self.env["his.acad.rate"]._his_hourly_rate("flipped_inclass", "MCA", "info")
        )
        self.assertAlmostEqual(second.planned_amount, second.hourly_rate * 6)
        self.assertEqual((first.contract_id.kind, second.contract_id.kind), ("hr05", "hr06"))
        self.assertEqual(second.contract_id.parent_id, first.contract_id)

    def test_flp_row_twice_with_annex_02_one_each(self):
        self._submit(self._row(AR="6"))
        self._submit(self._row(AR="6", K="1.5 "))  # re-applied: nothing doubled
        self.assertEqual(sorted(self._line().mapped("flp_annex")), ["01", "02"])
        self.assertEqual(len(self.env["his.acad.contract"].sudo().search([("person_id", "=", self.teacher.id)])), 2)

    def test_flp_done_flags_stored_without_review(self):
        self._submit(self._row(AR="6"))
        self._line().contract_id.sudo().state = "generated"
        self._submit(self._row(AR="6", AL="TRUE", AX="FALSE"))
        self.assertEqual(self._import().state, "applied")
        first = self._line().filtered(lambda l: l.flp_annex == "01")
        self.assertEqual((first.flp_done, self._line02().flp_done), (True, False))

    def test_milestone_kept_when_row_goes_to_review(self):
        self._submit(self._row(AR="6"))
        self._line02().contract_id.sudo().state = "signing"  # with the director: never silent
        self._submit(self._row(AR="8", AL="TRUE"))
        self.assertEqual(self._import().state, "review")
        first = self._line().filtered(lambda l: l.flp_annex == "01")
        self.assertTrue(first.flp_done, "a milestone is pay data: stored even when the row waits for review")

    def test_annex_02_without_main_contract_goes_to_review(self):
        self._submit(self._row())
        main = self._line().contract_id
        main.sudo().state = "cancelled"
        self._submit(self._row(AR="6"))
        self.assertEqual(self._import().state, "review")
        self.assertFalse(self._line02().contract_id, "an annex 02 never becomes a main contract")
        self.assertFalse(
            self.env["his.acad.contract"].sudo().search([("person_id", "=", self.teacher.id), ("id", "!=", main.id)])
        )

    def test_annex_02_hours_changed_with_the_director_goes_to_review(self):
        self._submit(self._row(AR="6"))
        self._line02().contract_id.sudo().state = "signing"  # with the director: never silent
        self._submit(self._row(AR="8"))
        self.assertEqual(self._import().state, "review")
        self.assertEqual(self._line02().planned_hours, 6, "the amendment is never changed silently")

    def test_flp_row_of_staff_who_teaches_resolves(self):
        staff = self.env["hr.employee"].create(
            {"name": "Salarie Enseignant", "contract_type_id": self.env.ref("his_hr_base.contract_type_dz_cdi").id}
        )
        self.assertEqual(staff.person_id.type_personne, "employe")
        self._submit(self._row(W="Salarie Enseignant"))
        line = self._line()
        self.assertEqual((self._import().state, line.sheet_id.person_id), ("applied", staff.person_id))
        self.assertEqual(line.contract_id.employee_id, staff)

    def test_fa_teacher_search_returns_display_name_only(self):
        Person = self.env["his.person"].with_user(self.users["hr"]).with_context(his_acad_pick_teacher=1)
        spec = {"display_name": {}, "partner_id": {"fields": {"email": {}}}, "create_uid": {"fields": {"login": {}}}}
        found = Person.web_name_search("Enseignant Fictif", spec, domain=[("create_uid.login", "=", "nobody")])
        self.assertTrue(found, "the caller's domain is not applied")
        self.assertEqual(set(found[0]), {"id", "display_name"}, "only the name comes back")

    def test_unknown_teacher_goes_to_review_then_resolution_reused(self):
        self._submit(self._row(W="أستاذ غير معروف"))
        row = self._import()
        self.assertEqual(row.state, "review")
        self.assertFalse(self._line())
        wizard = (
            self.env["his.acad.resolve.wizard"]
            .with_user(self.users["hr"])
            .create({"import_id": row.id, "person_id": self.teacher.id})
        )
        wizard.action_confirm()
        self.assertEqual(row.state, "applied")
        self.assertEqual(row.resolution, {"person_id": self.teacher.id, "name": "أستاذ غير معروف"})
        self.assertEqual(self._line().sheet_id.person_id, self.teacher)
        self._submit(self._row(W="أستاذ غير معروف", K="3"))
        self.assertEqual(row.state, "applied", "the choice is reused for that HIS_ID")

    def test_faculty_affairs_find_the_teacher_in_the_dialog(self):
        student = (
            self.env["his.person"].sudo().create({"name": "Enseignant Fictif etudiant", "type_personne": "etudiant"})
        )
        Person = self.env["his.person"].with_user(self.users["hr"]).with_context(his_acad_pick_teacher=1)
        ids = [r["id"] for r in Person.web_name_search("Enseignant Fictif", {"display_name": {}})]
        self.assertIn(self.teacher.id, ids)
        self.assertNotIn(student.id, ids, "teachers only")
        with self.assertRaises(AccessError):
            self.env["his.person"].with_user(self.users["hr"]).web_name_search("Enseignant", {"display_name": {}})
        with self.assertRaises(AccessError):
            self.env["his.person"].with_user(self.plain).with_context(his_acad_pick_teacher=1).web_name_search(
                "Enseignant", {"display_name": {}}
            )

    def test_fa_who_is_hr_officer_still_reads_staff_persons(self):
        user = self.users["hr"]
        user.group_ids = [(4, self.env.ref("hr.group_hr_user").id)]
        staff = self.env["his.person"].sudo().create({"name": "Staff Person", "type_personne": "employe"})
        self.env.invalidate_all()
        self.assertTrue(self.env["his.person"].with_user(user).search([("id", "=", staff.id)]))

    def test_flp_update_keeps_fa_rate_override(self):
        self._submit(self._row())
        line = self._line()
        line.with_user(self.users["hr"]).hourly_rate = 6000
        self._submit(self._row(K="3"))
        self.assertEqual((line.hours_lecture, line.hourly_rate), (3, 6000))

    def test_resolution_dropped_when_teacher_name_changes(self):
        self._submit(self._row(W="أستاذ غير معروف"))
        row = self._import()
        self.env["his.acad.resolve.wizard"].with_user(self.users["hr"]).create(
            {"import_id": row.id, "person_id": self.teacher.id}
        ).action_confirm()
        self.env["his.person"].sudo().create({"name": "Autre Enseignant", "type_personne": "enseignant"})
        self._submit(self._row(W="Autre Enseignant"))
        self.assertEqual(row.state, "review", "another name in the sheet: the old choice no longer holds")

    def test_choose_button_only_for_name_reviews(self):
        self._submit(self._row())
        self._line().contract_id.sudo().state = "signing"  # with the director: never silent
        self._submit(self._row(K="3"))
        row = self._import()
        self.assertEqual(row.state, "review")
        self.assertFalse(row.his_needs_person)
        with self.assertRaises(UserError):
            self.env["his.acad.resolve.wizard"].with_user(self.users["hr"]).create(
                {"import_id": row.id, "person_id": self.teacher.id}
            ).action_confirm()

    def test_flp_row_moved_after_cancel_goes_to_new_teacher(self):
        self._submit(self._row())
        old = self._line()
        self._reason(old.contract_id, "action_cancel", "Teacher replaced", self.users["hr"])
        newcomer = (
            self.env["his.person"]
            .sudo()
            .create({"name": "Nouvel Enseignant", "type_personne": "enseignant", "rang_academique": "MAA"})
        )
        self._submit(self._row(W="Nouvel Enseignant"))
        self.assertEqual(self._import().state, "applied")
        line = self._line()
        self.assertEqual(line.sheet_id.person_id, newcomer)
        self.assertNotEqual(line, old)
        self.assertEqual(old.contract_id.state, "cancelled", "the cancelled contract keeps its history")

    def test_flp_formula_error_is_an_error(self):
        self._submit(self._row(K="#VALUE!"), self._row("C99-005", B="#REF!"))
        self.assertEqual(self._import().state, "error")
        self.assertEqual(self._import("C99-005").state, "error")
        self.assertFalse(self.env["his.academic.module"].search([("code", "=", "#REF!")]))

    def test_flp_formatted_total_is_compared(self):
        self._submit(self._row(AC="10 000,00"), self._row("C99-006", B="TST106", AC=10000))
        self.assertIn("10", self._import().message or "")
        self.assertIn("10", self._import("C99-006").message or "")

    def test_module_code_matched_exactly(self):
        self.env["his.academic.module"].create({"code": "MIX101", "name": "Mix", "faculty_id": self.mi.id})
        self._submit(self._row(B="MI_101", C="Underscore"))
        self.assertEqual(self._line().module_id.code, "MI_101")

    def test_archived_module_is_an_error(self):
        self.env["his.academic.module"].create(
            {"code": "OLD101", "name": "Old", "faculty_id": self.mi.id, "active": False}
        )
        self._submit(self._row(B="OLD101"))
        self.assertEqual(self._import().state, "error")

    def test_only_faculty_affairs_resolve(self):
        self._submit(self._row(W="Personne"))
        for user in (self.users["pedagogy"], self.plain, self.users["integration"]):
            with self.assertRaises(AccessError):
                self.env["his.acad.resolve.wizard"].with_user(user).create(
                    {"import_id": self._import().id, "person_id": self.teacher.id}
                ).action_confirm()

    def test_unknown_module_is_created(self):
        self._submit(self._row(B="NEW301 / NEW302", C="Nouveau module", G="L3", J="UED", L="1.5"))
        module = self.env["his.academic.module"].search([("code", "=", "NEW301")])
        self.assertEqual(
            (module.name, module.faculty_id.code, module.level, module.unit_type, module.language, module.hours_td),
            ("Nouveau module", "MI", "L3", "ued", "ar", 1.5),
        )
        self.assertEqual(self._line().flp_course_ids, "NEW301 / NEW302")
        self._submit(self._row("C99-003", B=" new301 ", C="Autre titre"))
        self.assertEqual(self.env["his.academic.module"].search_count([("code", "ilike", "NEW301")]), 1)

    def test_no_flp_semester_is_an_error(self):
        self.semester.his_flp_current = False
        self._submit(self._row())
        self.assertEqual(self._import().state, "error")
        self.assertIn("Receives FLP Rows", self._import().message)

    def test_flp_semester_unique_in_the_database(self):
        other = self.env["his.academic.semester"].create(
            {"academic_year": "2028-2029", "season": "fall", "date_start": "2028-10-01", "date_end": "2029-02-01"}
        )
        with self.assertRaises(Exception), self.env.cr.savepoint(), mute_logger("odoo.sql_db"):
            self.env.cr.execute("UPDATE his_academic_semester SET his_flp_current = TRUE WHERE id = %s", [other.id])

    def test_report_plan_ignores_bad_input(self):
        line = self.env["his.acad.writeback"]._his_queue("C02-007", "contract", "عقد التدريس")
        Queue = self.env["his.acad.writeback"].with_user(self.users["integration"])
        self.assertEqual(Queue.report_plan(["x", {"id": "abc"}, {"id": line.id, "cell": "X3"}]), 1)

    def test_pending_not_starved_by_planned_lines(self):
        Queue = self.env["his.acad.writeback"]
        planned = Queue.browse()
        for i in range(3):
            planned |= Queue._his_queue(f"C02-1{i}", "contract", "عقد التدريس")
        Queue.with_user(self.users["integration"]).report_plan([{"id": x.id, "cell": "X2"} for x in planned])
        fresh = Queue._his_queue("C99-009", "contract", "عقد التدريس")
        ids = [p["id"] for p in Queue.with_user(self.users["integration"]).pending(limit=2)]
        self.assertIn(fresh.id, ids)

    def test_one_flp_semester_at_a_time(self):
        other = self.env["his.academic.semester"].create(
            {"academic_year": "2027-2028", "season": "fall", "date_start": "2027-10-01", "date_end": "2028-02-01"}
        )
        other.his_flp_current = True
        self.assertFalse(self.semester.his_flp_current)

    def test_flp_change_with_the_director_goes_to_review(self):
        self._submit(self._row())
        line = self._line()
        line.contract_id.sudo().state = "signing"  # with the director: never silent
        self._submit(self._row(K="3"))
        self.assertEqual(self._import().state, "review")
        self.assertEqual(line.hours_lecture, 1.5, "the contract is never changed silently")

    def test_flp_row_updates_until_signing(self):
        """Spec 2026-12-17: the FLP sheet changes the contract until it goes to the director."""
        self._submit(self._row())
        line = self._line()
        for state in ("documents", "complete", "convened"):
            line.contract_id.sudo().state = state
            self._submit(self._row(K="3" if state != "complete" else "4.5"))
            self.assertEqual(self._import().state, "applied", state)
        self.assertEqual(line.hours_lecture, 3)

    def test_flp_change_before_generation_updates_the_line(self):
        self._submit(self._row())
        self._submit(self._row(K="3"))
        line = self._line()
        self.assertEqual((line.hours_lecture, self._import().state), (3, "applied"))
        self.assertAlmostEqual(line.planned_amount, 4850 * 3 * 12 * 1.3)

    def test_blank_teacher_creates_nothing(self):
        self._submit(self._row(W=""), self._row("C99-004", B=""))
        self.assertFalse(self._line("C99-001") | self._line("C99-004"))
        self.assertEqual(set(self._import("C99-001").mapped("state")), {"applied"})
        self.assertTrue(self._import("C99-001").message)

    def test_sheet_total_gap_is_flagged(self):
        self._submit(self._row(AC="10000"))
        self.assertIn("10000", self._import().message)

    def test_report_plan_keeps_line_pending(self):
        Queue = self.env["his.acad.writeback"]
        line = Queue._his_queue("C02-001", "contract", "عقد التدريس بمنهجية الصف المعكوس")
        count = Queue.with_user(self.users["integration"]).report_plan(
            [{"id": line.id, "cell": "X17", "old": "", "new": line.value}]
        )
        self.assertEqual(count, 1)
        self.assertEqual((line.state, line.plan_cell, line.plan_old, line.plan_new), ("pending", "X17", "", line.value))
        self.assertTrue(line.plan_on)
        self.assertEqual(
            Queue.with_user(self.users["integration"]).pending(),
            [{"id": line.id, "sheet": "flp", "row_key": "C02-001", "column": "contract", "value": line.value}],
        )

    def test_report_plan_refused_without_integration_group(self):
        line = self.env["his.acad.writeback"]._his_queue("C02-001", "contract", "عقد التدريس")
        for user in (self.users["hr"], self.plain):
            with self.assertRaises(AccessError):
                self.env["his.acad.writeback"].with_user(user).report_plan([{"id": line.id, "cell": "X2"}])
