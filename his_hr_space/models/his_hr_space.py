from datetime import datetime, time, timedelta

import pytz
from babel.dates import format_date
from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.addons.his_hr_training.models.his_hr_training_need import ACTIVE_STATES as NEED_ACTIVE
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools.mail import html_to_inner_content
from odoo.tools.misc import get_lang

from .mail_activity import HR_KINDS

MOBILITY_OVER = ("done", "refused", "cancelled")
# Une carte reste lisible : au-dela, « +N de plus ».
MAX_PEOPLE = 8
MAX_UPCOMING = 8
MAX_NEWS = 3
NEWS_CHARS = 200
OUT_DAYS = 7
UPCOMING_DAYS = 30
WELCOME_DAYS = 30
SHORT_DATE = "EEE d MMM"


class HisHrSpace(models.TransientModel):
    """Mon espace : calcule pour la personne connectee a chaque visite. Un salarie
    ne lit pas hr.employee, d'ou un enregistrement temporaire plutot que sa fiche.

    Une carte, un calcul : la mascotte lit le solde sans payer les autres cartes.
    Ce qui concerne d'autres personnes (absents, bienvenue, jours feries, annonces)
    est du texte echappe construit ici, jamais des enregistrements que le client relit."""

    _name = "his.hr.space"
    _description = "My Space"
    # Un onglet laisse ouvert le week-end doit encore repondre au clic.
    _transient_max_hours = 168

    # Bandeau
    has_employee = fields.Boolean(compute="_compute_hero")
    employee_name = fields.Char(compute="_compute_hero")
    employee_image = fields.Binary(compute="_compute_hero")
    job_name = fields.Char(compute="_compute_hero")
    department_name = fields.Char(compute="_compute_hero")
    manager_name = fields.Char(compute="_compute_hero")
    greeting = fields.Char(compute="_compute_hero")
    # Aujourd'hui
    today_title = fields.Char(compute="_compute_today")
    today_detail = fields.Char(compute="_compute_today")
    # Soldes
    annual_allocated = fields.Float(compute="_compute_balances")
    annual_available = fields.Float(compute="_compute_balances", string="Days Available")
    pending_count = fields.Integer(compute="_compute_balances", string="Requests Pending")
    recovery_hours = fields.Float(compute="_compute_balances", string="Recovery Hours")
    # A traiter
    activity_ids = fields.Many2many("mail.activity", compute="_compute_todo", string="To Do")
    todo_count = fields.Integer(compute="_compute_todo")
    qvp_label = fields.Char(compute="_compute_todo")
    # Mes demandes
    leave_ids = fields.Many2many("hr.leave", compute="_compute_requests", string="Leave")
    need_ids = fields.Many2many("his.hr.training.need", compute="_compute_requests", string="Training Needs")
    mobility_ids = fields.Many2many("his.hr.mobility.request", compute="_compute_requests", string="Mobility")
    has_requests = fields.Boolean(compute="_compute_requests")
    # L'equipe
    out_html = fields.Html(compute="_compute_out", sanitize=False)
    is_manager = fields.Boolean(compute="_compute_out")
    report_count = fields.Integer(compute="_compute_out", string="Direct Reports")
    team_out_html = fields.Html(compute="_compute_out", sanitize=False)
    waiting_ids = fields.One2many("his.hr.space.waiting", "space_id", string="Waiting for Me")
    # Ce qui vient, ce qui se dit
    upcoming_html = fields.Html(compute="_compute_upcoming", sanitize=False)
    announcement_html = fields.Html(compute="_compute_announcements", sanitize=False)
    document_ids = fields.Many2many("his.hr.document", compute="_compute_documents", string="My Documents")
    welcome_html = fields.Html(compute="_compute_welcome", sanitize=False)

    def _compute_display_name(self):
        for space in self:
            space.display_name = _("My Space")

    def _his_employee(self):
        return self.env.user.employee_id

    def _his_today(self):
        return fields.Date.context_today(self)

    def _his_date(self, day, fmt="EEEE d MMMM"):
        return format_date(day, fmt, locale=get_lang(self.env).code)

    def _his_local_date(self, dt):
        return fields.Datetime.context_timestamp(self, dt).date()

    def _his_utc_day(self, day, days=1):
        """Minuit a minuit, dans le fuseau de la personne, en UTC naif (les colonnes)."""
        start = self.env.tz.localize(datetime.combine(day, time.min)).astimezone(pytz.utc).replace(tzinfo=None)
        return start, start + timedelta(days=days)

    def _his_qvp_input(self, employee):
        answer = (
            self.env["his.hr.qvp.answer"]
            .sudo()
            .search(
                [("employee_id", "=", employee.id), ("state", "=", "invited"), ("campaign_id.state", "=", "open")],
                order="month desc",
                limit=1,
            )
        )
        return answer

    def _his_set(self, vals):
        for space in self:
            space.update(vals)

    # --- Bandeau --------------------------------------------------------------------

    @api.depends_context("uid", "tz")
    def _compute_hero(self):
        emp = self._his_employee()
        hour = fields.Datetime.context_timestamp(self, fields.Datetime.now()).hour
        hello = _("Good morning") if hour < 12 else _("Good afternoon") if hour < 18 else _("Good evening")
        vals = {
            "has_employee": bool(emp),
            "employee_name": self.env.user.name,
            "employee_image": False,
            "job_name": False,
            "department_name": False,
            "manager_name": False,
            "greeting": "%s · %s" % (hello, self._his_date(self._his_today())),
        }
        if emp:
            public = self.env["hr.employee.public"].browse(emp.id)
            vals.update(
                employee_name=public.name,
                employee_image=public.avatar_128,
                job_name=public.job_title or public.job_id.name,
                department_name=public.department_id.name,
                manager_name=public.parent_id.name,
            )
        self._his_set(vals)

    # --- Aujourd'hui ----------------------------------------------------------------

    @api.depends_context("uid", "tz")
    def _compute_today(self):
        emp = self._his_employee()
        vals = dict(today_title=False, today_detail=False)
        if emp:
            vals.update(self._his_today_card(emp.sudo()))
        self._his_set(vals)

    def _his_today_card(self, emp):
        """Le jour de la personne d'apres SON horaire (echange de poste compris), ses
        conges valides et les jours feries. Sans horaire, ou horaire libre : rien."""
        day = self._his_today()
        calendar = self.env["his.hr.shift.change"]._his_calendar_for(emp, day) or (
            emp._get_version(day).resource_calendar_id or emp.resource_calendar_id
        )
        if not calendar or calendar.flexible_hours:
            return {}
        tz, start, end = self.env["his.hr.time.anomaly"]._his_window(emp, calendar, day)
        start_utc, end_utc = (dt.astimezone(pytz.utc).replace(tzinfo=None) for dt in (start, end))
        holiday = (
            self.env["resource.calendar.leaves"]
            .sudo()
            .search(
                [
                    ("resource_id", "=", False),
                    ("calendar_id", "in", (calendar.id, False)),
                    ("company_id", "in", (emp.company_id.id, False)),
                    ("date_from", "<", end_utc),
                    ("date_to", ">", start_utc),
                ],
                limit=1,
            )
        )
        if holiday:
            return {"today_title": _("Public holiday"), "today_detail": holiday.name}
        resource = emp.resource_id
        work = calendar._work_intervals_batch(start, end, resources=resource, tz=tz, compute_leaves=False)[resource.id]
        if not work:
            return {"today_title": _("Day off"), "today_detail": False}
        leave = self.env["hr.leave"].search(
            [
                ("employee_id", "=", emp.id),
                ("state", "=", "validate"),
                ("date_from", "<", end_utc),
                ("date_to", ">", start_utc),
            ],
            order="date_to desc",
            limit=1,
        )
        if leave:
            # sans filtre d'horaire, comme his_hr_time : un conge pose sur un autre horaire (echange de poste,
            # nuit) doit compter ; sinon l'intersection est vide et la carte plantait la page
            off = calendar.browse()._leave_intervals_batch(start, end, resources=resource, tz=tz)[resource.id]
            if not (work & off):
                return {"today_title": _("Working day"), "today_detail": _hours(work)}
            left = work - off
            if not left:
                return {
                    "today_title": _("On leave"),
                    "today_detail": _("Until %s", self._his_date(leave.request_date_to)),
                }
            return {
                "today_title": _("Working day"),
                "today_detail": _("%(hours)s, on leave %(leave)s", hours=_hours(left), leave=_hours(work & off)),
            }
        return {"today_title": _("Working day"), "today_detail": _hours(work)}

    # --- Soldes -------------------------------------------------------------------

    @api.depends_context("uid", "tz")
    def _compute_balances(self):
        emp = self._his_employee()
        vals = dict(annual_allocated=0.0, annual_available=0.0, pending_count=0, recovery_hours=0.0)
        if emp:
            annual = self.env.ref("his_hr_leave.leave_type_annual").with_context(employee_id=emp.id)
            today = self._his_today()
            recovery = self.env["hr.leave.allocation"].search(
                [
                    ("employee_id", "=", emp.id),
                    ("holiday_status_id", "=", self.env.ref("his_hr_time.leave_type_recovery").id),
                    ("state", "=", "validate"),
                    "|",
                    ("date_to", "=", False),
                    ("date_to", ">=", today),
                ]
            )
            vals.update(
                annual_allocated=annual.max_leaves,
                annual_available=annual.virtual_remaining_leaves,
                pending_count=self.env["hr.leave"].search_count(
                    [("employee_id", "=", emp.id), ("state", "in", ("confirm", "validate1"))]
                ),
                recovery_hours=sum(recovery.mapped("his_remaining_hours")),
            )
        self._his_set(vals)

    # --- A traiter -----------------------------------------------------------------

    def _his_todo_domain(self):
        return [("user_id", "=", self.env.uid), ("his_is_hr", "=", True)]

    @api.depends_context("uid", "tz")
    def _compute_todo(self):
        emp = self._his_employee()
        vals = {"activity_ids": self.env["mail.activity"], "todo_count": 0, "qvp_label": False}
        if emp:
            answer = self._his_qvp_input(emp)
            if answer:
                month = format_date(answer.month, "MMMM y", locale=get_lang(self.env).code)
                vals["qvp_label"] = _("Quality of work life questionnaire, %s", month)
            vals["activity_ids"] = self.env["mail.activity"].search(self._his_todo_domain(), order="date_deadline")
            vals["todo_count"] = len(vals["activity_ids"]) + (1 if answer else 0)
        self._his_set(vals)

    # --- Mes demandes ------------------------------------------------------------------

    @api.depends_context("uid", "tz")
    def _compute_requests(self):
        emp = self._his_employee()
        vals = {
            "leave_ids": self.env["hr.leave"],
            "need_ids": self.env["his.hr.training.need"],
            "mobility_ids": self.env["his.hr.mobility.request"],
            "has_requests": False,
        }
        if emp:
            mine = [("employee_id", "=", emp.id)]
            vals.update(
                leave_ids=self.env["hr.leave"].search(
                    [
                        *mine,
                        "|",
                        ("state", "in", ("confirm", "validate1")),
                        "&",
                        ("state", "=", "validate"),
                        ("date_to", ">=", fields.Datetime.now()),
                    ],
                    order="date_from",
                ),
                need_ids=self.env["his.hr.training.need"].search([*mine, ("state", "in", NEED_ACTIVE)]),
                mobility_ids=self.env["his.hr.mobility.request"].search([*mine, ("state", "not in", MOBILITY_OVER)]),
            )
            vals["has_requests"] = bool(vals["leave_ids"] or vals["need_ids"] or vals["mobility_ids"])
        self._his_set(vals)

    # --- L'equipe : qui est absent, mon equipe --------------------------------------------

    def _his_team(self, emp):
        """Le departement, la responsable et les subordonnes directs, actifs : une requete."""
        circles = [[("parent_id", "=", emp.id)]]
        if emp.department_id:
            circles.append([("department_id", "=", emp.department_id.id)])
        if emp.parent_id:
            circles.append([("id", "=", emp.parent_id.id)])
        return (
            self.env["hr.employee"]
            .sudo()
            .search(Domain.AND([[("id", "!=", emp.id), ("company_id", "=", emp.company_id.id)], Domain.OR(circles)]))
        )

    def _his_out(self, employees):
        """Les absences validees d'aujourd'hui aux 7 prochains jours : la premiere de
        chacun, sans type ni motif (spec 7.4)."""
        if not employees:
            return []
        start, end = self._his_utc_day(self._his_today(), OUT_DAYS + 1)
        rows = (
            self.env["hr.leave.report.calendar"]
            .sudo()
            .search_read(
                [
                    ("employee_id", "in", employees.ids),
                    ("state", "=", "validate"),
                    ("start_datetime", "<", end),
                    ("stop_datetime", ">", start),
                ],
                ["employee_id", "start_datetime", "stop_datetime"],
                order="start_datetime",
            )
        )
        first = {}
        for row in rows:
            first.setdefault(row["employee_id"][0], row)
        return list(first.values())

    def _his_person(self, employee, note):
        return Markup(
            '<li class="o_his_person"><img src="/web/image/hr.employee.public/%s/avatar_128" alt="" loading="lazy"/>'
            '<span class="o_his_person_name">%s</span><span class="o_his_person_note">%s</span></li>'
        ) % (employee.id, employee.name, note)

    def _his_people(self, people):
        """people : [(employee, note)] ; une liste, puis « +N de plus »."""
        items = Markup("").join(self._his_person(emp, note) for emp, note in people[:MAX_PEOPLE])
        more = len(people) - MAX_PEOPLE
        if more > 0:
            items += Markup('<li class="o_his_person_more">%s</li>') % _("+%s more", more)
        return Markup('<ul class="o_his_people_list">%s</ul>') % items

    def _his_out_html(self, team, rows, today_only=False):
        today = self._his_today()
        _today_start, today_end = self._his_utc_day(today)
        employees = {emp.id: emp for emp in team}
        now, later = [], []
        for row in rows:
            emp = employees[row["employee_id"][0]]
            last = self._his_local_date(row["stop_datetime"] - timedelta(seconds=1))
            last_text = self._his_date(last, SHORT_DATE)
            if row["start_datetime"] < today_end:
                now.append((emp, _("today only") if last <= today else _("until %s", last_text)))
            elif not today_only:
                first = self._his_local_date(row["start_datetime"])
                note = self._his_date(first, SHORT_DATE)
                if first != last:
                    note = _("%(first)s to %(last)s", first=note, last=last_text)
                later.append((emp, note))
        html = Markup("")
        if now:
            html += Markup('<h3 class="o_his_people_when">%s</h3>%s') % (_("Today"), self._his_people(now))
        if later:
            html += Markup('<h3 class="o_his_people_when">%s</h3>%s') % (_("Next 7 days"), self._his_people(later))
        return html or False

    @api.depends_context("uid", "tz")
    def _compute_out(self):
        emp = self._his_employee().sudo()
        vals = dict(out_html=False, is_manager=False, report_count=0, team_out_html=False)
        if emp:
            team = self._his_team(emp)
            rows = self._his_out(team)
            reports = team.filtered(lambda e: e.parent_id == emp)
            vals.update(
                out_html=self._his_out_html(team, rows),
                is_manager=bool(reports),
                report_count=len(reports),
            )
            if reports:
                vals["team_out_html"] = self._his_out_html(
                    reports, [r for r in rows if r["employee_id"][0] in reports.ids], today_only=True
                ) or Markup('<p class="o_his_muted">%s</p>') % _("Everyone is in today.")
        self._his_set(vals)

    def _his_fill_waiting(self):
        """Ce qui attend la decision de la responsable, par genre de tache : la meme
        source que « A traiter », d'ou un compte toujours egal a ce qui s'ouvre."""
        self.ensure_one()
        groups = self.env["mail.activity"]._read_group(self._his_todo_domain(), ["res_model"], ["__count"])
        self.env["his.hr.space.waiting"].create(
            [
                {"space_id": self.id, "res_model": model, "name": str(HR_KINDS.get(model, model)), "count": count}
                for model, count in sorted(groups, key=lambda g: -g[1])
            ]
        )

    # --- Bienvenue ------------------------------------------------------------------

    @api.depends_context("uid", "tz")
    def _compute_welcome(self):
        emp = self._his_employee()
        html = False
        if emp:
            today = self._his_today()
            # Le premier contrat, pas newly_hired (date de creation : tout le monde apres l'import).
            groups = (
                self.env["hr.version"]
                .sudo()
                ._read_group(
                    [("employee_id.company_id", "=", emp.company_id.id), ("contract_date_start", "!=", False)],
                    ["employee_id"],
                    ["contract_date_start:min"],
                    having=[
                        ("contract_date_start:min", ">=", today - timedelta(days=WELCOME_DAYS)),
                        ("contract_date_start:min", "<=", today),
                    ],
                )
            )
            newcomers = sorted((g for g in groups if g[0].active), key=lambda g: g[1], reverse=True)
            if newcomers:
                html = self._his_people([(e, e.department_id.name or "") for e, _start in newcomers])
        self._his_set({"welcome_html": html})

    # --- A venir --------------------------------------------------------------------

    def _his_upcoming(self, employee, start, end):
        """Les dates des 30 prochains jours : [(date, icone, texte)]. Les modules qui
        dependent de Mon espace ajoutent les leurs (super())."""
        start_utc, _x = self._his_utc_day(start)
        _y, end_utc = self._his_utc_day(end)
        sudo_emp = employee.sudo()
        items = []
        holidays = (
            self.env["resource.calendar.leaves"]
            .sudo()
            .search(
                [
                    ("resource_id", "=", False),
                    ("calendar_id", "in", (sudo_emp.resource_calendar_id.id, False)),
                    ("company_id", "in", (sudo_emp.company_id.id, False)),
                    ("date_from", "<", end_utc),
                    ("date_to", ">", start_utc),
                ]
            )
        )
        items += [(max(self._his_local_date(h.date_from), start), "fa-flag", h.name) for h in holidays]
        leaves = self.env["hr.leave"].search(
            [
                ("employee_id", "=", employee.id),
                ("state", "=", "validate"),
                ("request_date_from", ">", start),
                ("request_date_from", "<=", end),
            ]
        )
        items += [
            (
                lv.request_date_from,
                "fa-sun-o",
                _("%(type)s, %(duration)s", type=lv.holiday_status_id.name, duration=lv.duration_display),
            )
            for lv in leaves
        ]
        # his_employee_id est reserve a la RH : en sudo, sur ses propres inscriptions seulement.
        registrations = (
            self.env["event.registration"]
            .sudo()
            .search(
                [
                    ("his_employee_id", "=", employee.id),
                    ("state", "!=", "cancel"),
                    ("event_id.his_is_training", "=", True),
                    ("event_id.date_begin", ">=", start_utc),
                    ("event_id.date_begin", "<", end_utc),
                ]
            )
        )
        items += [
            (self._his_local_date(r.event_id.date_begin), "fa-graduation-cap", _("Training: %s", r.event_id.name))
            for r in registrations
            if not r.event_id._his_is_cancelled()
        ]
        return items

    @api.depends_context("uid", "tz")
    def _compute_upcoming(self):
        emp = self._his_employee()
        html = False
        if emp:
            today = self._his_today()
            items = sorted(self._his_upcoming(emp, today, today + timedelta(days=UPCOMING_DAYS)), key=lambda i: i[0])
            if items:
                html = Markup('<ul class="o_his_dates">%s</ul>') % Markup("").join(
                    Markup(
                        '<li><span class="o_his_date">%s</span><i class="fa %s" aria-hidden="true"></i>'
                        "<span>%s</span></li>"
                    )
                    % (self._his_date(day, SHORT_DATE), icon, text)
                    for day, icon, text in items[:MAX_UPCOMING]
                )
        self._his_set({"upcoming_html": html})

    # --- Annonces RH ----------------------------------------------------------------

    @api.depends_context("uid", "tz")
    def _compute_announcements(self):
        """Les derniers messages de la RH dans son canal, lus avec les droits de la
        personne : la carte ne montre que ce qu'elle lit deja dans Discuss."""
        html = False
        channel = self.env.company.sudo().his_hr_announcement_channel_id.with_env(self.env)
        if channel and channel.has_access("read"):
            authors = self.env.ref("hr.group_hr_user").sudo().all_user_ids.partner_id | self.env.ref(
                "base.partner_root"
            )
            messages = self.env["mail.message"].search(
                [
                    ("model", "=", "discuss.channel"),
                    ("res_id", "=", channel.id),
                    ("message_type", "=", "comment"),
                    ("author_id", "in", authors.ids),
                ],
                order="id desc",
                limit=MAX_NEWS,
            )
            if messages:
                items = Markup("").join(
                    Markup('<li><div class="o_his_news_meta"><b>%s</b> · %s</div><p>%s</p></li>')
                    % (msg.author_id.name, self._his_date(self._his_local_date(msg.date), "d MMM"), _shorten(msg.body))
                    for msg in messages
                )
                html = Markup('<ul class="o_his_news">%s</ul><a class="o_his_link" href="%s">%s</a>') % (
                    items,
                    "/odoo/discuss?active_id=discuss.channel_%s" % channel.id,
                    _("Open the channel"),
                )
        self._his_set({"announcement_html": html})

    # --- Documents ------------------------------------------------------------------

    @api.depends_context("uid", "tz")
    def _compute_documents(self):
        emp = self._his_employee()
        docs = self.env["his.hr.document"]
        if emp:
            docs = docs.search(
                [("employee_id", "=", emp.id), ("type_id.employee_visible", "=", True)],
                order="create_date desc, id desc",
                limit=3,
            )
        self._his_set({"document_ids": docs})

    # --- Ouvertures -------------------------------------------------------------

    @api.model
    def action_his_open(self):
        space = self.create({})
        if space.is_manager:
            space._his_fill_waiting()
        return {
            # l'id du menu : sans lui, a la connexion, la barre reste vide ou garde l'application d'avant
            "id": self.env["ir.model.data"]._xmlid_to_res_id("his_hr_space.action_server_his_space"),
            "type": "ir.actions.act_window",
            "name": _("My Space"),
            "res_model": self._name,
            "res_id": space.id,
            "view_mode": "form",
            "views": [(self.env.ref("his_hr_space.his_hr_space_view_form").id, "form")],
            "target": "current",
        }

    def _his_new(self, xmlid, **defaults):
        """Le formulaire vierge d'une demarche, pour soi."""
        action = self.env["ir.actions.act_window"]._for_xml_id(xmlid) if xmlid else {}
        action.update(
            {
                "type": "ir.actions.act_window",
                "view_mode": "form",
                "views": [(False, "form")],
                "target": "current",
                "res_id": False,
                "context": {"default_employee_id": self._his_employee().id, **defaults},
            }
        )
        return action

    def action_his_new_leave(self):
        action = self._his_new(None, default_holiday_status_id=self.env.ref("his_hr_leave.leave_type_annual").id)
        action.update(res_model="hr.leave", name=_("Request Leave"))
        return action

    def action_his_new_need(self):
        return self._his_new("his_hr_training.action_his_hr_training_need")

    def action_his_new_mobility(self):
        return self._his_new("his_hr_mobility.action_his_hr_mobility_request")

    def action_his_answer_qvp(self):
        answer = self._his_qvp_input(self._his_employee())
        if not answer:
            raise UserError(_("This questionnaire is closed or already answered."))
        return {"type": "ir.actions.act_url", "url": answer.user_input_id.get_start_url(), "target": "self"}


class HisHrSpaceWaiting(models.TransientModel):
    """Une ligne de « Mon equipe » : un genre de tache et son nombre ; le clic ouvre
    « A traiter » sur ce genre."""

    _name = "his.hr.space.waiting"
    _description = "My Space: Waiting for Me"
    _transient_max_hours = 168

    space_id = fields.Many2one("his.hr.space", required=True, ondelete="cascade")
    res_model = fields.Char(required=True)
    name = fields.Char(string="Kind", required=True)
    count = fields.Integer()

    def action_his_open(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("his_hr_space.action_his_todo")
        action["domain"] = [*self.space_id._his_todo_domain(), ("res_model", "=", self.res_model)]
        action["name"] = self.name
        return action


def _hours(intervals):
    """« 08:00 - 16:00 » : du premier debut a la derniere fin (la pause n'est pas un trou)."""
    starts = [start for start, _stop, _rec in intervals]
    stops = [stop for _start, stop, _rec in intervals]
    return "%s - %s" % (min(starts).strftime("%H:%M"), max(stops).strftime("%H:%M"))


def _shorten(body):
    text = " ".join(html_to_inner_content(body or "").split())
    return text if len(text) <= NEWS_CHARS else text[: NEWS_CHARS - 1].rstrip() + "…"
