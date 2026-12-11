from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError

from .common import HisAcadCase

CONTRACT = "عقد التدريس بمنهجية الصف المعكوس"
ONGOING = "متواصلـة"  # tatweel as in the sheet's dropdown
PAID = "تم الدفع"


@tagged("post_install", "-at_install")
class TestWriteback(HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Queue = cls.env["his.acad.writeback"]
        cls.N8n = cls.Queue.with_user(cls.users["integration"])

    def test_newer_value_supersedes_pending(self):
        old = self.Queue._his_queue("C02-001", "payment_a1", ONGOING)
        new = self.Queue._his_queue("C02-001", "payment_a1", PAID)
        other = self.Queue._his_queue("C02-001", "contract", CONTRACT)
        self.assertEqual((old.state, new.state, other.state), ("superseded", "pending", "pending"))
        sent = self.N8n.pending()
        self.assertEqual(
            [(r["row_key"], r["column"], r["value"]) for r in sent if r["row_key"] == "C02-001"],
            [
                ("C02-001", "payment_a1", PAID),
                ("C02-001", "contract", CONTRACT),
            ],
        )
        self.assertEqual(set(sent[0]), {"id", "sheet", "row_key", "column", "value"})

    def test_confirm_marks_done(self):
        line = self.Queue._his_queue("C02-002", "contract", CONTRACT)
        self.assertTrue(self.N8n.confirm([line.id]))
        self.assertEqual(line.state, "done")
        self.assertNotIn(line.id, [r["id"] for r in self.N8n.pending()])

    def test_five_errors_raise_activity(self):
        line = self.Queue._his_queue("C02-003", "payment_a2", PAID)
        for attempt in range(1, 6):
            # n8n sends JSON: the error keys arrive as strings
            self.N8n.confirm([], {str(line.id): f"quota exceeded {attempt}"})
        self.assertEqual((line.state, line.attempts), ("error", 5))
        self.assertIn("quota exceeded 5", line.last_error)
        self.assertEqual(line.activity_ids.user_id, self.users["hr"])
        line_4 = self.Queue._his_queue("C02-004", "payment_a2", PAID)
        for _attempt in range(4):
            self.N8n.confirm([], {line_4.id: "timeout"})
        self.assertEqual((line_4.state, line_4.attempts), ("pending", 4))
        self.assertFalse(line_4.activity_ids)

    def test_only_owned_columns_and_values(self):
        with self.assertRaises(ValueError):
            self.Queue._his_queue("C02-005", "teacher", "Someone")
        with self.assertRaises(ValueError):
            self.Queue._his_queue("C02-005", "contract", PAID)
        with self.assertRaises(ValueError):
            self.Queue._his_queue("C02-005", "payment_a1", "متواصلة")  # without tatweel: not a sheet value
        with self.assertRaises(ValueError):
            self.Queue._his_queue("", "contract", CONTRACT)

    def test_pending_refused_without_integration_group(self):
        self.Queue._his_queue("C02-006", "contract", CONTRACT)
        for user in (self.plain, self.users["hr"], self.users["campus"]):
            with self.assertRaises(AccessError, msg=user.login):
                self.Queue.with_user(user).pending()
            with self.assertRaises(AccessError, msg=user.login):
                self.Queue.with_user(user).confirm([])

    def test_faculty_affairs_reads_the_queue(self):
        self.Queue._his_queue("C02-007", "contract", CONTRACT)
        self.env.invalidate_all()
        self.assertTrue(self.Queue.with_user(self.users["hr"]).search_count([("row_key", "=", "C02-007")]))
        with self.assertRaises(AccessError):
            self.Queue.with_user(self.users["hr"]).create({"row_key": "x", "column": "contract", "value": CONTRACT})

    def test_key_is_stripped_before_superseding(self):
        old = self.Queue._his_queue("C02-010", "contract", CONTRACT)
        new = self.Queue._his_queue(" C02-010 ", "contract", "ملحق عقد التدريس")
        self.assertEqual((old.state, new.state, new.row_key), ("superseded", "pending", "C02-010"))
        with self.assertRaises(ValueError):
            self.Queue._his_queue(42, "contract", CONTRACT)

    def test_new_value_replaces_a_line_in_error(self):
        line = self.Queue._his_queue("C02-011", "payment_a1", ONGOING)
        for _attempt in range(5):
            self.N8n.confirm([], {line.id: "quota"})
        self.assertEqual(line.state, "error")
        self.assertTrue(line.activity_ids)
        newer = self.Queue._his_queue("C02-011", "payment_a1", PAID)
        self.assertEqual((line.state, newer.state), ("superseded", "pending"))
        self.assertFalse(line.activity_ids, "no to-do left on a value nobody should write")
        self.N8n.confirm([], {line.id: "late error"})
        self.assertEqual(line.state, "superseded")

    def test_pending_limit_is_bounded(self):
        for i in range(3):
            self.Queue._his_queue(f"C02-02{i}", "contract", CONTRACT)
        self.assertEqual(len(self.N8n.pending(limit=2)), 2)
        self.assertTrue(self.N8n.pending(limit=-5))
        self.assertTrue(self.N8n.pending(limit=0))

    def test_one_pending_line_per_cell_is_enforced_by_the_database(self):
        self.env.cr.execute(
            "SELECT 1 FROM pg_indexes WHERE tablename = 'his_acad_writeback' AND indexname LIKE %s",
            ["%one_pending_per_cell"],
        )
        self.assertTrue(self.env.cr.fetchone(), "the partial unique index exists")
        line = self.Queue._his_queue("C02-030", "contract", CONTRACT)
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            self.Queue.sudo().create({"row_key": "C02-030", "column": "contract", "value": CONTRACT})
        self.assertEqual(line.state, "pending")
