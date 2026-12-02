from odoo import _, api, fields, models


class EventEvent(models.Model):
    """Une session d'integration (p.3) est un evenement de type « Induction » :
    la salle, les invitations, la presence et le parcours de formation sont
    ceux d'Event, reutilises plus tard par la formation (W2-07)."""

    _inherit = "event.event"

    his_is_induction = fields.Boolean(compute="_compute_his_is_induction", store=True)
    his_speaker_ids = fields.Many2many("res.partner", string="Speakers")
    his_kit_product_id = fields.Many2one(
        "product.product", string="Induction Kit", help="One unit is taken from stock for each participant who attends."
    )
    his_calendar_event_id = fields.Many2one("calendar.event", string="Calendar Invitation", readonly=True, copy=False)

    @api.depends("event_type_id")
    def _compute_his_is_induction(self):
        induction = self.env.ref("his_hr_lifecycle.event_type_induction", raise_if_not_found=False)
        for event in self:
            event.his_is_induction = bool(induction) and event.event_type_id == induction

    def _his_records_history(self):
        """La presence a cette session entre-t-elle au parcours du salarie ?
        L'integration ici ; la formation continue (his_hr_training) l'etend."""
        self.ensure_one()
        return self.his_is_induction

    def _his_participants(self):
        return self.sudo().registration_ids.filtered(lambda r: r.state != "cancel" and r.his_employee_id)


class EventRegistration(models.Model):
    _inherit = "event.registration"

    his_hiring_id = fields.Many2one("his.hr.hiring", string="Hiring", index="btree_not_null", readonly=True)
    his_employee_id = fields.Many2one("hr.employee", string="Employee", readonly=True, groups="hr.group_hr_user")
    his_kit_move_id = fields.Many2one("stock.move", string="Kit Taken", readonly=True)
    # Par inscription, pas par session : une recrue inscrite apres J-10 ou J-7
    # est quand meme listee, annoncee et sa responsable invitee.
    his_listed = fields.Boolean(string="Listed to HR Manager", readonly=True, copy=False)
    his_announced = fields.Boolean(string="Announced", readonly=True, copy=False)

    def write(self, vals):
        res = super().write(vals)
        if vals.get("state") == "done":
            self.sudo().filtered(lambda r: r.event_id._his_records_history() and r.his_employee_id)._his_on_attended()
        return res

    def _his_on_attended(self):
        """Presence : la session entre au parcours du salarie (hr_skills_event)
        et un kit sort du stock. Idempotent."""
        training = self.env.ref("hr_skills.resume_type_training", raise_if_not_found=False)
        Line = self.env["hr.resume.line"].sudo()
        for reg in self:
            event, emp = reg.event_id, reg.his_employee_id
            if not Line.search_count([("employee_id", "=", emp.id), ("event_id", "=", event.id)]):
                Line.create(
                    {
                        "employee_id": emp.id,
                        "name": event.name,
                        "date_start": event.date_begin.date(),
                        "date_end": event.date_end.date(),
                        "line_type_id": training.id if training else False,
                        "course_type": "onsite",
                        "event_id": event.id,
                    }
                )
            if event.his_kit_product_id and not reg.his_kit_move_id:
                reg.his_kit_move_id = reg._his_take_kit(event.his_kit_product_id)

    def _his_take_kit(self, product):
        company = self.event_id.company_id or self.env.company
        warehouse = self.env["stock.warehouse"].sudo().search([("company_id", "=", company.id)], limit=1)
        move = (
            self.env["stock.move"]
            .sudo()
            .create(
                {
                    "product_id": product.id,
                    "product_uom_qty": 1,
                    "product_uom": product.uom_id.id,
                    "location_id": warehouse.lot_stock_id.id,
                    "location_dest_id": product.with_company(company).property_stock_inventory.id,
                    "company_id": company.id,
                    "origin": _("Induction: %s", self.event_id.name),
                }
            )
        )
        move._action_confirm()
        move.quantity = 1
        move.picked = True
        move._action_done()
        return move
