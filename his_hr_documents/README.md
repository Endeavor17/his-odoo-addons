# his_hr_documents — documents administratifs RH

Spec : `docs/superpowers/specs/2026-12-21-hr-admin-documents-design.md` (la section 9 l'emporte). Plans :
`docs/superpowers/plans/2026-12-21-hr-admin-documents-pr1.md`, `...-pr2.md`. Diagrammes TO-BE des processus :
`~/HR Processes/Admin Docs/RH_TOBE_11/12/13_*.drawio` (hors dépôt).

## PR 1 (socle)

- **Identité des sociétés pour les documents** (Paramètres ▸ Sociétés ▸ onglet « HR Documents », RH
  administrative et administrateurs) : code HIS / HTC / IRA (unique, imprimé dans les numéros), raison sociale
  et adresse en français, numéro employeur, mot arabe pour le salarié (HIS « العامل », HTC et IRA « الموظف »,
  modifiable), images du papier à en-tête (première page, pages suivantes). Le nom et l'adresse en arabe sont les
  champs `his_name_ar` / `his_address_ar` de `his_hr_base` (déjà remplis pour les contrats académiques).
- **Papier à en-tête par société** : un rapport py3o marqué `his_company_letterhead` (moteur dans
  `his_report_templates`) s'imprime sur le papier de la société de l'enregistrement : l'image envoyée sur la
  société, sinon celle livrée pour son code (`static/letterhead/{his,htc,ira}_{first,next}.jpg`), sinon celle du
  modèle. Société de l'enregistrement : `_his_doc_company()` s'il existe (modèles RH des PR suivantes), sinon
  `company_id`, sinon la société courante. Les rapports académiques HR-03 à HR-07 et le tableau de paie sont
  marqués : IRA et HTC impriment désormais sur leur propre papier.
- **HIS livre le papier des modèles académiques** (en-tête complet en première page, sceau seul ensuite) : les
  documents HIS s'impriment comme avant. HTC et IRA livrent une découpe des formulaires RH (bandeaux du haut et du
  bas, corps blanchi ; le filigrane du corps est perdu, voir « Limites »), identique sur toutes les pages.
- **Registre** : un par société, sans trou, repart chaque année : `N° 0001/RH/<CODE>/<ANNEE>`. Créé quand le code
  est choisi. `company._his_doc_next_ref(date)` prend le numéro suivant ; à appeler dans l'action métier
  (validation, génération), jamais à l'impression.
- **Écran des modèles** : Dossiers RH ▸ Configuration ▸ Document Templates (RH administrative en lecture ; seul le
  groupe Template Designer remplace un modèle).
- **Installation** : la société principale reçoit les valeurs HIS des formulaires si son code est vide.

## PR 2 (trois processus)

Les trois formulaires sont des modèles LibreOffice (`report/*.odt`, champs utilisateur `py3o.objects.<champ>`)
copiés des pages 3, 5 et 6 de `DOCUMENTS_RH_HIS.pdf`, imprimés sur le papier de la société du salarié et
remplaçables depuis Dossiers RH ▸ Configuration ▸ Document Templates. Les lignes de la société (raison sociale,
adresse, numéro employeur, « العامل » / « الموظف », nom du Directeur exécutif lu sur
`company.his_hr_director_user_id` seulement, vide sinon) viennent du mixin `his.hr.doc.mixin`. Une impression
faite par une action métier passe par le système (`SUPERUSER_ID`) ; le PDF est classé dans le dossier du salarié.

- **P1 Permission de sortie / d'absence (D3)** : type de congé « Exit / Absence Permit » en heures, sans
  allocation, décidé par le responsable seul (la direction pour la RH, jamais soi-même : règles de
  `his_hr_leave`). Motif obligatoire. Déposée avant l'heure de sortie ; après, seule la RH administrative
  l'enregistre, avec la raison (`his_late_reason`, tracée dans l'historique). À la validation, D3 (sans numéro,
  comme le formulaire) est classé (type « Exit Permit », RH restreint, visible du salarié), le salarié et la RH
  administrative sont notifiés. Payée par défaut (point ouvert pour la RH).
  `hr.leave.type.his_doc_report_id` choisit le formulaire imprimé à la validation (vide = titre de congé
  QWeb) et `his_doc_type_id` son type de document ; la PR 3 y branche D7 / D8.
- **P2 Ordre de mission (D6)**, `his.hr.mission` (Dossiers RH ▸ Employees ▸ Mission Orders ; le salarié :
  My Missions) : saisi par le responsable (son équipe, jamais lui-même) ou la RH administrative, jamais par le
  salarié ; envoyé au Directeur exécutif, qui approuve ou refuse avec motif ; sa propre mission, ou une qu'il a
  saisie, va à la Responsable RH. L'approbation numérote (`N° …/RH/<CODE>/<ANNEE>`, date de la décision,
  registre de la société du salarié), fige le poste, classe D6 et pose une absence « Business Mission » validée
  (temps travaillé, jamais demandable, sautée si la période n'a aucune heure de travail). Un congé ou une
  permission qui chevauche bloque l'approbation et est nommé. Annulation après approbation (RH administrative ou
  le décideur, motif) : l'absence est annulée, le PDF reste au dossier, marqué « cancelled ». Au retour, le
  salarié ou la RH confirme la date réelle : plus tôt, l'absence est raccourcie ; plus tard, refus (nouvel ordre).
- **P3 Attestation de travail (D5)**, `his.hr.work.attestation` (Dossiers RH ▸ Employees ▸ Work
  Attestations ; le salarié : My Work Attestations, bouton Nouveau) : demandée par le salarié pour lui-même ou
  par la RH pour lui ; une seule demande ouverte par salarié ; vacataires refusés (attestation d'enseignement).
  La RH reçoit un à-faire ; « Generate » vérifie date et lieu de naissance, N° sécurité sociale, adresse, date du
  premier contrat et poste (la liste de ce qui manque bloque), numérote, classe D5 (RH restreint, visible du
  salarié), passe « prête » et prévient le salarié ; « Handed Over » clôt. Personne ne génère sa propre
  attestation.
- **Droits d'impression** : D3 RH administrative + responsables d'équipe ; D6 RH administrative + Directeur
  exécutif ; D5 RH administrative. Le salarié a la copie classée (Mes documents). Une réimpression ou un essai de
  modèle ne prend jamais de numéro.
- **Choix faits** : « العنوان الإداري » de D6 = l'adresse arabe de la société (pas le département) ; « M. / Mme /
  Mlle » de D5 imprimé tel quel, suivi du nom ; D3 classé « RH restreint » parce qu'il porte le motif ; la date
  « حرر ببرج الكيفان » et « Alger, le » sont le texte des formulaires (la RH les change dans le modèle).

## À faire par l'administrateur (HTC, IRA)

Le module ne devine pas quelle société est laquelle. Sur chaque société, onglet « HR Documents » :

| Code | Raison sociale | Adresse | Numéro employeur |
|---|---|---|---|
| HTC | SARL HIS TRAINING CENTER (nom complet : voir le formulaire RH) | voir le formulaire RH | 16 468 747 39 |
| IRA | SARL IRA | Hai Abila lot 02 RDC Bordj El Kiffan | 16 443 779 43 |

## Limites assumées

- Le générateur des trois modèles est hors dépôt (`~/sod-fix/ad-work/pr2/make_forms.py`) : la RH modifie les
  `.odt` dans l'éditeur, le générateur ne sert qu'à repartir de zéro.

- Changer le code d'une société garde son registre (le suffixe suit le code) : donner à une société le code
  qu'une autre a quitté recommence ses numéros à 0001.
- Le papier IRA (et HTC) des formulaires porte un filigrane dans le corps que la découpe perd : la RH doit fournir
  des fichiers de papier à en-tête vierges par société (à envoyer sur la société).
- Un ordre de mission approuvé reste approuvé si son congé « Business Mission » est supprimé par un administrateur
  des congés ou annulé par l'assistant de départ : annuler aussi l'ordre.
- L'assistant de congés par lot (toute la société) ne peut pas refuser un congé de mission (réservé au système) :
  annuler l'ordre de mission.
- Un Template Designer qui n'est pas RH administrative ne voit pas ce menu : il passe par Paramètres ▸ Document
  Templates.
