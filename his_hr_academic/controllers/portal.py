import base64
import re
from time import time
from urllib.parse import urlencode

from odoo import _, http
from odoo.addons.portal.controllers.portal import CustomerPortal
from odoo.exceptions import AccessDenied, UserError
from odoo.http import request
from odoo.modules.module import Manifest

from ..models.his_acad_import import _faculty_affairs_user
from ..models.his_acad_profile import MAX_ONLINE_WISHES
from ..models.his_person import TEACHER_TYPES
from ..models.hr_applicant import MAX_WISHES
from .application import HisAcadApplication, wishes_from_post
from .web import HisTeacherHome

MAX_PIECE = 5 * 1024 * 1024
# The file is checked by its first bytes AND its extension; it is stored under our own name.
SIGNATURES = {b"%PDF": ("pdf",), b"\xff\xd8\xff": ("jpg", "jpeg"), b"\x89PNG\r\n\x1a\n": ("png",)}
# The teacher sees a contract once Faculty Affairs sent it (R5-14).
VISIBLE_STATES = ("documents", "complete", "generated", "convened", "signing", "signed", "copies", "notified", "handed")
UPLOAD_STATES = ("missing", "rejected")
# Typed at login less than this ago (seconds), the temporary password is not asked again.
JUST_TYPED = 30 * 60


def western_digits(text):
    """A number typed with Arabic digits, as a phone link needs it."""
    return "".join(str(int(c)) if c.isdecimal() else c for c in text or "")


def whatsapp_number(text):
    """The number wa.me wants: international, digits only. A national number is an Algerian one."""
    digits = re.sub(r"^00", "", re.sub(r"\D", "", western_digits(text)))
    return re.sub(r"^(2130|0|(?=[567]\d{8}$))", "213", digits)


class TeacherPortal(CustomerPortal):
    """The teacher's space (R5-14): their sheets, contracts and pieces. Everything is read in
    sudo after checking that the record belongs to the logged-in person; no portal ACL."""

    def _his_contact(self):
        """Whom to contact, as an administrator set it; False when nothing is set."""
        get = request.env["ir.config_parameter"].sudo().get_param
        contact = {
            key: (get(f"his_hr_academic.contact_{key}") or "").strip() for key in ("name", "phone", "whatsapp", "email")
        }
        contact["whatsapp"] = whatsapp_number(contact["whatsapp"])
        contact["tel"] = re.sub(r"[^+\d]", "", western_digits(contact["phone"]))
        return any(contact.values()) and contact

    def _prepare_portal_layout_values(self):
        # Les pages du compte (accueil, coordonnees, securite) : pour un enseignant seulement.
        values = super()._prepare_portal_layout_values()
        if HisTeacherHome._his_is_teacher(request.env.uid):
            values["his_contact"] = self._his_contact()
        return values

    def _his_teacher_lang(self):
        """The website takes the language from the frontend_lang cookie first (often the public
        site's English): the teacher's pages follow the teacher's own language."""
        code = request.env["ir.http"].get_nearest_lang(request.env.user.lang)
        if code and code != request.lang.code:
            request.lang = request.env["res.lang"]._get_data(code=code)
            request.update_context(lang=code)
            request.future_response.set_cookie("frontend_lang", code)

    @http.route("/my/password", type="http", auth="user", methods=["GET", "POST"], website=True, multilang=False)
    def his_first_password(self, redirect=None, later=None, **post):
        """The password came from HIS: the teacher chooses their own, or later. Closed once it is theirs."""
        user = request.env.user
        if not HisTeacherHome._his_is_teacher(user.id):
            return request.redirect("/my")
        target = redirect or "/my/teaching"
        if target.partition("?")[0].rstrip("/").endswith(("/my/security", "/my/password")):
            target = "/my/teaching"  # rien de plus a y faire
        if later:
            request.session["his_password_later"] = user.id
        if later:
            return request.redirect(target)
        if not user.his_password_temporary:
            typed = (post.get("new1") or "").strip()
            if typed:  # envoye deux fois : le meme, ou un autre apres « retour » (celui-la n'est pas garde)
                kept = "password" if self._his_is_password(typed) else "password_kept"
                return request.redirect(f"/my/teaching?message={kept}")
            return request.redirect(target)
        self._his_teacher_lang()
        ask_old = time() - request.session.get("his_password_typed_at", 0) > JUST_TYPED
        error = None
        if request.httprequest.method == "POST":
            error = self._his_choose_password(post, ask_old)
            if not error:
                return request.redirect("/my/teaching?message=password" if target == "/my/teaching" else target)
        length = self._his_password_length()
        values = self._prepare_portal_layout_values()
        values.update(
            {
                "page_name": "first_password",
                "target": target,
                "later_url": "/my/password?" + urlencode({"later": 1, "redirect": target}),
                "ask_old": ask_old,
                "length_help": length and _("At least %(length)s characters.", length=length),
                "error": error,
            }
        )
        return request.render(
            "his_hr_academic.portal_first_password", values, headers={"X-Frame-Options": "SAMEORIGIN"}
        )

    @staticmethod
    def _his_password_length():
        return int(request.env["ir.config_parameter"].sudo().get_param("auth_password_policy.minlength") or 0)

    def _his_choose_password(self, post, ask_old):
        """Set the teacher's own password; the sentence to show when it is refused."""
        user = request.env.user
        new = (post.get("new1") or "").strip()
        length = self._his_password_length()
        if ask_old and "old" not in post:
            return _("Type the temporary password too. It is in the message from HIS.")
        if ask_old and not self._his_is_password((post.get("old") or "").strip()):
            return _("The temporary password is not right. It is in the message from HIS.")
        if not new:
            return _("Type your new password twice.")
        if new != (post.get("new2") or "").strip():
            return _("The two passwords are different. Type them again.")
        if len(new) < length:
            return _("Your new password must have at least %(length)s characters.", length=length)
        if self._his_is_password(new):
            return _("Choose a password different from the temporary one.")
        try:
            user._change_password(new)
        except UserError as e:
            return str(e)
        # Comme Odoo : la visite continue avec le nouveau mot de passe.
        request.session.session_token = user._compute_session_token(request.session.sid)
        return None

    @staticmethod
    def _his_is_password(text):
        """Is it the password of the person logged in?"""
        credential = {"login": request.env.user.login, "password": text, "type": "password"}
        try:
            return bool(text and request.env["res.users"]._check_credentials(credential, {"interactive": True}))
        except AccessDenied:
            return False

    def _his_person(self):
        user = request.env.user
        person = request.env["his.person"].sudo().search([("partner_id", "=", user.partner_id.id)], limit=1)
        # A staff member who teaches: core links their login to the employee's work contact.
        return person or user.sudo().employee_ids.person_id[:1]

    def _his_records(self):
        person = self._his_person()
        Contract = request.env["his.acad.contract"].sudo()
        if not person:
            return person, request.env["his.acad.sheet"].sudo(), Contract, request.env["his.hr.document"].sudo()
        sheets = (
            request.env["his.acad.sheet"]
            .sudo()
            .search([("person_id", "=", person.id), ("state", "in", ("sent", "accepted"))])
        )
        contracts = Contract.search([("person_id", "=", person.id), ("state", "in", VISIBLE_STATES)])
        pieces = (
            request.env["his.hr.document"]
            .sudo()
            .search([("employee_id", "in", contracts.employee_id.ids), ("type_id.his_academic", "=", True)])
            ._his_current_pieces()
        )
        return person, sheets, contracts, pieces

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if "teaching_count" in counters:
            person, sheets, contracts, _pieces = self._his_records()
            # Un renouvellement a remplir ou une attestation remise suffit a montrer la tuile.
            renewals = self._his_renewals(person).filtered(lambda r: r._his_can_answer())
            values["teaching_count"] = (
                len(sheets) + len(contracts) + len(renewals) + len(self._his_attestations(person))
            )
        return values

    @http.route("/my/teaching", type="http", auth="user", website=True, multilang=False)
    def his_teaching(self, **kw):
        self._his_teacher_lang()
        person, sheets, contracts, pieces = self._his_records()
        renewals = self._his_renewals(person)
        # Le pied de page du site mene aussi les etudiants ici.
        teaches = person and person.type_personne in TEACHER_TYPES
        values = self._prepare_portal_layout_values()
        values.update(
            {
                "page_name": "teaching",
                "person": person,
                "teaches": teaches,
                "his_contact": teaches and self._his_contact(),
                "sheets": sheets,
                "contracts": contracts,
                "pieces": pieces,
                "upload_states": UPLOAD_STATES,
                "message": kw.get("message"),
                "renewals": renewals,
                # Le dernier renouvellement ouvert porte la carte ; les autres sont des reponses passees.
                "path_renewal": renewals[:1],
                "path": renewals[:1] and renewals[:1]._his_next_step(),
                "attestations": self._his_attestations(person),
            }
        )
        return request.render("his_hr_academic.portal_teaching", values)

    def _his_attestations(self, person):
        # R8-7: the teacher sees an attestation once handed over, as the signed scan.
        Attestation = request.env["his.acad.attestation"].sudo()
        return Attestation.search([("person_id", "=", person.id), ("state", "=", "handed")]) if person else Attestation

    def _his_renewals(self, person):
        Renewal = request.env["his.acad.renewal"].sudo()
        return Renewal.search([("person_id", "=", person.id)]) if person else Renewal

    def _his_own_renewal(self, renewal_id):
        renewal = request.env["his.acad.renewal"].sudo().browse(renewal_id)
        # Les Affaires professorales saisissent la reponse d'un enseignant (papier, telephone).
        clerk = request.env.user.has_group("his_hr_academic.group_acad_hr") and renewal.exists()
        if not clerk and not self._his_own(renewal):
            raise request.not_found()
        return renewal

    @staticmethod
    def _his_int(value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _his_last_rank(wishes):
        """The last choice that holds something, a module or only an answer (0 years is one)."""
        used = [
            rank
            for rank, wish in enumerate(wishes, 1)
            if any(wish[key] for key in wish) or wish.get("years_taught") is not None
        ]
        return max(used, default=1)

    def _his_renewal_page(self, renewal, values=None, errors=(), saved=False):
        """10.1: the renewal survey; read only once closed (deadline passed or decided)."""
        self._his_teacher_lang()
        renewal = renewal.with_context(lang=request.env.lang)  # read before the language was known
        if values is None:
            values = renewal._his_survey_values()
        page = self._prepare_portal_layout_values()
        page.update(
            {
                "page_name": "teaching_renewal",
                "his_contact": self._his_contact(),
                "renewal": renewal,
                "can_answer": renewal._his_can_answer(),
                # Sans « A faire » : ce bloc est sur l'autre page, et celui qui ouvre celle-ci peut etre un agent.
                "path": renewal.answered_on and renewal._his_next_step(),
                "v": values,
                "last_rank": self._his_last_rank(values["wishes"]),
                "version": Manifest.for_addon("his_hr_academic")["version"],
                "errors": list(errors),
                "saved": saved,
                # Les listes du formulaire partage (profil, modules, Campus+).
                **HisAcadApplication()._form_choices(),
                "grades": request.env["his.acad.renewal"]._selection_his_acad_grade(),
            }
        )
        return request.render("his_hr_academic.portal_renewal", page)

    @http.route(
        "/my/teaching/renewal/<int:renewal_id>",
        type="http",
        auth="user",
        methods=["GET"],
        website=True,
        multilang=False,
    )
    def his_renewal(self, renewal_id, **kw):
        return self._his_renewal_page(self._his_own_renewal(renewal_id))

    @http.route(
        "/my/teaching/renewal/<int:renewal_id>",
        type="http",
        auth="user",
        methods=["POST"],
        website=True,
        multilang=False,
    )
    def his_renewal_answer(self, renewal_id, **post):
        renewal = self._his_own_renewal(renewal_id)
        values = {
            **HisAcadApplication()._values_from_post(post),
            "continue_wish": post.get("continue_wish"),
            "weekly_hours": self._his_int(post.get("weekly_hours")),
            "hours_unknown": bool(post.get("hours_unknown")),
            "comment": post.get("comment") or "",
        }
        errors = renewal._his_portal_answer(values)
        if not errors:
            return self._his_renewal_page(renewal, saved=True)
        # Montre comme tape : chaque choix a son rang, meme sans module, et les heures meme illisibles.
        typed = {
            **values,
            "wishes": wishes_from_post(post, "", MAX_WISHES, keep_empty=True),
            "online_wishes": wishes_from_post(post, "o", MAX_ONLINE_WISHES, keep_empty=True),
            "weekly_hours": post.get("weekly_hours") or "",
        }
        return self._his_renewal_page(renewal, typed, errors)

    def _his_own(self, record):
        person = self._his_person()
        return person and record.exists() and record.person_id == person

    @http.route("/my/teaching/contract/<int:contract_id>/pdf", type="http", auth="user", website=True, multilang=False)
    def his_teaching_contract_pdf(self, contract_id, **kw):
        contract = request.env["his.acad.contract"].sudo().browse(contract_id)
        if not self._his_own(contract) or contract.state not in VISIBLE_STATES:
            raise request.not_found()
        pdf = contract.pdf_id
        if not pdf:
            raise request.not_found()
        return request.make_response(
            base64.b64decode(pdf.datas),
            headers=[("Content-Type", "application/pdf"), ("Content-Disposition", http.content_disposition(pdf.name))],
        )

    @http.route(
        "/my/teaching/attestation/<int:attestation_id>/pdf", type="http", auth="user", website=True, multilang=False
    )
    def his_teaching_attestation_pdf(self, attestation_id, **kw):
        attestation = request.env["his.acad.attestation"].sudo().browse(attestation_id)
        if not self._his_own(attestation) or attestation.state != "handed" or not attestation.signed_scan:
            raise request.not_found()
        data = base64.b64decode(attestation.signed_scan)
        # The scan may be a PDF or a picture: served as what its first bytes say.
        ext = next((exts[0] for sig, exts in SIGNATURES.items() if data.startswith(sig)), "pdf")
        mimetype = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png"}[ext]
        name = f"{attestation.name.replace('/', '-')}.{ext}"
        return request.make_response(
            data, headers=[("Content-Type", mimetype), ("Content-Disposition", http.content_disposition(name))]
        )

    @http.route(
        "/my/teaching/piece/<int:doc_id>", type="http", auth="user", methods=["POST"], website=True, multilang=False
    )
    def his_teaching_piece(self, doc_id, file=None, **kw):
        doc = request.env["his.hr.document"].sudo().browse(doc_id)
        person = self._his_person()
        if (
            not person
            or not doc.exists()
            or not doc.type_id.his_academic
            or doc.employee_id.person_id != person
            or doc.state not in UPLOAD_STATES
        ):
            raise request.not_found()
        contract = (
            request.env["his.acad.contract"]
            .sudo()
            .search(
                [("employee_id", "=", doc.employee_id.id), ("state", "in", VISIBLE_STATES)], order="id desc", limit=1
            )
        )
        if not contract:
            raise request.not_found()
        data = file.read(MAX_PIECE + 1) if hasattr(file, "read") else b""
        name = (getattr(file, "filename", "") or "").lower()
        ext = next((exts for sig, exts in SIGNATURES.items() if data.startswith(sig)), ())
        if not data or len(data) > MAX_PIECE or not ext or not name.endswith(tuple("." + e for e in ext)):
            return request.redirect("/my/teaching?message=bad_file")
        doc.write({"file": base64.b64encode(data), "file_name": f"piece_{doc.id}.{ext[0]}", "state": "uploaded"})
        fa = _faculty_affairs_user(request.env)
        if fa:
            contract.activity_schedule(
                "mail.mail_activity_data_todo",
                user_id=fa.id,
                summary=fa._his_lang_env()._(
                    "Check the piece sent by %(teacher)s: %(piece)s",
                    teacher=contract.teacher_name,
                    piece=doc.type_id.name,
                ),
            )
        return request.redirect("/my/teaching?message=uploaded")
