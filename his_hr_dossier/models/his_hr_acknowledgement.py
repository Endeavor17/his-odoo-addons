import base64
import hashlib
import secrets
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .lang import his_detached_mail, his_lang


def _normalize(name):
    return " ".join((name or "").split()).casefold()


class HisHrAcknowledgement(models.Model):
    """Une decharge : qui a accepte quoi, quand, depuis ou, et sur QUEL document
    (empreinte du PDF montre). La valeur juridique de la decharge electronique
    restant a confirmer, le scan papier complete l'etape tout autant."""

    _name = "his.hr.acknowledgement"
    _description = "HR Acknowledgement"
    _inherit = ["mail.thread"]
    _order = "id desc"

    name = fields.Char(required=True)
    # restrict : une decharge signee est une preuve, elle survit au salarie.
    # Vide pour une recrue qui n'est pas encore salariee : signer_* fait foi.
    employee_id = fields.Many2one("hr.employee", index=True, ondelete="restrict")
    signer_name = fields.Char(string="Signer", required=True, readonly=True)
    signer_email = fields.Char(readonly=True)
    res_model = fields.Char(string="Source Model", index=True)
    res_id = fields.Many2oneReference(string="Source", model_field="res_model", index=True)
    # Le PDF peut porter le salaire (contrat) : RH administrative et paie seulement.
    document = fields.Binary(
        attachment=True, readonly=True, groups="his_hr_dossier.group_hr_admin,his_hr_dossier.group_hr_payroll"
    )
    document_name = fields.Char()
    document_sha256 = fields.Char(string="Document Fingerprint", readonly=True)
    token = fields.Char(readonly=True, copy=False, index=True, groups="base.group_system")
    # Le lien vaut signature : seul l'administrateur le lit (le gabarit est
    # rendu en sudo).
    link_url = fields.Char(compute="_compute_link", groups="base.group_system")
    recipient_email = fields.Char(related="signer_email")
    expires_on = fields.Date(readonly=True)
    state = fields.Selection(
        [
            ("pending", "Pending"),
            ("signed", "Signed Online"),
            ("paper", "Signed on Paper"),
            ("expired", "Expired"),
            ("cancelled", "Cancelled"),
        ],
        default="pending",
        required=True,
        tracking=True,
    )
    signed_name = fields.Char(readonly=True)
    signed_at = fields.Datetime(readonly=True)
    signed_ip = fields.Char(string="Signed From", readonly=True)
    paper_scan = fields.Binary(
        string="Signed Paper Scan",
        attachment=True,
        groups="his_hr_dossier.group_hr_admin,his_hr_dossier.group_hr_payroll",
    )
    is_done = fields.Boolean(compute="_compute_is_done")

    _token_uniq = models.Constraint("unique(token)", "This link already exists.")

    def write(self, vals):
        # L'etat et les traces de signature ne changent que par les methodes (sudo).
        if not self.env.su and set(vals) - {"paper_scan", "message_main_attachment_id"}:
            raise AccessError(_("An acknowledgement only changes through its buttons."))
        return super().write(vals)

    def _his_is_expired(self):
        self.ensure_one()
        return self.state == "expired" or (
            self.state == "pending" and self.expires_on and self.expires_on < fields.Date.today()
        )

    def _his_cancel_pending(self):
        self.sudo().filtered(lambda a: a.state in ("pending", "expired")).write({"state": "cancelled"})

    @api.depends("state")
    def _compute_is_done(self):
        for ack in self:
            ack.is_done = ack.state in ("signed", "paper")

    def _compute_link(self):
        base = self.env["ir.config_parameter"].sudo().get_param("web.base.url")
        for ack in self:
            token = ack.sudo().token
            ack.link_url = "%s/his/hr/ack/%s" % (base, token) if token else False

    # --- Demande ----------------------------------------------------------

    def _his_new_token_vals(self):
        days = int(self.env["ir.config_parameter"].sudo().get_param("his_hr.ack_expiry_days", 30) or 30)
        return {"token": secrets.token_urlsafe(32), "expires_on": fields.Date.today() + timedelta(days=days)}

    @api.model
    def _his_request(
        self, record, name, report_xmlid, employee=None, signer_name=None, signer_email=None, send_link=True
    ):
        """Demande une decharge. Sans salarie (recrue avant signature), le nom
        et l'adresse du signataire sont donnes par l'appelant. Sans lien
        (send_link=False) : remise en main propre, le scan signe fait foi."""
        emp = (employee or self.env["hr.employee"]).sudo()
        lang = his_lang(self.env, emp.user_id.lang, emp.work_contact_id.lang)
        pdf = self.env["ir.actions.report"].with_context(lang=lang)._his_render_pdf(report_xmlid, record.ids)
        ack = self.sudo().create(
            dict(
                self._his_new_token_vals() if send_link else {},
                name=name,
                employee_id=emp.id,
                signer_name=signer_name or emp.name,
                signer_email=signer_email or emp.private_email or emp.work_email,
                res_model=record._name,
                res_id=record.id,
                document=base64.b64encode(pdf),
                document_name="%s.pdf" % name,
                document_sha256=hashlib.sha256(pdf).hexdigest(),
            )
        )
        if send_link:
            ack._his_send_link()
        return ack.with_env(self.env)

    def _his_send_link(self):
        template = self.env.ref("his_hr_dossier.mail_template_ack_request").sudo()
        for ack in self.sudo():
            if ack.recipient_email:
                emp = ack.employee_id
                lang = his_lang(self.env, emp.user_id.lang, emp.work_contact_id.lang)
                # Le lien vaut signature : hors de l'historique de la decharge, que lit toute la RH.
                admin = (emp.company_id or self.env.company)._his_hr_user("admin")
                template.with_context(lang=lang).send_mail(ack.id, email_values=his_detached_mail(admin))

    def action_resend(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_admin")):
            raise AccessError(_("Only HR Administration sends the link again."))
        # Une decharge remise en main propre n'a jamais eu de lien : elle n'en recoit pas.
        for ack in self.filtered(lambda a: a.state in ("pending", "expired") and a.expires_on):
            ack.sudo().write(dict(self._his_new_token_vals(), state="pending"))
            ack._his_send_link()

    # --- Signature --------------------------------------------------------

    def _his_sign(self, typed_name, ip):
        """Signature par le lien. False si le lien n'est plus valable ou si le
        nom tape n'est pas celui du salarie : jamais d'exception vers la page."""
        self.ensure_one()
        ack = self.sudo()
        if ack.state != "pending" or ack._his_is_expired():
            return False
        if not typed_name or _normalize(typed_name) != _normalize(ack.signer_name):
            return False
        ack.write(
            {"state": "signed", "signed_name": typed_name.strip(), "signed_at": fields.Datetime.now(), "signed_ip": ip}
        )
        ack._his_notify_source()
        return True

    def action_mark_paper(self):
        for ack in self:
            if not ack.paper_scan:
                raise UserError(_("Attach the scan of the signed paper first."))
            if ack.state in ("signed", "paper"):
                continue
            ack.sudo().state = "paper"
            ack._his_notify_source()

    def _his_notify_source(self):
        for ack in self:
            if not ack.res_model or ack.res_model not in self.env:
                continue
            source = self.env[ack.res_model].browse(ack.res_id).exists()
            if source and hasattr(source, "_his_on_acknowledged"):
                source._his_on_acknowledged(ack)

    @api.model
    def _cron_expire(self):
        self.sudo().search([("state", "=", "pending"), ("expires_on", "<", fields.Date.today())]).write(
            {"state": "expired"}
        )
