import base64
import io
import json
import zipfile
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import requests
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, tagged

from ..wizards.his_template_upload import py3o_markers
from .test_templates import odt, shipped_odt, zip_of

DRAFT_MODEL = "odoo.addons.his_report_templates.models.his_template_draft"
DESIGNER = "his_report_templates.group_template_designer"
COLLABORA = "https://editor.example.test"
DISCOVERY = b"""<?xml version="1.0"?><wopi-discovery><net-zone name="external-http"><app name="writer">
<action default="true" ext="docx" name="edit" urlsrc="http://elsewhere.test/browser/abc/word.html?"/>
<action default="true" ext="odt" name="edit" urlsrc="http://elsewhere.test/browser/abc/cool.html?"/>
</app></net-zone></wopi-discovery>"""
EMAIL_FIELD = b'<text:user-field-get text:name="py3o.objects.email">contact@example.com</text:user-field-get>'


def edited(text=b"Edited in the browser"):
    return odt((b"Document template check", text))


class EditorCase:
    """Fictional users, a draft of the check document."""

    def _setup_editor(self):
        Users = self.env["res.users"].with_context(no_reset_password=True)
        base = self.env.ref("base.group_user")
        self.designer = Users.create(
            {
                "name": "Editor designer",
                "login": "edt.designer",
                "lang": "en_US",
                "password": "edt.designer.pw",
                "group_ids": [(6, 0, self.env.ref(DESIGNER).ids)],
            }
        )
        self.plain = Users.create({"name": "Editor plain", "login": "edt.plain", "group_ids": [(6, 0, base.ids)]})
        self.report = self.env.ref("his_report_templates.report_template_check")
        self.partner = self.env["res.partner"].create({"name": "Contact Test", "email": "contact@example.dz"})
        self.draft = (
            self.env["his.template.draft"]
            .with_user(self.designer)
            .sudo()
            .create({"report_id": self.report.id, "file": base64.b64encode(shipped_odt())})
        )

    def _token(self, draft=None, user=None):
        return (draft or self.draft).with_user(user or self.designer)._his_access_token()[0]


@tagged("post_install", "-at_install")
class TestTemplateDraft(EditorCase, TransactionCase):
    def setUp(self):
        super().setUp()
        self._setup_editor()

    # -- Token -------------------------------------------------------------------------------

    def _resolve(self, token, draft=None):
        return self.env["his.template.draft"]._his_from_token((draft or self.draft).id, token)

    def test_token_opens_one_draft_for_its_user(self):
        found = self._resolve(self._token())
        self.assertEqual(found, self.draft)
        self.assertEqual(found.env.user, self.designer, "saved under the designer's name")

    def test_token_refused(self):
        other = self.env["his.template.draft"].create(
            {"report_id": self.report.copy().id, "file": base64.b64encode(shipped_odt())}
        )
        token = self._token()
        altered = token[:-2] + ("AA" if token[-2:] != "AA" else "BB")
        cases = {
            "another draft": self._token(other),
            "altered": altered,
            "empty": "",
            "none": None,
            "garbage": "not a token é",
            "not a designer": self._token(user=self.plain),
        }
        with patch(f"{DRAFT_MODEL}.TOKEN_LIFE", timedelta(seconds=-1)):
            cases["expired"] = self._token()
        for name, value in cases.items():
            with self.subTest(name):
                self.assertIsNone(self._resolve(value))

    def test_token_life_is_one_hour(self):
        token = self._token()
        for minutes, open_ in ((59, True), (61, False)):
            with patch("odoo.tools.misc.datetime") as clock:
                clock.datetime.now.return_value = datetime.now() + timedelta(minutes=minutes)
                self.assertEqual(bool(self._resolve(token)), open_, minutes)

    def test_losing_the_group_or_the_account_cuts_the_editor(self):
        token = self._token()
        self.designer.group_ids = [(6, 0, self.env.ref("base.group_user").ids)]
        self.assertIsNone(self._resolve(token))
        self.designer.group_ids = [(4, self.env.ref(DESIGNER).id)]
        self.assertTrue(self._resolve(token))
        self.designer.active = False
        self.assertIsNone(self._resolve(token))

    # -- Access ------------------------------------------------------------------------------

    def test_nobody_writes_the_draft_or_the_log_directly(self):
        log = self.env["his.template.log"].create({"report_id": self.report.id, "action": "upload"})
        attachment = self.env["ir.attachment"].search(
            [("res_model", "=", "his.template.draft"), ("res_id", "=", self.draft.id), ("res_field", "=", "file")]
        )
        self.assertTrue(attachment)
        for user in (self.plain, self.designer):
            with self.subTest(user.login):
                self.env.invalidate_all()
                with self.assertRaises(AccessError):
                    self.draft.with_user(user).write({"file": base64.b64encode(edited())})
                with self.assertRaises(AccessError):
                    attachment.with_user(user).write({"raw": b"evil"})
                with self.assertRaises(AccessError):
                    log.with_user(user).unlink()
                with self.assertRaises(AccessError):
                    self.env["his.template.log"].with_user(user).create(
                        {"report_id": self.report.id, "action": "reset"}
                    )

    def test_plain_employee_gets_no_editor(self):
        self.env["ir.config_parameter"].set_param("his_report_templates.collabora_url", COLLABORA)
        self.env.invalidate_all()
        for call in (
            lambda: self.report.with_user(self.plain).action_his_edit_template(),
            lambda: self.draft.with_user(self.plain).get_editor_session(),
            lambda: self.draft.with_user(self.plain).action_apply(),
            lambda: self.env["his.template.upload"].with_user(self.plain).create({"report_id": self.report.id}),
        ):
            with self.assertRaises(AccessError):
                call()

    # -- Editor address ----------------------------------------------------------------------

    def test_editor_session(self):
        self.env["ir.config_parameter"].set_param("his_report_templates.collabora_url", COLLABORA + "/")
        self.env["ir.config_parameter"].set_param("web.base.url", "https://odoo.example.test")
        self.draft.unlink()
        self.assertTrue(self.report.his_template_editor)
        with patch(f"{DRAFT_MODEL}.requests.get", return_value=Mock(content=DISCOVERY)) as get:
            action = self.report.with_user(self.designer).action_his_edit_template()
            draft = self.env["his.template.draft"].browse(action["params"]["draft_id"])
            with zipfile.ZipFile(io.BytesIO(base64.b64decode(draft.file))) as file:
                xml = file.read("content.xml")
                self.assertEqual(file.infolist()[0].filename, "mimetype")
            self.assertIn(b"Document template check", xml, "starts from the template in use")
            self.assertIn(b'office:string-value="[email]"', xml, "an empty field would be invisible in the editor")
            self.assertNotRegex(xml, rb'fo:text-align="(start|end)"', "read the other way round by the editor")
            self.assertEqual(py3o_markers(base64.b64decode(draft.file)), py3o_markers(shipped_odt()))
            self.assertEqual(draft.create_uid, self.designer)
            again = self.report.with_user(self.designer).action_his_edit_template()
            self.assertEqual(again["params"], action["params"], "one draft per document")
            session = draft.with_user(self.designer).get_editor_session()
        self.assertEqual(get.call_args.args[0], f"{COLLABORA}/hosting/discovery")
        # Only the path comes from the discovery file: the token goes to the configured host.
        self.assertTrue(session["url"].startswith(f"{COLLABORA}/browser/abc/cool.html?WOPISrc="), session["url"])
        self.assertIn(f"https%3A%2F%2Fodoo.example.test%2Fhis%2Fwopi%2Ffiles%2F{draft.id}&lang=en", session["url"])
        self.assertNotIn(session["token"], session["url"])
        self.assertEqual(self._resolve(session["token"], draft), draft)

    def test_editor_missing_or_down(self):
        self.draft.unlink()
        report = self.report.with_user(self.designer)
        self.env["ir.config_parameter"].set_param("his_report_templates.collabora_url", False)
        self.assertFalse(report.his_template_editor, "no Edit button")
        with self.assertRaises(UserError):
            report.action_his_edit_template()
        self.env["ir.config_parameter"].set_param("his_report_templates.collabora_url", COLLABORA)
        for answer in (
            {"side_effect": requests.ConnectionError("down")},
            {"return_value": Mock(content=b"<html>Bad gateway")},
            {"return_value": Mock(content=b"<wopi-discovery/>")},
        ):
            with patch(f"{DRAFT_MODEL}.requests.get", **answer), self.assertRaisesRegex(UserError, "Upload"):
                report.action_his_edit_template()
        self.assertFalse(self.env["his.template.draft"].search([("report_id", "=", report.id)]))

    # -- Apply -------------------------------------------------------------------------------

    def _wizard(self, user=None, **vals):
        action = self.draft.with_user(user or self.designer).action_apply()
        wizard = self.env["his.template.upload"].with_user(user or self.designer).browse(action["res_id"])
        wizard.write({"test_res_id": self.partner.id, **vals})
        return wizard

    def test_apply_tests_then_replaces(self):
        self.draft._his_save(edited())
        self.assertEqual(self.report.his_template_source, "default", "a save changes nothing that prints")
        self.report.attachment = "'check.pdf'"
        files = self.env["ir.attachment"].search_count([("res_model", "=", "res.partner")])
        wizard = self._wizard()
        wizard.with_context(bin_size=True).action_test()
        self.assertTrue(base64.b64decode(wizard.test_pdf).startswith(b"%PDF"))
        self.assertEqual(self.report.his_template_source, "default", "a test changes nothing that prints")
        self.assertEqual(self.env["ir.attachment"].search_count([("res_model", "=", "res.partner")]), files)
        result = wizard.with_context(bin_size=True).action_upload()
        self.assertEqual(result["infos"], {"draftClosed": True})
        self.assertEqual(self.report.his_template_source, "custom")
        self.assertEqual(base64.b64decode(self.report.py3o_template_id.py3o_template_data), edited())
        self.assertEqual(self.report.his_template_changed_by, self.designer)
        self.assertFalse(self.draft.exists())
        log = self.env["his.template.log"].search([("report_id", "=", self.report.id)])
        self.assertEqual((log.action, log.create_uid), ("apply", self.designer))

    def test_apply_refuses_a_lost_field_unless_confirmed(self):
        self.draft._his_save(odt((EMAIL_FIELD, b"")))
        wizard = self._wizard()
        self.assertEqual(wizard.missing_markers, "py3o.objects.email")
        with self.assertRaisesRegex(UserError, "py3o.objects.email"):
            wizard.action_upload()
        self.assertEqual(self.report.his_template_source, "default")
        wizard.confirm_missing = True
        wizard.action_upload()
        self.assertEqual(self.report.his_template_source, "custom")

    def test_apply_refuses_a_draft_that_does_not_print(self):
        self.draft._his_save(odt((b"py3o.objects.email", b"py3o.objects.no_such_field")))
        wizard = self._wizard(confirm_missing=True)
        # Apply without Test, as a direct call would: the server runs the render anyway.
        with self.assertRaisesRegex(UserError, "could not be filled"):
            wizard.action_upload()
        self.assertEqual(self.report.his_template_source, "default")
        self.assertTrue(self.draft.exists(), "the work is kept")
        wizard.test_res_id = False
        with self.assertRaisesRegex(UserError, "record"):
            wizard.action_upload()

    def test_apply_refuses_a_draft_saved_meanwhile(self):
        wizard = self._wizard()
        self.draft._his_save(edited())
        with self.assertRaisesRegex(UserError, "saved again"):
            wizard.action_upload()
        self.assertTrue(self.draft.exists())

    def test_apply_needs_the_right_to_print(self):
        self.report.group_ids = [(6, 0, self.env.ref("base.group_system").ids)]
        wizard = self._wizard()
        for call in (wizard.action_test, wizard.action_upload):
            with self.assertRaises(AccessError):
                call()
        self.assertEqual(self.report.his_template_source, "default")

    def test_apply_warns_when_the_template_changed_since(self):
        self.draft.source_checksum = self.report._his_template_checksum()
        self.assertFalse(self._wizard().live_changed)
        self.env["his.template.upload"].with_user(self.designer).create(
            {"report_id": self.report.id, "file": base64.b64encode(edited())}
        ).action_upload()
        self.assertTrue(self._wizard().live_changed)

    def test_no_test_pdf_survives(self):
        """A test PDF is a real contract: gone with the draft, and never read by another designer."""
        Attachment = self.env["ir.attachment"].sudo()
        other = self.designer.copy({"login": "edt.other"})
        for finish in ("action_discard_draft", "action_upload"):
            with self.subTest(finish):
                wizard = self._wizard()
                wizard.action_test()
                domain = [("res_model", "=", wizard._name), ("res_id", "=", wizard.id), ("res_field", "!=", False)]
                files = Attachment.search(domain)
                self.assertEqual(set(files.mapped("res_field")), {"file", "test_pdf"})
                self.env.invalidate_all()
                with self.assertRaises(AccessError):
                    wizard.with_user(other).read(["test_pdf"])
                with self.assertRaises(AccessError):
                    files.with_user(other).read(["datas"])
                getattr(wizard, finish)()
                self.assertFalse(files.exists())
                if finish == "action_discard_draft":
                    self.draft = self.env["his.template.draft"].create(
                        {"report_id": self.report.id, "file": base64.b64encode(edited())}
                    )

    def test_discard(self):
        self.draft._his_save(edited())
        self._wizard().action_discard_draft()
        self.assertFalse(self.draft.exists())
        self.assertEqual(self.report.his_template_source, "default")
        for call in (
            self.report.with_user(self.designer).action_his_apply_template,
            self.draft.with_user(self.designer).get_editor_session,  # the page was still open
        ):
            with self.assertRaisesRegex(UserError, "no draft"):
                call()


@tagged("post_install", "-at_install")
class TestWopi(EditorCase, HttpCase):
    def setUp(self):
        super().setUp()
        self._setup_editor()
        self.url = f"/his/wopi/files/{self.draft.id}"

    def _put(self, data, token=None):
        return self.opener.post(  # url_open would GET an empty body
            f"{self.base_url()}{self.url}/contents?access_token={token or self._token()}",
            data=data,
            headers={"Content-Type": "application/octet-stream", "X-WOPI-Override": "PUT"},
        )

    def test_the_three_calls(self):
        token = self._token()
        info = self.url_open(f"{self.url}?access_token={token}").json()
        self.assertEqual(info["BaseFileName"], "Document template check.odt")
        self.assertEqual(info["Size"], len(shipped_odt()))
        self.assertEqual((info["UserId"], info["UserFriendlyName"]), (str(self.designer.id), "Editor designer"))
        self.assertTrue(info["UserCanWrite"])
        self.assertTrue(info["UserCanNotWriteRelative"])
        self.assertEqual(self.url_open(f"{self.url}/contents?access_token={token}").content, shipped_odt())

        response = self._put(edited(), token)
        self.assertEqual(response.status_code, 200)
        self.env.invalidate_all()
        self.assertEqual(base64.b64decode(self.draft.file), edited())
        self.assertEqual(self.draft.write_uid, self.designer)
        info = self.url_open(f"{self.url}?access_token={token}").json()
        self.assertEqual(json.loads(response.text)["LastModifiedTime"], info["LastModifiedTime"])
        # The draft only: nothing that prints has changed.
        self.assertFalse(self.report.py3o_template_id)
        self.assertEqual(base64.b64decode(self.report.his_template_file), shipped_odt())

    def test_refusals(self):
        with self.assertLogs("werkzeug", level="INFO") as logs:
            refused = self._token(user=self.plain)
            for token in ("", "wrong", refused):
                with self.subTest(token=token):
                    query = f"?access_token={token}"
                    self.assertEqual(self.url_open(self.url + query).status_code, 401)
                    self.assertEqual(self.url_open(f"{self.url}/contents{query}").status_code, 401)
                    self.assertEqual(self._put(edited(), token or "wrong").status_code, 401)
        text = "\n".join(logs.output)
        self.assertIn("access_token=***", text)
        self.assertNotIn(refused, text, "no token in the access log")
        self.assertEqual(self.url_open(self.url).status_code, 401)
        self.env.invalidate_all()
        self.assertEqual(base64.b64decode(self.draft.file), shipped_odt())

    def test_a_session_is_not_a_token(self):
        self.authenticate("edt.designer", "edt.designer.pw")
        self.assertEqual(self.url_open(self.url).status_code, 401)

    def test_put_takes_a_real_odt_only(self):
        docx = zip_of({"[Content_Types].xml": "<Types/>", "word/document.xml": "<w:document/>"})
        for name, data, status in (
            ("empty", b"", 400),
            ("docx", docx, 400),
            ("not a zip", b"%PDF-1.7", 400),
            ("corrupt", shipped_odt().replace(b"application/vnd.oasis", b"application/vnd.OASIS", 1), 400),
            ("huge mimetype", zip_of({"mimetype": b"x" * 10**6, "content.xml": "<x/>"}), 400),
            ("too big", shipped_odt() + b"\0" * (11 * 1024 * 1024), 413),
        ):
            with self.subTest(name):
                self.assertEqual(self._put(data).status_code, status)
        self.env.invalidate_all()
        self.assertEqual(base64.b64decode(self.draft.file), shipped_odt())

    def test_gone_after_discard(self):
        token = self._token()
        self.draft.unlink()
        self.assertEqual(self.url_open(f"{self.url}?access_token={token}").status_code, 404)
        self.assertEqual(self._put(edited(), token).status_code, 404)
