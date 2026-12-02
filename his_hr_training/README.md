# his_hr_training — formation continue (écoles agréées, HTC, interne) et plan de développement

Spec : `docs/superpowers/specs/2026-12-02-hr-wave2-part2-talent-design.md` (§ 6.2, 6.3, 6.6). Plan :
`docs/superpowers/plans/2026-12-02-hr-wave2-part2-pr1-training.md` (décisions numérotées).

Un seul processus pour l'inter (école agréée par l'État) et l'intra (HTC), plus les sessions
internes sans coût (un collègue HIS forme les autres). Une session de formation est un
**événement de type « Training »**, à côté de l'intégration (vague 1) : mêmes salles, même
parcours de formation sur la fiche du salarié.

- **Besoins** (Dossiers RH > Formation > Besoins) : saisis par le responsable pour son équipe,
  proposés par le salarié pour lui-même (le responsable les valide), créés d'office par une
  demande de poste tranchée « formation », par une action de formation du plan de développement,
  ou par « Refresh Skill Gaps » (niveau de compétence sous celui qu'exige le poste). Les urgents
  d'abord.
- **Plan annuel** : un par société et par an, avec un **plafond budgétaire** ; total estimé sous le
  plafond pour le soumettre. Approuvé **une fois** par la Responsable RH **et** le Directeur
  exécutif (relance à l'échéance, escalade au Directeur le lendemain). Les sessions du plan sont
  pré-autorisées ; une ligne ajoutée après l'approbation est « hors plan ». Revue du plan
  demandée à la formation le 1er de chaque trimestre.
- **Session** : brouillon → pièces → (exception) → prête → confirmée → terminée → clôturée.
  - **Pièces** : la liste exigée dépend du type de prestataire (réglage) ; le CV du formateur et
    l'agrément de l'école viennent de leur fiche, envoyés une fois. « Request Missing Documents »
    écrit au prestataire la liste de ce qui manque. Une école dont l'agrément (pièce
    fournisseur « State Training Approval ») est échu à la date de la session ne passe pas.
  - **Exception** : hors plan, au-dessus de l'estimation de la ligne (tolérance réglable) ou du
    budget restant de l'année. La Responsable RH et le Directeur approuvent sous 72 h (relance,
    puis escalade au Directeur) ; un refus motivé annule les inscriptions.
  - **Bon de commande** : « Request Purchase Order » crée la demande de prix (article « Training
    services », montant du proforma, proforma joint comme devis) et l'envoie à la Finance **par
    l'assistant de la Finance** : identifiants fournisseur, devis joint, motif du choix, règle
    des 3 devis, validation en deux temps s'appliquent sans exception. La Finance a sa propre
    tâche ; à 48 h une note sur la commande, 24 h plus tard la Responsable RH est prévenue. Une
    commande renvoyée par la Finance repart par le même bouton (montant à jour) ; une commande
    annulée est remplacée.
  - **Chiffres figés** : après « Check », le coût, la ligne du plan et le prestataire ne changent
    plus (annuler et recommencer) ; un plan soumis ou approuvé garde son budget et ses lignes (une
    nouvelle ligne est « hors plan »). Le statut et les champs du circuit ne s'écrivent que par les
    boutons.
  - **Salle** : registre partagé HIS / HTC, sans société ; deux événements (intégration
    comprise) ne tiennent pas la même salle au même moment. Formation > Room Calendar.
  - **Participants** : « Register Participants » inscrit depuis les besoins ou directement des
    salariés ; chaque responsable (à défaut, la formation RH) confirme ou remplace les siens sous 48 h (une tâche par responsable et par session, relance, puis la formation est
    prévenue). Le responsable passe par Dossiers RH > Team Training.
  - **Confirmée** quand la commande est confirmée (ou sans coût), la salle choisie et tous les
    participants confirmés : une invitation d'agenda part ; l'accepter vaut accusé de réception.
    Relance à 48 h, rappel la veille, dans la langue du participant. **Un refus ne retire
    personne** : le responsable remplace ou confirme la présence, la formation RH est prévenue.
    Un participant annulé ou remplacé quitte l'invitation. Le type « Training » n'envoie pas les
    courriels standard d'Événements.
  - **Présence** : « Attended » par participant ; « Mark Done » signale les absents sans congé
    approuvé à leur responsable. La présence entre au parcours du salarié.
  - **Évaluation à chaud** : le lendemain, chaque présent reçoit le questionnaire de la session
    (copie du modèle « Training Evaluation », modifiable), lisible par la formation RH et la
    Responsable RH seulement. La feuille de présence porte le QR code du même questionnaire.
  - **Rapport** : quand tout le monde a répondu, au plus tard 2 jours après, PDF joint à la
    session, tâche de relecture à la Responsable RH, information au Directeur.
  - **Attestations** : déposées sur l'inscription, elles entrent au dossier du salarié (type
    « Training Certificate », visible par lui) et à son parcours.
  - **Clôture** : rapport fait, attestation ou « No Certificate » pour chaque présent ; la clôture
    atteste le service fait sur la commande, et répartit le coût entre les présents (servira au
    coût du turnover).
- **Plan de développement** (Formation > Development Plan) : actions par salarié (formation,
  mentorat, coaching, mobilité, autre), responsable, échéance, rappel à l'échéance. Une action de
  formation devient un besoin. Repris par la mobilité et la rétention (PR suivantes).

## Rôles

| Rôle | Droits |
|---|---|
| Formation RH | Tout le processus ; référentiel des prestataires (agréments compris). |
| Responsable RH | Idem, plus l'approbation du plan et des exceptions. |
| Directeur exécutif (RH) | Lit plans et sessions, approuve plan et exceptions, reçoit les rapports. |
| Responsable d'équipe | Besoins de son équipe ; confirme ou remplace ses participants. |
| Salarié | Ses inscriptions, ses besoins proposés, ses actions, ses attestations. |
| Talents | Plan de développement. |
| Finance | Sa procédure, inchangée. |

## Valeurs à valider (Dossiers RH > Configuration > Réglages, bloc « Training (to validate) »)

| Paramètre | Défaut | Source |
|---|---|---|
| Approbation d'une exception | 72 h | For. 22 |
| Confirmation des participants par les responsables | 48 h | For. 27, 42 |
| Bon de commande émis par la Finance | 48 h | For. 25, 44 |
| Relance de l'invitation | 48 h | For. 28 |
| Évaluation à chaud | 1 jour après | W2-07 Δ9 (J+1) |
| Rapport de formation | 2 jours après | For. 33, 49 |
| Tolérance de coût sur la ligne du plan | 0 % | choix de conception |
| Pièces : école agréée | proforma, fiche technique, CV du formateur, agrément | For. 20, 38 |
| Pièces : HTC | proforma, fiche technique, CV du formateur | For. 38, 43 |
| Pièces : interne | fiche technique | choix de conception |
| Plafond budgétaire annuel | aucun : exigé pour soumettre | For. 17 |
| Délai d'approbation du plan | 3 jours | choix de conception |

## Mise en route

1. Saisir les thèmes, les salles, les écoles agréées (avec leur agrément en pièce fournisseur),
   HTC et les formateurs (CV, thèmes).
2. Saisir le plan de l'année et le soumettre.
3. Vérifier le questionnaire « Training Evaluation » (Sondages).

## Limites connues

- Pas de portail prestataire : les pièces arrivent par courriel et la formation les dépose.
- L'évaluation annuelle n'existe pas dans Odoo Community : ses besoins sont saisis à la main.
- Le seuil de directeur de la Finance s'applique aussi aux commandes du plan (point ouvert).
- Le Directeur, les responsables et les salariés ouvrent une session sur une fiche RH allégée
  (le formulaire d'Événements leur est fermé).
- Une session en échec dans la tâche planifiée (PDF, courriel) est journalisée et réessayée à
  l'heure suivante, sans bloquer les autres.
- Le type « Induction » de la vague 1 garde les courriels standard d'Événements (à voir).
