"""Le petit monde commun aux tests RH : un titulaire par role RH, une
responsable d'equipe, une salariee (sans compte) et un enseignant (sans compte),
tous deux sous la responsable, avec un contrat CDD."""

from odoo.tests import TransactionCase


class HisHrCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        Users = cls.env["res.users"].with_context(no_reset_password=True)

        def user(name, login, *groups):
            return Users.create(
                {
                    "name": name,
                    "login": login,
                    "email": login,
                    "group_ids": [(6, 0, [ref(g).id for g in ("base.group_user", *groups)])],
                }
            )

        cls.head_user = user("Hanane Head", "head.hr@his.test", "his_hr_dossier.group_hr_head")
        cls.admin_user = user("Amel Admin", "admin.hr@his.test", "his_hr_dossier.group_hr_admin")
        cls.it_user = user("Ilyes IT", "it.hr@his.test", "his_hr_dossier.group_hr_it")
        cls.payroll_user = user("Pierre Paie", "payroll.hr@his.test", "his_hr_dossier.group_hr_payroll")
        cls.manager_user = user("Mounia Manager", "manager.hr@his.test", "his_hr_dossier.group_hr_team_manager")
        cls.training_user = user("Farah Formation", "training.hr@his.test", "his_hr_dossier.group_hr_training")
        cls.attendance_user = user("Paul Pointage", "attendance.hr@his.test", "his_hr_dossier.group_hr_attendance")
        cls.talent_user = user("Tarik Talent", "talent.hr@his.test", "his_hr_dossier.group_hr_talent")
        cls.director_user = user("Driss Directeur", "director.hr@his.test", "his_hr_dossier.group_hr_director")

        Employee = cls.env["hr.employee"]
        for u in (
            cls.head_user,
            cls.admin_user,
            cls.it_user,
            cls.payroll_user,
            cls.training_user,
            cls.attendance_user,
        ):
            Employee.create({"name": u.name, "user_id": u.id})
        cls.manager_emp = Employee.create({"name": cls.manager_user.name, "user_id": cls.manager_user.id})
        cdd = ref("his_hr_base.contract_type_dz_cdd")
        cls.employee = Employee.create(
            {
                "name": "Sara Salariee",
                "parent_id": cls.manager_emp.id,
                "private_email": "sara@perso.test",
                "contract_type_id": cdd.id,
                "contract_date_start": "2026-01-01",
            }
        )
        cls.teacher = Employee.create(
            {
                "name": "Tarek Enseignant",
                "parent_id": cls.manager_emp.id,
                "private_email": "tarek@perso.test",
                "contract_type_id": cdd.id,
                "contract_date_start": "2026-01-01",
            }
        )
        cls.teacher.person_id.sudo().type_personne = "enseignant"

        # Les tests ecrivent en anglais pour qui n'a pas de langue ; ceux de langue
        # passent au francais par his_french.
        cls.env["ir.config_parameter"].sudo().set_param("his_hr.default_lang", "en_US")
        cls.env.company.write(
            {
                "his_hr_admin_user_id": cls.admin_user.id,
                "his_hr_head_user_id": cls.head_user.id,
                "his_hr_it_user_id": cls.it_user.id,
                "his_hr_payroll_user_id": cls.payroll_user.id,
                "his_hr_training_user_id": cls.training_user.id,
                "his_hr_attendance_user_id": cls.attendance_user.id,
            }
        )


def his_fields_spec(node):
    """Les champs qu'un ecran lit, comme le client web : les champs de ce
    niveau, et pour un x2many sa sous-liste (sinon son nom affiche)."""
    spec = {}
    for field in node.iter("field"):
        parent = field.getparent()
        while parent is not None and parent is not node and parent.tag != "field":
            parent = parent.getparent()
        if parent is not node and parent is not None:
            continue
        sub = next((child for child in field if child.tag in ("list", "kanban", "form")), None)
        spec[field.get("name")] = {"fields": his_fields_spec(sub) if sub is not None else {"display_name": {}}}
    return spec


def his_open_action(case, user, xmlid, new=False):
    """Ouvre une action comme le client web pour ``user`` : charge ses vues,
    lit la liste (ou le calendrier), puis la fiche du premier enregistrement,
    ou une fiche neuve si ``new``. Toute erreur d'acces remonte."""
    from lxml import etree
    from odoo.tools.safe_eval import safe_eval

    case.env.invalidate_all()
    action = case.env.ref(xmlid).sudo()
    ctx = safe_eval(action.context or "{}", {"uid": user.id, "active_id": False, "active_ids": []})
    model = case.env[action.res_model].with_user(user).with_context(**ctx)
    domain = safe_eval(action.domain or "[]", {"uid": user.id})
    # Le client web ne passe a get_views que la langue et les cles en *_view_ref.
    view_ctx = {k: v for k, v in ctx.items() if k == "lang" or k.endswith("_view_ref")}
    result = model.with_context(view_ctx).get_views([list(v) for v in action.views], {})
    records = model.browse()
    for view_type, view in result["views"].items():
        spec = his_fields_spec(etree.fromstring(view["arch"]))
        if view_type == "form":
            spec["display_name"] = {}  # le client le demande toujours sur une fiche
        if view_type in ("list", "kanban", "calendar"):
            records = model.browse([r["id"] for r in model.web_search_read(domain, spec, limit=80)["records"]])
        elif view_type == "form":
            if new:
                model.onchange({}, [], spec)
            elif records:
                records[:1].web_read(spec)
    return result


def his_french(case, *modules):
    """Active le francais et charge ses traductions pour ces modules (tests de langue).
    ``case`` : le test (ou sa classe, depuis setUpClass). Les caches du registre
    (langues installees, contexte des utilisateurs) survivent au retour arriere de
    la base : sans ce nettoyage, les tests suivants tournaient en francais."""
    env = case.env
    env["res.lang"]._activate_lang("fr_FR")
    env["ir.config_parameter"].sudo().set_param("his_hr.default_lang", "fr_FR")
    env["ir.module.module"].search([("name", "in", list(modules))])._update_translations(["fr_FR"])
    cleanup = case.addClassCleanup if isinstance(case, type) else case.addCleanup
    cleanup(env.registry.clear_cache)
