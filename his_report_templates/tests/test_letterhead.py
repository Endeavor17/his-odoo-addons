import base64
import io
import os
import shutil
import subprocess
import tempfile
import zipfile
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools.misc import file_open

from ..letterhead import FILL_IMAGE_RE, _style_name, letterhead_names, swap_letterhead
from ..models.his_template_draft import DESIGNER

RED = b"\xff\xd8 red company first page"
BLUE = b"\xff\xd8 blue company next pages"


def letterhead_odt():
    """template_check.odt with the two letterhead page styles (lh_first, lh_next), as the academic templates."""
    with file_open("his_report_templates/tests/letterhead_check.odt", "rb") as f:
        return f.read()


def pictures(data):
    """{style name: picture bytes} of the letterhead styles of an .odt."""
    with zipfile.ZipFile(io.BytesIO(data)) as odt:
        found = {}
        for tag in FILL_IMAGE_RE.findall(odt.read("styles.xml")):
            name, href = _style_name(tag)
            found[name] = odt.read(href.decode())
        return found


def soffice(data, target):
    """`data` converted by LibreOffice (an .odt saved again, or a PDF)."""
    command = shutil.which("soffice") or shutil.which("libreoffice")
    if not command:
        raise AssertionError("LibreOffice is needed by these tests (the CI installs it)")
    with tempfile.TemporaryDirectory() as tmp:
        source = os.path.join(tmp, "in", "doc.odt")
        os.makedirs(os.path.dirname(source))
        with open(source, "wb") as f:
            f.write(data)
        subprocess.run(  # noqa: S603 - LibreOffice on a file the test wrote
            [command, f"-env:UserInstallation=file://{tmp}/profile", "--headless", "--convert-to", target,
             "--outdir", os.path.join(tmp, "out"), source],
            check=True,
            capture_output=True,
            timeout=120,
        )  # fmt: skip
        with open(os.path.join(tmp, "out", f"doc.{target}"), "rb") as f:
            return f.read()


@tagged("post_install", "-at_install")
class TestLetterhead(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.designer = (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "lh.designer",
                    "login": "lh.designer@his.test",
                    "group_ids": [
                        (6, 0, [cls.env.ref("base.group_user").id, cls.env.ref(DESIGNER).id]),
                    ],
                }
            )
        )
        cls.report = cls.env.ref("his_report_templates.report_template_check")
        cls.partner = cls.env["res.partner"].create({"name": "Letterhead Check"})

    def _upload(self, data):
        return (
            self.env["his.template.upload"]
            .with_user(self.designer)
            .create({"report_id": self.report.id, "file": base64.b64encode(data)})
            .action_upload()
        )

    def _print_odt(self, images):
        self.report.py3o_filetype = "odt"
        with patch.object(type(self.env["ir.actions.report"]), "_his_letterhead", return_value=images) as hook:
            content, _type = self.env["ir.actions.report"]._render_py3o(self.report, self.partner.ids)
        return content, hook

    def test_swap_survives_a_libreoffice_save(self):
        """LibreOffice renames the pictures to a hash on save: the swap goes by style name."""
        saved = soffice(letterhead_odt(), "odt")
        with zipfile.ZipFile(io.BytesIO(saved)) as odt:
            self.assertNotIn("Pictures/lh_first.jpg", odt.namelist(), "renamed by LibreOffice")
        self.assertEqual(letterhead_names(saved), {"lh_first", "lh_next"})

        swapped = swap_letterhead(saved, {"lh_first": RED, "lh_next": BLUE})
        self.assertEqual(pictures(swapped), {"lh_first": RED, "lh_next": BLUE})
        with zipfile.ZipFile(io.BytesIO(swapped)) as odt:
            self.assertEqual(odt.namelist()[0], "mimetype")
            self.assertEqual(odt.getinfo("mimetype").compress_type, zipfile.ZIP_STORED)
            self.assertIn(b"Pictures/his_lh_first.jpg", odt.read("META-INF/manifest.xml"))
        real = swap_letterhead(saved, {"lh_first": pictures(letterhead_odt())["lh_next"]})
        self.assertTrue(soffice(real, "pdf").startswith(b"%PDF"), "LibreOffice still reads the swapped file")

    def test_one_picture_shared_by_both_styles(self):
        """Same picture on both pages: LibreOffice stores one file for both styles; each gets its own again."""
        same = pictures(letterhead_odt())["lh_first"]
        shared = soffice(swap_letterhead(letterhead_odt(), {"lh_first": same, "lh_next": same}), "odt")
        self.assertEqual(pictures(swap_letterhead(shared, {"lh_first": RED, "lh_next": BLUE})), {
            "lh_first": RED,
            "lh_next": BLUE,
        })  # fmt: skip

    def test_print_uses_the_hook_images_only_on_flagged_reports(self):
        self._upload(letterhead_odt())
        shipped = pictures(letterhead_odt())

        content, hook = self._print_odt({"lh_first": RED, "lh_next": BLUE})
        self.assertFalse(hook.called, "report not flagged")
        self.assertEqual(pictures(content), shipped)

        self.report.his_company_letterhead = True
        content, hook = self._print_odt({"lh_first": RED, "lh_next": BLUE})
        self.assertEqual(hook.call_args.args[0], self.partner)
        self.assertEqual(pictures(content), {"lh_first": RED, "lh_next": BLUE})

        content, _hook = self._print_odt({"lh_first": RED})
        self.assertEqual(pictures(content), {"lh_first": RED, "lh_next": shipped["lh_next"]})

        content, _hook = self._print_odt({})
        self.assertEqual(pictures(content), shipped, "no company images: the template's own")

    def test_upload_refuses_a_file_that_lost_the_letterhead(self):
        self._upload(letterhead_odt())
        self.report.his_company_letterhead = True
        with file_open("his_report_templates/report/template_check.odt", "rb") as f:
            plain = f.read()
        with self.assertRaises(UserError) as refused:
            self._upload(plain)
        self.assertIn("lh_first, lh_next", str(refused.exception))
        self._upload(soffice(letterhead_odt(), "odt"))  # renamed pictures: still the letterhead
        self.assertEqual(letterhead_names(base64.b64decode(self.report.his_template_file)), {"lh_first", "lh_next"})
        self.report.his_company_letterhead = False
        self._upload(plain)  # a report without company letterhead may drop it
