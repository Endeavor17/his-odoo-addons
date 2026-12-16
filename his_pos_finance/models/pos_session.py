# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

# Pose dans le contexte par l'ouverture et la fermeture : un objet, qu'un appel RPC ne peut pas fournir.
TILL_STEP = object()
# Ce que la caisse ecrit hors de ces etapes (comptage, notes, caissier) ; tout le reste y est refuse.
TILL_FREE = {
    "state",  # vers « closing_control » seulement
    "stop_at",
    "opening_notes",
    "closing_notes",
    "employee_id",
    "name",
    "login_number",
    "access_token",
    "cash_register_balance_end_real",
}
CLOSED_FREE = {"employee_id", "access_token"}


class PosSession(models.Model):
    _inherit = "pos.session"

    his_discrepancy_ids = fields.One2many("his.cash.discrepancy", "session_id", string="Cash Discrepancies")

    # ------------------------------------------------------------------
    # Les soldes et la cloture ne changent que par les etapes de la caisse :
    # sinon un manquant disparaitrait sans fiche d'ecart.
    # ------------------------------------------------------------------

    def _his_till_step(self):
        return self.with_context(his_till_step=TILL_STEP)

    def _his_raise_balances(self):
        raise AccessError(_("Till balances change only by opening, counting and closing the till."))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            # Le coeur cree la session en sudo : rien d'autre que la caisse ne vient de l'appelant, et chaque
            # depart est dit ici, sinon un default_* du contexte ou une valeur par defaut personnelle le fixerait.
            if any(vals.keys() - {"config_id", "user_id"} for vals in vals_list):
                self._his_raise_balances()
            start = {
                "user_id": self.env.uid,
                "state": "opening_control",
                "rescue": False,
                "cash_register_balance_start": 0,
                "cash_register_balance_end_real": 0,
                "cash_real_transaction": 0,
                **{
                    name: []
                    for name, field in self._fields.items()
                    if field.type in ("one2many", "many2many") and field.store is not False and not field.compute
                },
            }
            start = {k: v for k, v in start.items() if not self._fields[k].related}
            default_config = self.env.context.get("default_config_id")
            vals_list = [{"config_id": vals.get("config_id") or default_config, **start} for vals in vals_list]
            self.env["pos.config"].browse([vals["config_id"] for vals in vals_list])._his_check_cashier()
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and self.env.context.get("his_till_step") is not TILL_STEP:
            closed = any(session.state == "closed" for session in self)
            free = CLOSED_FREE if closed else TILL_FREE
            if any(f not in free and not f.startswith(("message_", "activity_")) for f in vals) or (
                vals.get("state", "closing_control") != "closing_control"
            ):
                self._his_raise_balances()
        return super().write(vals)

    def action_pos_session_open(self):
        return super(PosSession, self._his_till_step()).action_pos_session_open()

    def _validate_session(self, balancing_account=False, amount_to_balance=0, bank_payment_method_diffs=None):
        return super(PosSession, self._his_till_step())._validate_session(
            balancing_account, amount_to_balance, bank_payment_method_diffs
        )

    def delete_cash_in_out(self, absl_id, partner_id):
        # Le coeur supprime en sudo : la regle de la ligne est donc verifiee ici, pour tout le monde.
        self.env["account.bank.statement.line"].browse(absl_id).sudo(False)._his_check_till_line()
        raise UserError(_("Cash enters a till only from Finance, and leaves it only by a hand over to Finance."))

    def try_cash_in_out(self, _type, amount, reason, partner_id, extras):
        # Procedure §4.1 : une caisse ne paie ni achat ni fournisseur ; les
        # especes n'en sortent que par un versement a la Finance.
        raise UserError(_("Cash enters a till only from Finance, and leaves it only by a hand over to Finance."))

    def _his_cash_gap(self):
        return self.config_id.cash_control and not self.currency_id.is_zero(self.cash_register_difference)

    def close_session_from_ui(self, bank_payment_method_diff_pairs=None):
        # Decision 1 : le caissier ferme lui-meme, mais explique tout ecart. Pas
        # dans _cannot_close_session : Odoo l'appelle aussi avant d'enregistrer
        # le comptage et la note (post_closing_cash_details).
        self.ensure_one()
        if self._his_cash_gap() and not (self.closing_notes or "").strip():
            return {"successful": False, "message": _("Explain the cash difference before closing."), "redirect": False}
        return super().close_session_from_ui(bank_payment_method_diff_pairs)

    def _post_statement_difference(self, amount):
        avant = self.statement_line_ids
        res = super()._post_statement_difference(amount)
        nouvelle = self.statement_line_ids - avant
        if nouvelle:
            # Odoo vient de passer l'ecart sur le compte d'ecart du journal
            # (476000, his_pos_finance.hooks) : c'est l'ecriture provisoire.
            self.env["his.cash.discrepancy"].his_open(
                "closing",
                self.cash_journal_id,
                # le solde attendu recalcule inclurait deja la ligne d'ecart
                expected=self.cash_register_balance_end_real - amount,
                counted=self.cash_register_balance_end_real,
                provisional_move=nouvelle.move_id,
                explanation=self.closing_notes or "",
                **self._his_links(),
            )
        return res

    def _set_opening_control_data(self, cashbox_value, notes):
        attendu = self.cash_register_balance_start
        self = self._his_till_step()
        res = super()._set_opening_control_data(cashbox_value, notes)
        ecart = cashbox_value - attendu
        if self.cash_journal_id and not self.currency_id.is_zero(ecart):
            # Odoo ne passe rien pour un ecart d'ouverture : il disparaitrait des
            # livres. On garde le report de la veille et la ligne porte l'ecart ;
            # sinon il serait compte deux fois dans le solde attendu.
            self.cash_register_balance_start = attendu
            journal = self.cash_journal_id
            ligne = (
                self.env["account.bank.statement.line"]
                .sudo()
                .with_context(no_retrieve_partner=True)
                .create(
                    {
                        "journal_id": journal.id,
                        "amount": ecart,
                        "date": fields.Date.context_today(self),
                        "pos_session_id": self.id,
                        "payment_ref": _("Opening difference (%s)", self.config_id.name),
                        "counterpart_account_id": (
                            journal.loss_account_id if ecart < 0 else journal.profit_account_id
                        ).id,
                    }
                )
            )
            self.env["his.cash.discrepancy"].his_open(
                "opening",
                journal,
                expected=attendu,
                counted=cashbox_value,
                provisional_move=ligne.move_id,
                explanation=notes or "",
                **self._his_links(),
            )
        return res

    def _his_links(self):
        return {
            "session_id": self.id,
            "holder_id": self.user_id.id,
            "holder_employee_id": self.employee_id.id,
        }
