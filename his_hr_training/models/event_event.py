from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

PROVIDER_KINDS = [("school", "Approved School"), ("htc", "HTC (internal)"), ("inhouse", "In-house (no cost)")]


class EventEvent(models.Model):
    """Une session de formation est un evenement de type « Training », a cote
    de l'integration (vague 1) : meme moteur, memes salles."""

    _inherit = "event.event"

    his_room_id = fields.Many2one("his.hr.training.room", string="Room", index="btree_not_null")
    his_is_training = fields.Boolean(compute="_compute_his_is_training", store=True)
    his_plan_line_id = fields.Many2one("his.hr.training.plan.line", string="Plan Line", index="btree_not_null")
    his_theme_id = fields.Many2one("his.hr.training.theme", string="Theme")
    his_provider_kind = fields.Selection(PROVIDER_KINDS, string="Provider Kind")
    his_provider_id = fields.Many2one("res.partner", string="Provider")
    his_trainer_id = fields.Many2one("res.partner", string="Trainer")
    his_currency_id = fields.Many2one("res.currency", compute="_compute_his_currency_id", string="Training Currency")
    his_cost = fields.Monetary(string="Cost (excl. tax)", currency_field="his_currency_id")

    @api.depends("event_type_id")
    def _compute_his_is_training(self):
        training = self.env.ref("his_hr_training.event_type_training", raise_if_not_found=False)
        for event in self:
            event.his_is_training = bool(training) and event.event_type_id == training

    @api.depends("company_id")
    def _compute_his_currency_id(self):
        for event in self:
            event.his_currency_id = (event.company_id or self.env.company).currency_id

    def _his_records_history(self):
        return super()._his_records_history() or self.his_is_training

    def _his_is_cancelled(self):
        return self.kanban_state == "cancel"

    @api.constrains("his_room_id", "date_begin", "date_end", "kanban_state")
    def _check_his_room_overlap(self):
        for event in self.filtered(lambda e: e.his_room_id and not e._his_is_cancelled()):
            others = (
                self.sudo()
                .search(
                    [
                        ("id", "!=", event.id),
                        ("his_room_id", "=", event.his_room_id.id),
                        ("date_begin", "<", event.date_end),
                        ("date_end", ">", event.date_begin),
                    ]
                )
                .filtered(lambda e: not e._his_is_cancelled())
            )
            if others:
                raise ValidationError(
                    _(
                        "%(room)s is already booked by %(other)s at that time.",
                        room=event.his_room_id.name,
                        other=others[0].name,
                    )
                )

    @api.onchange("his_room_id", "seats_max")
    def _onchange_his_room_capacity(self):
        if self.his_room_id.capacity and self.seats_max and self.seats_max > self.his_room_id.capacity:
            return {
                "warning": {
                    "title": _("Room too small"),
                    "message": _(
                        "%(room)s seats %(capacity)s people.",
                        room=self.his_room_id.name,
                        capacity=self.his_room_id.capacity,
                    ),
                }
            }
