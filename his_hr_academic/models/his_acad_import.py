import hashlib
import json
import logging
import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

_logger = logging.getLogger(__name__)

SOURCES = [
    ("flp", "FLP sheet"),
    ("registrar_catalogue", "Registrar catalogue"),
    ("registrar_attendance", "Registrar attendance"),
    ("cv_pool", "CV pool"),
    ("n8n_failure", "n8n failure"),
]
STATES = [("received", "Received"), ("applied", "Applied"), ("review", "Needs Review"), ("error", "Error")]


# W6 (DATA BASE CVs) : libelles arabes du formulaire -> code de rang, dans l'ordre de test.
CV_RANKS = (
    ("التعليم العالي", "PROF"),
    ('محاضر "أ"', "MCA"),
    ('محاضر "ب"', "MCB"),
    ('مساعد "أ"', "MAA"),
    ('مساعد "ب"', "MAB"),
    ("دكتور متخرج", "PHD"),
    ("طالب دكتوراه", "PHD"),
    ("معين", "VAC"),
)
CV_FLUENT = ("بطلاقة", "طلاقة")  # R4-4
CV_LANGS = {"Arabic Proficiency": "ar", "French Proficiency": "fr", "English Proficiency": "en"}
CV_DAYS = {"saturday": "sat", "sunday": "sun", "monday": "mon", "tuesday": "tue", "wednesday": "wed", "thursday": "thu"}
CV_SLOT = re.compile(r"(\w+)\s+(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})")
NOON = 12 * 60 + 30


def _cv(data, column):
    value = str(data.get(column) or "").strip()
    return "" if value == "-" else value


def _check_integration(env):
    if not (env.su or env.user.has_group("his_hr_academic.group_acad_integration")):
        raise AccessError(_("Only the academic integration account sends sheet rows."))


def _faculty_affairs_user(env):
    """Premier compte actif des Affaires professorales : il recoit les alertes."""
    group = env.ref("his_hr_academic.group_acad_hr")
    return group.sudo().all_user_ids.filtered(lambda u: u.active and not u.share).sorted("id")[:1]


class HisAcadImport(models.Model):
    """One row of an outside sheet, as n8n sent it. Keyed on (source, key) with a
    content hash, so a retry or a re-read of an unchanged row changes nothing."""

    _name = "his.acad.import"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Academic Import Row"
    _order = "write_date desc, id desc"
    _rec_name = "key"

    source = fields.Selection(SOURCES, required=True, readonly=True)
    key = fields.Char(required=True, readonly=True, index=True)
    payload = fields.Json(readonly=True)
    payload_hash = fields.Char(size=64, readonly=True)
    state = fields.Selection(STATES, default="received", required=True, readonly=True)
    message = fields.Text(readonly=True)
    res_model = fields.Char(string="Target Model", readonly=True)
    res_id = fields.Integer(string="Target Record", readonly=True)
    resolution = fields.Json(readonly=True, help="A person's choice for a row that needed review, reused next time.")

    _source_key_unique = models.Constraint("UNIQUE(source, key)", "This row was already received.")

    @api.model
    def submit(self, source, rows):
        """Called by n8n (JSON-2). rows = [{"key": str, "data": dict}]. Returns the count per outcome."""
        _check_integration(self.env)
        if source not in dict(SOURCES) or source == "n8n_failure":
            raise ValueError(f"Unknown source: {source}")
        if any(not isinstance(row, dict) or not str(row.get("key") or "").strip() for row in rows):
            raise ValueError("Each row needs a key.")
        if any(not isinstance(row.get("data") or {}, dict) for row in rows):
            raise ValueError("Each row's data is an object.")
        counts = dict.fromkeys(("applied", "unchanged", "review", "error", "received"), 0)
        # A sheet row is not a conversation: no creation note, no follower.
        Import = self.sudo().with_context(mail_create_nolog=True, mail_create_nosubscribe=True)
        has_handler = hasattr(Import, f"_his_apply_{source}")
        for row in rows:
            key = str(row["key"]).strip()
            if source == "cv_pool":
                # La cle (un e-mail) est une donnee personnelle : seule son empreinte reste.
                key = hashlib.sha256(key.lower().encode()).hexdigest()
            data = row.get("data") or {}
            digest = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            rec = Import.search([("source", "=", source), ("key", "=", key)], limit=1)
            # Same content already handled: nothing to do. An error is retried, and so is a row
            # received before its source had a handler.
            if (
                rec
                and rec.payload_hash == digest
                and (rec.state in ("applied", "review") or (rec.state == "received" and not has_handler))
            ):
                counts["unchanged"] += 1
                continue
            vals = {"payload": data, "payload_hash": digest, "state": "received", "message": False}
            if rec:
                rec.write(vals)
            else:
                rec = Import.create({"source": source, "key": key, **vals})
            rec._his_apply()
            counts[rec.state] += 1
        return counts

    def _his_apply(self):
        """Run the source's handler (added by the process PRs) inside a savepoint:
        a failure leaves no partial write and marks the row in error."""
        self.ensure_one()
        handler = getattr(self, f"_his_apply_{self.source}", None)
        if handler is None:
            return
        try:
            with self.env.cr.savepoint():
                handler()
                if self.state == "received":
                    self.state = "applied"
        except Exception as exc:  # pylint: disable=broad-exception-caught
            _logger.warning("Academic import %s/%s failed: %s", self.source, self.key, exc)
            self.write({"state": "error", "message": str(exc)})

    @api.model
    def report_failure(self, workflow, message, key=""):
        """Called by the n8n error workflow (W0). One row per failing workflow and row
        key: a repeat updates it and its chatter; one open to-do for Faculty Affairs."""
        _check_integration(self.env)
        Import = self.sudo().with_context(mail_create_nolog=True, mail_create_nosubscribe=True)
        full_key = f"{workflow}:{key or ''}"
        rec = Import.search([("source", "=", "n8n_failure"), ("key", "=", full_key)], limit=1)
        vals = {"payload": {"workflow": workflow, "key": key}, "state": "error", "message": message}
        if rec:
            rec.write(vals)
        else:
            rec = Import.create({"source": "n8n_failure", "key": full_key, **vals})
        rec.message_post(body=message)
        user = _faculty_affairs_user(self.env)
        if not user:
            _logger.warning("n8n failure %s: no Faculty Affairs user to notify", workflow)
        elif not rec.activity_ids:
            rec.activity_schedule(
                "mail.mail_activity_data_todo",
                user_id=user.id,
                summary=_("n8n workflow failed: %(workflow)s", workflow=workflow),
                note=message,
            )
        return rec.id

    # --- W6 : vivier de CV des Affaires professorales (une seule fois) ---------------------

    @api.model
    def _his_cv_rank(self, label):
        first = _cv({"r": label}, "r").split(",")[0]
        return next((code for text, code in CV_RANKS if text in first), False)

    def _his_cv_catalogue(self, model, names):
        """Names (or codes) -> active catalogue records, in order; the rest as text."""
        Model = self.env[model].sudo()
        found, rest = Model, []
        for name in names:
            rec = Model.search(["|", ("code", "=", name), ("name", "=", name)], limit=1)
            if rec:
                found |= rec
            else:
                rest.append(name)
        return found, rest

    def _his_cv_values(self, data):
        from .hr_applicant import MAX_WISHES  # import circulaire au chargement

        dayparts = self.env["his.acad.daypart"].sudo()
        wanted = set()
        for day, h1, m1, h2, m2 in CV_SLOT.findall(_cv(data, "Availability")):
            weekday = CV_DAYS.get(day.lower())
            if weekday and int(h1) * 60 + int(m1) < NOON:
                wanted.add((weekday, "morning"))
            if weekday and int(h2) * 60 + int(m2) > NOON:
                wanted.add((weekday, "afternoon"))
        dayparts = dayparts.search([]).filtered(lambda d: (d.weekday, d.period) in wanted)
        specs, other_specs = self._his_cv_catalogue(
            "his.academic.specialty", [s.strip() for s in _cv(data, "HIS Specialty").split(",") if s.strip()]
        )
        wishes = [
            re.sub(r"\s*\(studied_before:.*\)\s*$", "", re.sub(r"^\s*\d+\.\s*", "", w)).strip()
            for w in _cv(data, "HIS Modules (ranked)").split(" | ")
        ]
        modules, other_modules = self._his_cv_catalogue("his.academic.module", [w for w in wishes if w])
        other_modules += modules[MAX_WISHES:].mapped("name")
        faculty = self.env["his.faculty"].sudo().search([("code", "=", _cv(data, "Faculty"))], limit=1)
        langs = {code: _cv(data, column) in CV_FLUENT for column, code in CV_LANGS.items()}
        return {
            "partner_name": _cv(data, "Full Name (FR)") or _cv(data, "Full Name (AR)"),
            "email_from": _cv(data, "Personal Email") or _cv(data, "Professional Email") or False,
            "partner_phone": _cv(data, "Phone")[:40] or False,
            "his_acad_faculty_id": faculty.id,
            "his_acad_specialty_id": specs[:1].id,
            "his_acad_grade": self._his_cv_rank(_cv(data, "Academic Rank")),
            "his_acad_wish_ids": [(5, 0, 0)]
            + [(0, 0, {"sequence": rank, "module_id": m.id}) for rank, m in enumerate(modules[:MAX_WISHES], 1)],
            "his_acad_wishes_text": "\n".join(other_specs + other_modules)[:2000] or False,
            "his_acad_daypart_ids": [(6, 0, dayparts.ids)],
            "his_acad_teach_ar": langs["ar"],
            "his_acad_teach_fr": langs["fr"],
            "his_acad_teach_en": langs["en"],
            "his_pool_consent": _cv(data, "Consent: Accuracy") == "Yes"
            and _cv(data, "Consent: Data Processing") == "Yes",
        }

    def _his_apply_cv_pool(self):
        """R4-3: rows with both consents, or active teachers; Excluded never. A skipped row keeps
        no personal data (only its hash, so a re-send is "unchanged"). R4-7: job_acad_pool."""
        from .hr_applicant import FORM_STATES  # import circulaire au chargement

        data = self.payload or {}
        status = _cv(data, "Status")
        consent = _cv(data, "Consent: Accuracy") == "Yes" and _cv(data, "Consent: Data Processing") == "Yes"
        Applicant = self.env["hr.applicant"].sudo().with_context(active_test=False, his_acad_form_filled=True)
        app = Applicant.browse(self.res_id if self.res_model == "hr.applicant" else 0).exists()
        skipped = "excluded" if status == "Excluded" else (False if consent or status == "Active" else "no consent")
        pool = self.env.ref("his_hr_academic.job_acad_pool")
        if skipped:
            self.write({"payload": {"skipped": skipped}, "message": skipped})
            if app and app.active and app.his_acad_state in FORM_STATES and app.job_id == pool:
                self._his_cv_erase(app)
            elif app:
                self.write(
                    {"state": "review", "message": f"{skipped}: the applicant is past the CV pool, check by hand."}
                )
            return
        vals = self._his_cv_values(data)
        if not vals["partner_name"]:
            raise ValueError("The row has no name.")
        if not app:
            app = Applicant.create({"partner_name": vals["partner_name"], "job_id": pool.id})
            self.write({"res_model": "hr.applicant", "res_id": app.id})
        elif app.partner_name != vals["partner_name"]:
            # La meme cle pour un autre nom (adresse partagee) : jamais ecraser une autre personne.
            self.write({"state": "review", "message": "Same key, another name: check by hand."})
            return
        elif not app.active or app.his_acad_state not in FORM_STATES:
            # Retenue, fusionnee ou sortie du vivier : la ligne ne la reecrit pas.
            self.message = "Applicant archived or past the CV pool: not updated."
            return
        app.write({**vals, "his_acad_state": "in_pool"})
        app._his_link_person()
        app._his_acad_log("Imported from the CV pool")

    def _his_cv_erase(self, app):
        """Consent withdrawn (Law 18-07): the pool applicant, its decision lines and the person
        record this import created go; a person used elsewhere stays."""
        person = app.his_staff_person_id
        Step = self.env["his.acad.step"].sudo()
        Step.search([("res_model", "=", app._name), ("res_id", "=", app.id)]).unlink()
        app.unlink()
        self.write({"res_model": False, "res_id": 0})
        Applicant = self.env["hr.applicant"].sudo().with_context(active_test=False)
        if (
            person
            and person.create_uid.id == self.env.uid
            and person.match_method == "new"
            and not Applicant.search_count([("his_staff_person_id", "=", person.id)])
        ):
            try:
                with self.env.cr.savepoint():
                    person.unlink()
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.warning("CV pool: person %s kept (still referenced)", person.id)
