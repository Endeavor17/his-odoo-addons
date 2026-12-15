import base64
import io
import zipfile
from unittest.mock import patch

from odoo.exceptions import AccessError, ConcurrencyError, UserError, ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.tools.misc import file_open

from ..wizards.his_template_upload import py3o_markers

ARABIC_NAME = "عبد القادر بن علي"


def shipped_odt():
    with file_open("his_report_templates/report/template_check.odt", "rb") as f:
        return f.read()


def odt(replace=None):
    """The shipped check template, rewritten (content.xml replace=(old, new))."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(shipped_odt())) as src, zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if replace and info.filename == "content.xml":
                data = data.replace(*replace)
            dst.writestr(info, data)
    return out.getvalue()


def zip_of(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


@tagged("post_install", "-at_install")
class TestTemplates(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Users = cls.env["res.users"].with_context(no_reset_password=True)

        def user(login, *xmlids):
            groups = [cls.env.ref("base.group_user").id]
            groups += [cls.env.ref(x).id for x in xmlids]
            return Users.create({"name": login, "login": f"{login}@his.test", "group_ids": [(6, 0, groups)]})

        cls.designer = user("tpl.designer", "his_report_templates.group_template_designer")
        cls.plain = user("tpl.plain")
        # Groupes metier qui ne doivent PAS envoyer de modele (modules installes en CI).
        cls.others = [cls.plain]
        for xmlid in ("his_hr_academic.group_acad_hr", "his_hr_dossier.group_hr_admin"):
            if cls.env.ref(xmlid, raise_if_not_found=False):
                cls.others.append(user(xmlid.split(".")[1], xmlid))
        cls.report = cls.env.ref("his_report_templates.report_template_check")
        cls.partner = cls.env["res.partner"].create({"name": ARABIC_NAME, "email": "a.benali@example.dz"})

    def _render(self, filetype, env=None):
        self.report.py3o_filetype = filetype
        content, _type = (env or self.env)["ir.actions.report"]._render_py3o(self.report, self.partner.ids)
        return content

    def _content_xml(self):
        with zipfile.ZipFile(io.BytesIO(self._render("odt"))) as rendered:
            return rendered.read("content.xml")

    def _upload(self, data, user=None, filename="template.odt", confirm=False):
        wizard = (
            self.env["his.template.upload"]
            .with_user(user or self.designer)
            .create(
                {
                    "report_id": self.report.id,
                    "file": base64.b64encode(data),
                    "filename": filename,
                    "confirm_missing": confirm,
                }
            )
        )
        return wizard.action_upload()

    def test_check_report_renders_odt_and_pdf(self):
        content = self._render("odt")
        with zipfile.ZipFile(io.BytesIO(content)) as rendered:
            xml = rendered.read("content.xml").decode()
        self.assertIn(ARABIC_NAME, xml)
        self.assertIn("a.benali@example.dz", xml)
        self.assertNotIn("<text:user-field-get", xml, "every field is filled")
        self.assertTrue(self._render("pdf").startswith(b"%PDF"))

    def test_render_as_docx(self):
        """R5-10: a second format from the same report and template, the report untouched."""
        self.report.py3o_filetype = "pdf"
        content = (
            self.env["ir.actions.report"]
            .with_user(self.designer)
            ._his_render_py3o_as(self.report, self.partner.ids, "docx")
        )
        with zipfile.ZipFile(io.BytesIO(content)) as rendered:
            self.assertIn(ARABIC_NAME, rendered.read("word/document.xml").decode())
        self.assertEqual(self.report.py3o_filetype, "pdf")
        with self.assertRaises(AccessError):
            self.env["ir.actions.report"].with_user(self.plain)._his_render_py3o_as(
                self.report, self.partner.ids, "docx"
            )

    def test_designer_uploads_and_resets(self):
        self.assertEqual(self.report.his_template_source, "default")
        self._upload(odt((b"Document template check", b"Uploaded template")))
        self.assertEqual(self.report.his_template_source, "custom")
        self.assertEqual(self.report.his_template_changed_by, self.designer)
        self.assertTrue(self.report.his_template_changed_on)
        xml = self._content_xml()
        self.assertIn(b"Uploaded template", xml)

        template = self.report.py3o_template_id
        self.report.with_user(self.designer).action_his_reset_template()
        self.assertEqual(self.report.his_template_source, "default")
        self.assertEqual(self.report.his_template_previous_id, template, "kept, one click away")
        xml = self._content_xml()
        self.assertIn(b"Document template check", xml, "the shipped file is used again")

    def test_previous_template_is_kept_and_restored(self):
        self._upload(odt((b"Document template check", b"First")))
        first = self.report.py3o_template_id
        self.assertFalse(self.report.his_template_previous_id, "before: the shipped file (Reset to default)")
        self._upload(odt((b"Document template check", b"Second")))
        second = self.report.py3o_template_id
        self.assertEqual(self.report.his_template_previous_id, first)

        other = self.designer.copy({"login": "tpl.other@his.test"})
        self.report.with_user(other).action_his_restore_template()
        self.assertEqual((self.report.py3o_template_id, self.report.his_template_previous_id), (first, second))
        self.assertIn(b"First", self._content_xml())
        self.env.invalidate_all()
        self.assertEqual(self.report.his_template_changed_by, other, "who restored, not who uploaded")
        self.report.with_user(self.designer).action_his_restore_template()
        self.assertEqual(self.report.py3o_template_id, second, "a restore can be undone")

        self._upload(odt((b"Document template check", b"Third")))
        self.assertFalse(first.exists(), "only one previous file is kept")
        self.report.with_user(self.designer).action_his_reset_template()
        self.assertIn(b"Document template check", self._content_xml())
        self.report.with_user(self.designer).action_his_reset_template()
        self.assertTrue(self.report.his_template_previous_id, "a second reset loses nothing")
        self.report.with_user(self.designer).action_his_restore_template()
        self.assertIn(b"Third", self._content_xml())

        log = self.env["his.template.log"].search([("report_id", "=", self.report.id)], order="id")
        self.assertEqual(log.mapped("action"), ["upload", "upload", "restore", "restore", "upload", "reset", "restore"])
        self.assertEqual(log[2].create_uid, other)

    def test_starting_again_from_the_shipped_file_keeps_the_custom_one(self):
        self._upload(odt((b"Document template check", b"Custom")))
        custom = self.report.py3o_template_id
        self.report.with_user(self.designer).action_his_reset_template()
        self._upload(odt((b"Document template check", b"Again")))
        self.assertEqual(self.report.his_template_previous_id, custom, "Reset promised to keep it")
        self.report.with_user(self.designer).action_his_restore_template()
        self.assertIn(b"Custom", self._content_xml())

    def test_a_template_used_by_another_report_is_never_dropped(self):
        self._upload(odt())
        shared = self.report.py3o_template_id
        self.report.copy({"py3o_template_id": shared.id})
        self._upload(odt())
        self._upload(odt())
        self.assertTrue(shared.exists())

    def test_upload_refuses_a_lost_field_unless_confirmed(self):
        # Le seul usage du champ e-mail est supprime ; LibreOffice garde sa declaration.
        stripped = odt(
            (b'<text:user-field-get text:name="py3o.objects.email">contact@example.com</text:user-field-get>', b"")
        )
        with zipfile.ZipFile(io.BytesIO(stripped)) as z:
            self.assertIn(b'text:name="py3o.objects.email"', z.read("content.xml"), "the declaration stays")
        with self.assertRaises(UserError) as refused:
            self._upload(stripped)
        self.assertIn("py3o.objects.email", str(refused.exception))
        self.assertEqual(self.report.his_template_source, "default", "nothing stored")
        wizard = (
            self.env["his.template.upload"]
            .with_user(self.designer)
            .create({"report_id": self.report.id, "file": base64.b64encode(stripped), "confirm_missing": True})
        )
        # Le formulaire relit l'assistant en bin_size apres l'enregistrement.
        wizard.invalidate_recordset()
        self.assertEqual(wizard.with_context(bin_size=True).missing_markers, "py3o.objects.email")
        wizard.with_context(bin_size=True).action_upload()
        self.assertEqual(self.report.his_template_source, "custom")
        log = self.env["his.template.log"].search([("report_id", "=", self.report.id)])
        self.assertEqual(log.note, "py3o.objects.email", "what was removed on purpose is on record")

    def test_unchanged_reupload_needs_no_confirmation(self):
        wizard = (
            self.env["his.template.upload"]
            .with_user(self.designer)
            .create({"report_id": self.report.id, "file": base64.b64encode(shipped_odt())})
        )
        self.assertFalse(wizard.with_context(bin_size=True).missing_markers)

    def test_markers_read_fields_and_loops(self):
        content = (
            '<x><text:user-field-decl office:value-type="string" text:name="py3o.objects.decl_only"/>'
            '<text:user-field-get text:name="py3o.objects.name">n</text:user-field-get>'
            '<text:user-field-get text:name="py3o.objects.name">n</text:user-field-get>'
            '<text:a xlink:href="py3o://for=&quot;line in objects.line_ids&quot;"/>'
            '<text:a xlink:href="py3o:///for"/></x>'
        )
        # LibreOffice enregistre la boucle en %22 : meme marqueur.
        saved = content.replace(
            "py3o://for=&quot;line in objects.line_ids&quot;", "py3o://for=%22line%20in%20objects.line_ids%22"
        )
        expected = {"py3o.objects.name": 2, 'py3o://for="line in objects.line_ids"': 1, "py3o:///for": 1}
        for xml in (content, saved):
            self.assertEqual(dict(py3o_markers(zip_of({"mimetype": "x", "content.xml": xml}))), expected)
        self.assertFalse(py3o_markers(b"not a zip"))

    def test_non_odt_refused(self):
        Template = self.env["py3o.template"]
        before = Template.search_count([])
        docx = zip_of({"[Content_Types].xml": "<Types/>", "word/document.xml": "<w:document/>"})
        bad_mimetype = zip_of({"mimetype": "application/vnd.oasis.opendocument.spreadsheet", "content.xml": "<x/>"})
        too_big = shipped_odt() + b"\0" * (11 * 1024 * 1024)
        for name, data in (
            ("docx", docx),
            ("zip without mimetype", zip_of({"content.xml": "<x/>"})),
            ("spreadsheet", bad_mimetype),
            ("not a zip", b"%PDF-1.7 hello"),
            ("empty", b""),
            ("11 MB", too_big),
        ):
            with self.subTest(name), self.assertRaises(UserError):
                self._upload(data)
        self.assertEqual(Template.search_count([]), before, "nothing stored")
        self.assertEqual(self.report.his_template_source, "default")

    def test_only_designers_upload(self):
        existing = (
            self.env["py3o.template"]
            .sudo()
            .create({"name": "Existing", "filetype": "odt", "py3o_template_data": base64.b64encode(odt())})
        )
        payload = {"name": "Evil", "filetype": "odt", "py3o_template_data": base64.b64encode(odt())}
        for user in self.others:
            with self.subTest(user.login):
                self.env.invalidate_all()
                with self.assertRaises(AccessError):
                    self._upload(odt(), user=user)
                with self.assertRaises(AccessError):
                    self.report.with_user(user).action_his_reset_template()
                with self.assertRaises(AccessError):
                    self.report.with_user(user).action_his_restore_template()
        # Le droit OCA (base.group_no_one, implique par base.group_user) ne suffit
        # plus : personne, designer compris, n'ecrit py3o.template hors de l'assistant.
        for user in [*self.others, self.designer]:
            with self.subTest(f"direct {user.login}"):
                self.env.invalidate_all()
                with self.assertRaises(AccessError):
                    self.env["py3o.template"].with_user(user).create(payload)
                with self.assertRaises(AccessError):
                    existing.with_user(user).write({"py3o_template_data": payload["py3o_template_data"]})
                with self.assertRaises(AccessError):
                    existing.with_user(user).unlink()
                attachment = (
                    self.env["ir.attachment"]
                    .sudo()
                    .search(
                        [
                            ("res_model", "=", "py3o.template"),
                            ("res_id", "=", existing.id),
                            ("res_field", "=", "py3o_template_data"),
                        ]
                    )
                )
                self.assertTrue(attachment)
                with self.assertRaises(AccessError):
                    attachment.with_user(user).write({"raw": b"evil"})

    def test_broken_expression_fails_readably(self):
        self._upload(odt((b"py3o.objects.email", b"py3o.objects.no_such_field")), confirm=True)
        self.report.attachment = "'check.pdf'"
        Attachment = self.env["ir.attachment"]
        domain = [("res_model", "=", "res.partner"), ("res_id", "=", self.partner.id)]
        before = Attachment.search_count(domain)
        with self.assertRaises(UserError) as caught:
            self._render("pdf")
        self.assertIn(self.report.name, str(caught.exception))
        self.assertEqual(Attachment.search_count(domain), before, "no attachment written")
        # Revenir au modele livre apres un mauvais envoi : l'impression remarche.
        self.report.with_user(self.designer).action_his_reset_template()
        self.assertTrue(self._render("pdf").startswith(b"%PDF"))

    def test_retryable_errors_are_not_wrapped(self):
        # ConcurrencyError est rejouee par Odoo : la changer en UserError tuerait le rejeu.
        with (
            patch("odoo.addons.report_py3o.wizard.py3o_report.Template.render", side_effect=ConcurrencyError("busy")),
            self.assertRaises(ConcurrencyError),
        ):
            self._render("odt")

    def test_download_returns_current_file(self):
        action = self.report.with_user(self.designer).action_his_download_template()
        self.assertEqual(action["type"], "ir.actions.act_url")
        self.assertIn(f"/web/content/ir.actions.report/{self.report.id}/his_template_file", action["url"])
        self.assertEqual(base64.b64decode(self.report.with_user(self.designer).his_template_file), shipped_odt())

        custom = odt((b"Document template check", b"Custom"))
        self._upload(custom)
        self.report.invalidate_recordset()
        self.assertEqual(base64.b64decode(self.report.with_user(self.designer).his_template_file), custom)

    def test_print_checks_access_to_the_records(self):
        # La route /report/py3o d'OCA rend en sudo : sans controle, un employe
        # imprimerait le document de n'importe quel enregistrement.
        other_company = self.env["res.company"].create({"name": "Other company (test)"})
        hidden = self.env["res.partner"].create({"name": "Hidden", "company_id": other_company.id})
        self.report.py3o_filetype = "odt"
        Report = self.env["ir.actions.report"].with_user(self.designer).sudo()
        with self.assertRaises(AccessError):
            Report._render_py3o(self.report, hidden.ids)
        content, _type = Report._render_py3o(self.report, self.partner.ids)
        self.assertTrue(content.startswith(b"PK"))

    def test_print_needs_the_report_groups(self):
        # Les expressions du modele lisent en sudo : les groupes du rapport sont la
        # barriere, y compris par l'URL /report/py3o (le menu Imprimer seul ne suffit pas).
        self.report.py3o_filetype = "odt"
        with self.assertRaises(AccessError):
            self.env["ir.actions.report"].with_user(self.plain).sudo()._render_py3o(self.report, self.partner.ids)

    def test_designer_group_is_never_given_by_a_post(self):
        # Le groupe execute du code sur le serveur : comme l'administration, il se donne
        # a la main dans Reglages, jamais par un poste (qu'un RH peut changer).
        group = self.env.ref("his_report_templates.group_template_designer")
        self.assertIn(group, self.env["hr.job"]._his_groupes_sensibles())
        with self.assertRaises(ValidationError):
            self.env["his.role"].create({"name": "Designer by post", "group_ids": [(6, 0, group.ids)]})
        self.assertEqual(group.implied_ids, self.env.ref("base.group_user"))


@tagged("post_install", "-at_install")
class TestDownloadRoute(HttpCase):
    def test_download_url_serves_the_odt(self):
        user = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Route designer",
                    "login": "tpl.route",
                    "password": "tpl.route.pw",
                    "group_ids": [(6, 0, self.env.ref("his_report_templates.group_template_designer").ids)],
                }
            )
        )
        report = self.env.ref("his_report_templates.report_template_check")
        url = report.with_user(user).action_his_download_template()["url"]
        self.authenticate("tpl.route", "tpl.route.pw")
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, shipped_odt())
        self.assertIn("attachment", response.headers["Content-Disposition"])
