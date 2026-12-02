import base64
import csv
import io
from collections import defaultdict

from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.float_utils import float_compare


class HisHrPayExport(models.Model):
    _name = "his.hr.pay.export"
    _description = "PC Paie Export"
    _order = "date desc, id desc"

    sheet_id = fields.Many2one("his.hr.pay.sheet", required=True, ondelete="restrict", index=True, readonly=True)
    date = fields.Datetime(default=fields.Datetime.now, readonly=True)
    user_id = fields.Many2one("res.users", default=lambda self: self.env.user, readonly=True)
    row_ids = fields.One2many("his.hr.pay.export.row", "export_id", readonly=True)
    file = fields.Binary(attachment=True, readonly=True)
    file_name = fields.Char(readonly=True)


class HisHrPayExportRow(models.Model):
    _name = "his.hr.pay.export.row"
    _description = "PC Paie Export Row"
    _order = "export_id, employee_id, origin_period, item_id"

    export_id = fields.Many2one("his.hr.pay.export", required=True, ondelete="cascade", index=True)
    employee_id = fields.Many2one("hr.employee", required=True, index=True)
    item_id = fields.Many2one("his.hr.pay.item", required=True)
    quantity = fields.Float(digits=(16, 2))
    period = fields.Date(required=True, help="The month this export pays.")
    origin_period = fields.Date(
        required=True, index=True, help="The month the quantity belongs to: earlier than the period for a catch-up."
    )


class HisHrPaySheet(models.Model):
    _inherit = "his.hr.pay.sheet"

    def _his_catch_up_rows(self):
        """Les mois deja exportes dont les lignes ont change depuis : la
        difference entre ce qu'ils disent et tout ce qui a ete envoye pour eux."""
        self.ensure_one()
        Row = self.env["his.hr.pay.export.row"].sudo()
        rows = []
        for earlier in self.sudo().search(
            [("company_id", "=", self.company_id.id), ("month", "<", self.month), ("exported", "=", True)],
            order="month",
        ):
            balance = defaultdict(float)
            for line in earlier.line_ids:
                balance[line.employee_id, line.item_id] += line.quantity
            for row in Row.search(
                [("origin_period", "=", earlier.month), ("export_id.sheet_id.company_id", "=", self.company_id.id)]
            ):
                balance[row.employee_id, row.item_id] -= row.quantity
            rows += [
                {"employee_id": emp.id, "item_id": item.id, "quantity": qty, "origin_period": earlier.month}
                for (emp, item), qty in balance.items()
                if float_compare(qty, 0, 2)
            ]
        return rows

    def action_export(self):
        """Export PC Paie (format provisoire, en attente du vrai format
        d'import) : une ligne par salarie et element, rappels compris."""
        self.ensure_one()
        if not self.env.user.has_group("his_hr_dossier.group_hr_payroll"):
            raise AccessError(_("Only HR Payroll exports the pay sheet."))
        sheet = self.sudo()
        if sheet.state != "locked":
            raise UserError(_("Lock the pay sheet before exporting it."))
        if sheet.exported:
            raise UserError(_("This month was already exported: corrections go out with the next month's export."))
        # Les mois s'exportent dans l'ordre, et un mois rouvert est reverrouille
        # avant que ses rappels partent : l'export ne lit que des feuilles figees.
        pending = sheet.search(
            [
                ("company_id", "=", sheet.company_id.id),
                ("month", "<", sheet.month),
                "|",
                ("state", "!=", "locked"),
                ("exported", "=", False),
            ]
        )
        if pending:
            raise UserError(
                _(
                    "Lock and export the earlier months first: %s",
                    ", ".join(m.strftime("%m/%Y") for m in pending.mapped("month")),
                )
            )
        rows = [
            {
                "employee_id": line.employee_id.id,
                "item_id": line.item_id.id,
                "quantity": line.quantity,
                "origin_period": sheet.month,
            }
            for line in sheet.line_ids
        ] + sheet._his_catch_up_rows()
        Employee, Item = self.env["hr.employee"].sudo(), self.env["his.hr.pay.item"].sudo()
        no_rubric = Item.browse({r["item_id"] for r in rows}).filtered(lambda i: not i.rubric_code)
        if no_rubric:
            raise UserError(
                _("Give these pay items their PC Paie rubric first: %s", ", ".join(no_rubric.mapped("name")))
            )
        no_matricule = Employee.browse({r["employee_id"] for r in rows}).filtered(
            lambda e: not e.matricule_institutionnel
        )
        if no_matricule:
            raise UserError(
                _("These employees have no registration number: %s", ", ".join(no_matricule.mapped("name")))
            )
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";", lineterminator="\n")
        writer.writerow(["matricule", "period", "rubric", "quantity", "origin_period"])
        for row in sorted(
            rows,
            key=lambda r: (
                Employee.browse(r["employee_id"]).matricule_institutionnel,
                r["origin_period"],
                r["item_id"],
            ),
        ):
            writer.writerow(
                [
                    Employee.browse(row["employee_id"]).matricule_institutionnel,
                    sheet.month.strftime("%Y-%m"),
                    Item.browse(row["item_id"]).rubric_code,
                    "%.2f" % row["quantity"],
                    row["origin_period"].strftime("%Y-%m"),
                ]
            )
        export = (
            self.env["his.hr.pay.export"]
            .sudo()
            .create(
                {
                    "sheet_id": sheet.id,
                    "user_id": self.env.uid,
                    "row_ids": [(0, 0, {**row, "period": sheet.month}) for row in rows],
                    "file": base64.b64encode(buffer.getvalue().encode("utf-8")),
                    "file_name": "pcpaie-%s.csv" % sheet.month.strftime("%Y-%m"),
                }
            )
        )
        sheet.message_post(body=_("Exported to PC Paie: %s row(s).", len(rows)))
        return export
