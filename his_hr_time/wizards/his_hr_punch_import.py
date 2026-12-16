import base64
import csv
import io

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class HisHrPunchImport(models.TransientModel):
    _name = "his.hr.punch.import"
    _description = "Import Turnstile Punches"

    file = fields.Binary(required=True)
    filename = fields.Char()
    columns = fields.Char(
        string="Column Names",
        required=True,
        default=lambda self: self._default_columns(),
        help="The file's column names for: personnel ID, date and time, device, direction (comma separated). "
        "Saved for the next import.",
    )
    result = fields.Text(readonly=True)

    @api.model
    def _default_columns(self):
        return (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("his_hr.punch_columns", "personnel_id,timestamp,device,direction")
        )

    def _his_read_rows(self):
        """Lignes du fichier (CSV ou XLSX) sous forme de dictionnaires par en-tete."""
        data = base64.b64decode(self.file)
        if (self.filename or "").lower().endswith(".xlsx"):
            import openpyxl

            sheet = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True).active
            rows = list(sheet.iter_rows(values_only=True))
            if not rows:
                return []
            header = [str(h or "").strip() for h in rows[0]]
            return [dict(zip(header, row, strict=False)) for row in rows[1:]]
        text = data.decode("utf-8-sig", errors="replace")
        dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t")
        return [
            {(k or "").strip(): v for k, v in row.items()} for row in csv.DictReader(io.StringIO(text), dialect=dialect)
        ]

    def action_import(self):
        self.ensure_one()
        names = [c.strip() for c in self.columns.split(",")]
        keys = ["personnel_id", "timestamp", "device", "direction"]
        if len(names) < 2 or not all(names[:2]):
            raise UserError(_("Give at least the columns of the personnel ID and of the date and time."))
        mapping = dict(zip(keys, names, strict=False))
        rows = self._his_read_rows()
        if rows and (mapping["personnel_id"] not in rows[0] or mapping["timestamp"] not in rows[0]):
            raise UserError(
                _(
                    "Columns %(cols)s not found in the file. Its columns: %(found)s",
                    cols=", ".join(names[:2]),
                    found=", ".join(rows[0].keys()),
                )
            )
        self.env["ir.config_parameter"].sudo().set_param("his_hr.punch_columns", self.columns)
        result = self.env["his.hr.punch"].his_import_rows(
            [{key: row.get(col) for key, col in mapping.items() if col} for row in rows]
        )
        self.result = _(
            "%(created)s punch(es) imported, %(duplicates)s already there, %(unmatched)s without employee, "
            "%(invalid)s unreadable line(s).",
            **result,
        )
        if result["own"]:
            self.result += "\n" + _(
                "%(own)s line(s) of your own left out: ask a colleague to import the same file.", own=result["own"]
            )
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }
