import hashlib
import json
import logging
import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

from .his_person import TEACHER_TYPES

_logger = logging.getLogger(__name__)

SOURCES = [
    ("flp", "FLP sheet"),
    ("registrar_catalogue", "Catalogue (Faculty Affairs)"),
    ("registrar_attendance", "Registrar attendance"),
    ("cv_pool", "CV pool"),
    ("n8n_failure", "n8n failure"),
]
STATES = [("received", "Received"), ("applied", "Applied"), ("review", "Needs Review"), ("error", "Error")]
# La feuille du vivier garde ses six voeux (le formulaire web en demande trois).
IMPORT_MAX_WISHES = 6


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


FLP_LEVELS = ("L1", "L2", "L3", "M1", "M2")
FLP_UNITS = ("uef", "uem", "ued", "uet")
FLP_LANGS = ("ar", "fr", "en")
# Column holding the teacher's name, per source (the "Choose the Teacher" dialog reads it).
TEACHER_COLUMN = {"flp": "W", "registrar_attendance": "D"}
ATTENDANCE_MODES = ("classroom", "enhanced", "live", "flipped")
CATALOGUE_MODES = ("classroom", "enhanced", "live", "flipped", "digital")
MODULE_CODE = re.compile(r"[A-Za-z]{2,}[A-Za-z0-9]*\d[A-Za-z0-9]*")  # MIN211N: letters, then a digit somewhere


def _pct(value):
    """A Registrar progress cell: "71%" -> 0.71, a bare number as is; blank or a formula error
    (#DIV/0!) -> None (progress unknown)."""
    text = str(value if value is not None else "").strip().replace("\u00a0", "").replace(" ", "")
    if not text or text.startswith("#"):
        return None
    percent = text.endswith("%")
    try:
        number = float(text.rstrip("%").replace(",", "."))
    except ValueError:
        return None
    return number / 100 if percent else number


def _num(value):
    """A sheet number (raw, or formatted "10 000,00" / "10,000.00"); a formula error or text is
    an error, never a silent 0 (review 5.6 I5)."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip()
    for space in (" ", "\u00a0", "\u202f"):
        text = text.replace(space, "")
    if "," in text and "." in text:
        text = text.replace(",", "")
    try:
        return float(text.replace(",", ".") or 0)
    except ValueError:
        raise ValueError(f"Not a number in the sheet: {value!r}") from None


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
    # Registrar rows: last time W3 sent the row (unchanged ones too), so a row gone from the
    # sheet is told apart from current data (review 6.2 I2).
    last_seen = fields.Datetime(readonly=True)
    his_needs_person = fields.Boolean(
        string="Teacher to Name", readonly=True, help="The row waits for Faculty Affairs to name the teacher."
    )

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
            # A Registrar row in review is tried again: the line or the teacher may exist now
            # and the sheet stops changing at the end of the semester (review 6.2 M5).
            done = ("applied",) if source == "registrar_attendance" else ("applied", "review")
            seen = {"last_seen": fields.Datetime.now()} if source == "registrar_attendance" else {}
            if (
                rec
                and rec.payload_hash == digest
                and (rec.state in done or (rec.state == "received" and not has_handler))
            ):
                if seen:
                    rec.write(seen)
                counts["unchanged"] += 1
                continue
            vals = {"payload": data, "payload_hash": digest, "state": "received", "message": False, **seen}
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
        other_modules += modules[IMPORT_MAX_WISHES:].mapped("name")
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
            + [(0, 0, {"sequence": rank, "module_id": m.id}) for rank, m in enumerate(modules[:IMPORT_MAX_WISHES], 1)],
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

    # --- W1 : feuille FLP (Flipped), une ligne = un cours x un enseignant ---------------------

    def _his_teacher_person(self, name):
        """R5-7: the person a human chose for this HIS_ID while the sheet still shows the same
        name, else the one active teacher of exactly that name (case and spaces aside)."""
        Person = self.env["his.person"].sudo()
        resolution = self.resolution or {}
        chosen = Person.browse(resolution.get("person_id") or 0).exists().filtered("active")
        if chosen and resolution.get("name") == name:
            return chosen, ""
        candidates = Person.search(
            [("type_personne", "in", TEACHER_TYPES), "|", ("name", "ilike", name), ("nom_arabe", "ilike", name)]
        )
        key = name.casefold()
        people = candidates.filtered(
            lambda p: (
                key in {" ".join((p.name or "").split()).casefold(), " ".join((p.nom_arabe or "").split()).casefold()}
            )
        )
        if len(people) == 1:
            return people, ""
        return Person, (
            "Several teachers are named %s: choose one." if people else "No teacher named %s: choose the person."
        ) % name

    def _his_flp_module(self, code, data):
        """R5-5: the catalogue module (exact code, case aside), created from the row when the
        Registrar has not loaded it; an archived module is an error, never reused silently."""
        if code.startswith("#"):
            raise ValueError(f"The course cell holds a formula error: {code}")
        Module = self.env["his.academic.module"].sudo().with_context(active_test=False)
        module = Module.search([("code", "ilike", code)]).filtered(lambda m: m.code.casefold() == code.casefold())[:1]
        if module and not module.active:
            raise ValueError(f"Module {module.code} is archived in the catalogue.")
        if module:
            return module
        faculty = (
            self.env["his.faculty"]
            .sudo()
            .with_context(active_test=False)
            .search([("code", "=", _cv(data, "D"))], limit=1)
        )
        if not faculty:
            raise ValueError(f"Unknown department {_cv(data, 'D')!r} for the new module {code}.")
        level = _cv(data, "G").upper()
        unit = _cv(data, "J").lower()
        lang = _cv(data, "I").lower()
        return Module.create(
            {
                "code": code.upper(),
                "name": _cv(data, "C") or code,
                "faculty_id": faculty.id,
                "level": level if level in FLP_LEVELS else False,
                "unit_type": unit if unit in FLP_UNITS else False,
                "language": lang if lang in FLP_LANGS else False,
                "hours_lecture": _num(data.get("K")),
                "hours_td": _num(data.get("L")),
                "hours_tp": _num(data.get("M")),
                "weeks": int(_num(data.get("O"))),
            }
        )

    def _his_review(self, message, needs_person=False):
        self.write({"state": "review", "message": message, "his_needs_person": needs_person})

    # --- W2 : catalogue des Affaires professorales, une ligne = un module x un groupe x une methode --

    def _his_catalogue_semester(self, tab):
        """R7-1: the semester whose Catalogue Tab is this tab (case and spaces aside, no wildcard)."""
        key = " ".join(tab.split()).casefold()
        semesters = (
            self.env["his.academic.semester"]
            .sudo()
            .search([("his_acad_catalogue_tab", "!=", False)])
            .filtered(lambda s: " ".join(s.his_acad_catalogue_tab.split()).casefold() == key)
        )
        if len(semesters) != 1:
            raise ValueError(f"No single semester has the tab {tab!r}: set Catalogue Tab on the semester.")
        return semesters

    def _his_catalogue_module(self, code, data, faculty):
        """R7-3 (review 7.2 I1/I2): the module by code. A new one is made from the row; an existing
        one (on several rows, one per group, and maybe set by hand) is only FILLED where blank,
        never rewritten. Returns (module, differences with the row as text)."""
        Module = self.env["his.academic.module"].sudo().with_context(active_test=False)
        module = Module.search([("code", "=ilike", code)]).filtered(lambda m: m.code.casefold() == code.casefold())[:1]
        if module and not module.active:
            raise ValueError(f"Module {module.code} is archived in the catalogue.")
        level = _cv(data, "D").split("-")[0].upper()
        unit = _cv(data, "H").lower()
        weekly, total = _num(data.get("L")), _num(data.get("M"))
        vals = {
            "name": _cv(data, "F") or code,
            "level": level if level in FLP_LEVELS else False,
            "unit_type": unit if unit in FLP_UNITS else False,
            "hours_lecture": _num(data.get("I")),
            "hours_td": _num(data.get("J")),
            "hours_tp": _num(data.get("K")),
            "weeks": round(total / weekly) if weekly > 0 else 0,  # round(): 10.5 -> 10 (half to even)
        }
        if not module:
            return Module.create({"code": code.upper(), "faculty_id": faculty.id, **vals}), ""
        blanks = {k: v for k, v in vals.items() if v and not module[k]}
        if blanks:
            module.write(blanks)
        differs = [
            f"{module._fields[k].string}: {module[k]} / {v}"
            for k, v in vals.items()
            if v and module[k] and module[k] != v
        ]
        if module.faculty_id != faculty:
            differs.append(f"Faculty: {module.faculty_id.code} / {faculty.code}")
        return module, "; ".join(differs)

    def _his_catalogue_group(self, name, semester, faculty):
        Group = self.env["his.academic.group"].sudo()
        group = Group.search([("name", "=ilike", name), ("semester_id", "=", semester.id)]).filtered(
            lambda g: g.name.casefold() == name.casefold()
        )[:1]
        if group:
            return group
        parts = name.split("-")
        level, lang = parts[0].upper(), parts[-1].lower()
        return Group.create(
            {
                "name": name,
                "semester_id": semester.id,
                "faculty_id": faculty.id,
                "level": level if level in FLP_LEVELS else False,
                "language": lang if len(parts) > 1 and lang in FLP_LANGS else False,
            }
        )

    def _his_apply_registrar_catalogue(self):
        """W2 (R7-1..R7-3): one row of the semester's catalogue tab -> module(s), group, course(s)."""
        data = self.payload or {}
        semester = self._his_catalogue_semester(_cv(data, "tab"))
        group_name = " ".join(_cv(data, "E").split())
        cell = _cv(data, "G")
        if cell.startswith("#"):
            raise ValueError(f"The module code cell holds a formula error: {cell}")
        codes = [c for c in re.split(r"[,/;\s]+", cell) if c]
        if not codes:
            self._his_review("No module code in column G.")
            return
        if any(not MODULE_CODE.fullmatch(c) for c in codes):
            # review 7.2 I3: "MIN211N et MIN212N" must not make a module "ET"
            self._his_review(f"Column G is not a list of module codes: {cell}")
            return
        if not group_name:
            self._his_review("No group in column E.")
            return
        faculty = (
            self.env["his.faculty"]
            .sudo()
            .with_context(active_test=False)
            .search([("code", "=", _cv(data, "C"))], limit=1)
        )
        if not faculty:
            raise ValueError(f"Unknown department {_cv(data, 'C')!r}.")
        mode = _cv(data, "N").lower()
        if mode not in CATALOGUE_MODES:
            raise ValueError(f"Unknown teaching method {_cv(data, 'N')!r}.")
        group = self._his_catalogue_group(group_name, semester, faculty)
        Course = self.env["his.academic.course"].sudo().with_context(active_test=False)
        hours = {
            "hours_lecture": _num(data.get("I")),
            "hours_td": _num(data.get("J")),
            "hours_tp": _num(data.get("K")),
            "hours_total": _num(data.get("M")),
        }
        courses, differs = Course, []
        for code in codes:
            module, differ = self._his_catalogue_module(code, data, faculty)
            if differ:
                differs.append(f"{module.code} ({differ})")
            key = [("semester_id", "=", semester.id), ("group_id", "=", group.id), ("module_id", "=", module.id)]
            course = Course.search([*key, ("mode", "=", mode)], limit=1)
            if course:
                # A blank cell keeps the hours (final review M1): the sheet lines take them.
                course.write({k: v for k, v in hours.items() if v})
            else:
                course = Course.create(
                    {"semester_id": semester.id, "group_id": group.id, "module_id": module.id, "mode": mode, **hours}
                )
            courses |= course
        self.write({"res_model": "his.academic.course", "res_id": courses[:1].id})
        if differs:
            # The course is offered; Faculty Affairs check the module (sheet / catalogue).
            self._his_review("The row differs from the catalogue module, which was kept: " + ", ".join(differs))

    # --- W3 : presences du Registrar, une ligne = methode x groupe x module x enseignant ---------

    def _his_attendance_line(self, person, semester, mode, group, module):
        """R6-3: the teacher's line of that semester for the row's mode (Flipped -> the annex 02
        line), module title or code and group (when the line has one)."""
        Line = self.env["his.acad.sheet.line"].sudo()
        domain = [("sheet_id.person_id", "=", person.id), ("sheet_id.semester_id", "=", semester.id)]
        domain += [("flp_annex", "=", "02")] if mode == "flipped" else [("mode", "=", mode)]
        module_key, group_key = " ".join(module.split()).casefold(), group.strip().casefold()
        lines = Line.search(domain).filtered(
            lambda line: (
                line.contract_id.state != "cancelled"
                and line.sheet_id.state == "accepted"
                and not line.drop_state  # a replaced line, or a module dropped untaught, gets no row
                and module_key
                in {" ".join((line.module_id.name or "").split()).casefold(), (line.module_id.code or "").casefold()}
                and (not line.group_id or (line.group_id.name or "").strip().casefold() == group_key)
            )
        )
        exact = lines.filtered(lambda line: line.group_id)
        return exact if len(exact) == 1 else lines

    def _his_apply_registrar_attendance(self):
        """W3 (R6-2..R6-4): the Registrar's progress (`DW`) and teacher absences (`DY`) land on
        the matching sheet line. Odoo never reads the day codes (Director, 2026-12-12)."""
        data = self.payload or {}
        self.his_needs_person = False
        tab = " ".join(_cv(data, "tab").split())
        semester = (
            self.env["his.academic.semester"].sudo().search([("his_acad_attendance_tab", "=ilike", tab)], limit=1)
            if tab
            else None
        )
        if not semester:
            raise ValueError(f"No semester has the tab {tab!r}: set Registrar Attendance Tab on the semester.")
        mode = _cv(data, "A").lower()
        if mode == "digital":
            self.message = "Digital is paid from the FLP milestones: nothing changed."
            return
        if mode not in ATTENDANCE_MODES:
            raise ValueError(f"Unknown teaching method {_cv(data, 'A')!r}.")
        person, problem = self._his_teacher_person(" ".join(_cv(data, "D").split()))
        if problem:
            self._his_review(problem, needs_person=True)
            return
        line = self._his_attendance_line(person, semester, mode, _cv(data, "B"), _cv(data, "C"))
        if len(line) == 1 and self._his_table_done(line):
            # R6-4: an unchanged row never gets here; a changed or new one waits for a person.
            self._his_review("The pay table of this line is already generated: check by hand.")
            return
        if len(line) == 1 and line.att_import_id and line.att_import_id != self:
            # Two Registrar rows on one line (several groups, one line without a group): never
            # the last one wins silently (review 6.2 I1).
            # Neither row is paid as if alone: the pay line shows the attendance as missing (final review I3).
            line.write({"att_import_id": False, "att_progress": 0, "att_absences": 0})
            self._his_review(
                "Another Registrar row already feeds this line: justify or return the gap on the pay line."
            )
            return
        if len(line) != 1:
            self._his_review(
                "Several teaching lines match this row: justify or return the gap on the pay line."
                if line
                else "No teaching line for this row: justify or return the gap on the pay line."
            )
            return
        progress = _pct(data.get("DW"))
        if progress is None:
            line.write({"att_import_id": False, "att_progress": 0, "att_absences": 0})
            self.message = "Progress not readable (%s): attendance cleared." % (_cv(data, "DW") or "blank")
        else:
            if not 0 <= progress <= 2:
                raise ValueError(f"Progress out of range: {_cv(data, 'DW')!r} (a percentage is expected).")
            absences = _num(data.get("DY"))
            if absences < 0 or absences != int(absences):
                raise ValueError(f"Teacher absences must be a whole number: {_cv(data, 'DY')!r}.")
            absences = int(absences)
            line.write({"att_import_id": self.id, "att_progress": progress, "att_absences": absences})
        self.write({"res_model": line._name, "res_id": line.id})

    def _his_table_done(self, line):
        from .his_acad_pay import TABLE_DONE  # import circulaire au chargement

        return bool(
            self.env["his.acad.pay.line"]
            .sudo()
            .search_count([("sheet_line_id", "=", line.id), ("run_id.state", "in", TABLE_DONE)], limit=1)
        )

    def _his_flp_line(self, annex):
        return (
            self.env["his.acad.sheet.line"]
            .sudo()
            .search([("flp_key", "=", self.key), ("flp_annex", "=", annex)], limit=1)
        )

    def _his_flp_upsert(self, line, person, semester, vals, annex):
        """One FLP line (annex 01 content or annex 02 in-class, R6-5) created or updated.
        Returns (line, review message)."""
        from .his_acad_sheet import OPEN_STATES  # here: the sheet module imports this one

        if line and line.sheet_id.person_id != person and line.contract_id.state in (False, "cancelled"):
            # The row went to another teacher after the first one's contract was cancelled: the old
            # line stays with the cancelled contract as its history (review 5.6 I4).
            line.flp_key = False
            line = line.browse()
        if line:
            changed = line.sheet_id.person_id != person or any(
                line[k].id != v if k == "module_id" else line[k] != v for k, v in vals.items()
            )
            if changed:
                if line.sheet_id.person_id != person or line.contract_id.state not in OPEN_STATES:
                    # R5-8: never a silent change to a prepared contract (or another teacher's).
                    return line, "Changed after the contract was prepared: check by hand."
                overridden = line.hourly_rate != line._his_grid_rate()
                module_changed = line.module_id.id != vals["module_id"]
                line.write(vals)
                if module_changed:
                    line.rate_reason = False  # agreed for the other module
                if module_changed and not overridden:
                    line._his_set_rates()  # a Faculty Affairs rate is never replaced (R5-17)
                line.contract_id._his_refresh_documents()
            return line, ""
        Sheet = self.env["his.acad.sheet"].sudo()
        sheet = Sheet.search(
            [("person_id", "=", person.id), ("semester_id", "=", semester.id), ("source", "=", "flp")], limit=1
        ) or Sheet.create({"person_id": person.id, "semester_id": semester.id, "source": "flp", "state": "accepted"})
        line = (
            self.env["his.acad.sheet.line"]
            .sudo()
            .create({**vals, "sheet_id": sheet.id, "mode": "flipped", "flp_key": self.key, "flp_annex": annex})
        )
        self.env["his.acad.contract"]._his_from_lines(line)
        return line, ""

    def _his_apply_flp(self):
        """W1 (R5-5..R5-8, R6-5): an FLP row with a teacher and a course becomes a Flipped line
        (annex 01) on the teacher's FLP sheet for the FLP semester, plus an annex 02 line when the
        row has in-class hours (`AR`), then a contract or an amendment."""
        data = self.payload or {}
        self.his_needs_person = False
        semester = self.env["his.academic.semester"].sudo().search([("his_flp_current", "=", True)], limit=1)
        if not semester:
            raise ValueError("No semester receives the FLP rows: tick Receives FLP Rows on the semester.")
        line, line02 = self._his_flp_line("01"), self._his_flp_line("02")
        name = " ".join(_cv(data, "W").split())
        codes = re.split(r"[\s,;/+]+", _cv(data, "B"))
        code = codes[0] if codes else ""
        if not name or not code:
            if any(old.contract_id.state != "cancelled" for old in line | line02):
                self._his_review("Teacher or course removed from the sheet: check the contract.")
            else:
                self.message = "No teacher or no course code yet: nothing created."
            return
        hours, weeks = _num(data.get("K")), int(_num(data.get("O")))
        in_class = _num(data.get("AR"))
        person, problem = self._his_teacher_person(name)
        if problem:
            self._his_review(problem, needs_person=True)
            return
        module = self._his_flp_module(code, data)
        vals = {"module_id": module.id, "hours_lecture": hours, "weeks": weeks, "flp_course_ids": _cv(data, "B")}
        line, problem = self._his_flp_upsert(line, person, semester, vals, "01")
        if not problem and in_class > 0:
            # R6-5: the in-class part is one week of AR hours, on an HR-06 amendment.
            vals02 = {**vals, "hours_lecture": in_class, "weeks": 1}
            line02, problem = self._his_flp_upsert(line02, person, semester, vals02, "02")
        elif not problem and line02 and line02.contract_id.state not in (False, "cancelled"):
            problem = "In-class hours removed from the sheet: check the amendment."
        if not problem and in_class > 0 and not line02.contract_id:
            # Every annex 02 is an amendment of a live main contract (spec 5, Kinds): one may exist now.
            self.env["his.acad.contract"]._his_from_lines(line02)
            if not line02.contract_id:
                problem = "No live main contract for the in-class hours: check the teacher's contract."
        # Milestones are pay data, never a contract change (R6-5): stored at any time, review or not.
        if line:
            line.flp_done = _cv(data, "AL").upper() == "TRUE"
        if line02:
            line02.flp_done = _cv(data, "AX").upper() == "TRUE"
        if problem:
            self._his_review(problem)
            return
        self.write({"res_model": line._name, "res_id": line.id})
        total = _num(data.get("AC"))
        if total and abs(total - line.planned_amount) > 1:
            self.message = "Sheet total %s DA, Odoo %.2f DA: check the rate or the hours." % (
                data.get("AC"),
                line.planned_amount,
            )
