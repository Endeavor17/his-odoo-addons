import base64
import io
import os
import re
import zipfile

from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_date

_TOKENS = re.compile(r"[^0-9A-Za-z-]+")
# Un bulletin PDF fait quelques centaines de Ko : au-dela, ce n'en est pas un.
_MAX_BYTES = 20 * 1024 * 1024


class HisHrPayslipUpload(models.TransientModel):
    _name = "his.hr.payslip.upload"
    _description = "Upload Payslips"

    sheet_id = fields.Many2one("his.hr.pay.sheet", required=True)
    file = fields.Binary(string="ZIP of Payslips", required=True)
    filename = fields.Char()
    result = fields.Text(readonly=True)

    def action_upload(self):
        """Chaque PDF va au salarie dont le matricule figure dans son nom ;
        un fichier sans matricule, ou avec deux, est liste et jamais devine."""
        self.ensure_one()
        if not self.env.user.has_group("his_hr_dossier.group_hr_payroll"):
            raise AccessError(_("Only HR Payroll uploads payslips."))
        sheet = self.sheet_id.sudo()
        if not sheet.exported:
            raise UserError(_("Upload the payslips of a month once it is exported to PC Paie."))
        try:
            archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(self.file)))
        except zipfile.BadZipFile as e:
            raise UserError(_("The file is not a ZIP archive.")) from e
        # Archives d'abord : un salarie actif (reembauche) l'emporte sur l'ancien dossier.
        by_matricule = {
            e.matricule_institutionnel: e
            for e in self.env["hr.employee"]
            .sudo()
            .with_context(active_test=False)
            .search(
                [("company_id", "=", sheet.company_id.id), ("matricule_institutionnel", "!=", False)],
                order="active, id",
            )
        }
        Doc = self.env["his.hr.document"].sudo()
        doc_type = self.env.ref("his_hr_pay.doc_type_payslip")
        period = sheet.month.strftime("%Y-%m")
        filed, skipped, found = 0, [], {}
        for info in archive.infolist():
            name = os.path.basename(info.filename)
            # Dossiers, fichiers caches et doublons de macOS (__MACOSX/._x.pdf).
            if (
                info.is_dir()
                or not name.lower().endswith(".pdf")
                or name.startswith(".")
                or "__MACOSX" in info.filename
            ):
                continue
            tokens = set(_TOKENS.split(name[:-4]))
            matches = {by_matricule[t] for t in tokens if t in by_matricule}
            if len(matches) != 1:
                skipped.append("%s: %s" % (name, _("no registration number") if not matches else _("several")))
                continue
            if info.file_size > _MAX_BYTES:
                skipped.append("%s: %s" % (name, _("too large")))
                continue
            try:
                content = archive.read(info)
            except RuntimeError:  # archive chiffree
                skipped.append("%s: %s" % (name, _("encrypted")))
                continue
            if not content.startswith(b"%PDF"):
                skipped.append("%s: %s" % (name, _("not a PDF")))
                continue
            found.setdefault(matches.pop(), []).append((name, content))
        for employee, files in found.items():
            if len(files) > 1:
                skipped += ["%s: %s" % (name, _("several files for one employee")) for name, _content in files]
                continue
            file_name = "Payslip %s.pdf" % period
            data = base64.b64encode(files[0][1])
            doc = Doc.search(
                [("employee_id", "=", employee.id), ("type_id", "=", doc_type.id), ("file_name", "=", file_name)],
                limit=1,
            )
            if doc:
                doc.write({"file": data})
            else:
                doc = Doc.create(
                    {
                        "employee_id": employee.id,
                        "type_id": doc_type.id,
                        "file": data,
                        "file_name": file_name,
                        "state": "accepted",
                    }
                )
            user = employee.user_id
            if user:
                lang = user._his_lang_env()
                month = format_date(lang, sheet.month, date_format="MMMM y")
                doc.message_post(
                    subject=lang._("Your payslip for %s", month),
                    body=lang._("Your payslip for %s is available in My Documents (HR Files app).", month),
                    partner_ids=user.partner_id.ids,
                    message_type="comment",
                    subtype_xmlid="mail.mt_comment",
                )
            filed += 1
        self.result = _("%(filed)s payslip(s) filed.", filed=filed)
        if skipped:
            self.result += "\n" + _("Not filed:") + "\n" + "\n".join(skipped)
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }
