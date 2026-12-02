# his_hr_qvp — qualité de vie au travail, rétention et turnover

Spec : `docs/superpowers/specs/2026-12-02-hr-wave2-part2-talent-design.md` (§ 6.2, 6.5, 6.6). Plan :
`docs/superpowers/plans/2026-12-02-hr-wave2-part2-pr3-qvp.md` (décisions numérotées).

**Deux interrupteurs, éteints à l'installation** (Dossiers RH > Configuration > Réglages, bloc
« Quality of work life (to validate) ») :
- **QVP Campaigns** : à allumer une fois le personnel informé de ce qui est collecté et de qui le
  lit (devoir d'information, Loi 18-07) ;
- **Retention Alerts** : à allumer une fois le cadre de profilage validé (Rec. 43).

Éteints, rien n'est envoyé et aucun signal n'est calculé ; les écrans et les dossiers de rétention
ouverts à la main fonctionnent.

- **Campagne QVP mensuelle** (W2-10 Δ1, Rec. 39) : le jour d'envoi (le 1er par défaut), chaque
  salarié actif qui a un compte reçoit directement son lien (courriel, ou boîte Odoo sans
  courriel), jamais par son responsable. Les nouveaux venus dans leur premier mois ne sont pas
  invités (les suivis 1/3/6 mois les couvrent). Questionnaire « Quality of Work Life » (Sondages) :
  neuf questions de 1 à 5 et un commentaire, précédés de la mention de qui lit les réponses ;
  la RH l'adapte. Relance à 7 jours ; le dernier jour du mois compte en entier, la campagne se
  clôt le lendemain. Chaque réponse a un score (%) et une couleur : vert ≥ 70 %, rouge < 50 %.
- **Confidentialité** : les réponses du questionnaire QVP sont fermées à **tous** par deux règles
  globales (gestionnaires et utilisateurs Sondages compris : Campus+, recrutement, formation). Le
  résultat personnel (score, couleur, intention de rester, commentaire) est lu par Talent et la
  Responsable RH seulement (QVP Campaigns > réponses). Le questionnaire lui-même (titre, type) ne
  se modifie ni ne se supprime hors administration technique : changer son type rouvrirait les
  réponses. Les questions restent modifiables par la RH. Personne n'est averti de qui a répondu.
- **Satisfaction des responsables** : le même jour, chaque responsable a une tâche « Rate your
  team » et l'écran Dossiers RH > Rate My Team : une note de 1 à 5 par collaborateur direct, avec
  un exemple concret obligatoire. Modifiable jusqu'à la clôture, figée ensuite. Le salarié ne la
  voit jamais ; Talent et la Responsable RH la lisent.
- **Vue Talent** (Quality of Work Life > Talent View, Sensible) : par salarié, dernière couleur
  QVP, dernière satisfaction et moyenne de l'année, anomalies de pointage injustifiées sur 3 mois,
  actions de développement ouvertes, dossier de rétention ouvert. Jamais sur la fiche salarié.
- **Feu tricolore d'équipe** (W2-10 Δ2) : à la clôture, une photo par département : invités,
  répondants, taux, score, couleur et moyenne par question. **Moins de 5 répondants : ni score,
  ni couleur, ni détail.** Lu par Talent, la Responsable RH et le Directeur ; les responsables
  d'équipe ne le voient pas. Une équipe rouge (au-dessus du minimum) donne à la formation RH la
  tâche « Consider managerial training for <responsable> » (Rec. 38), posée sur le résultat de
  l'équipe : la formation RH lit les équipes rouges seulement.
- **Signaux de rétention** (W2-10 Δ3, Rec. 43, alertes allumées), comptés à la clôture pour chaque
  invité :
  - QVP rouge ;
  - intention de rester à 1 ou 2 ;
  - satisfaction du responsable ≤ 2 ;
  - au moins 3 anomalies injustifiées dans le mois ;
  - une mobilité refusée dans les 6 derniers mois.

  À partir de 2 signaux, et sans dossier déjà ouvert, un **dossier de rétention** s'ouvre avec ses
  signaux. Talent a une tâche ; le responsable direct est informé que Talent va rencontrer la
  personne, **sans les signaux**. Sous le seuil, rien n'est conservé.
- **Dossier de rétention** (Talent, ou ouvert à la main à tout moment) : date d'entretien, résumé,
  solutions (formation, mobilité, changement de poste, coaching, autre). « Record the Interview »
  fait de chaque solution une action du plan de développement ; une mobilité ou un changement de
  poste ouvre aussi un brouillon de demande de mobilité. La Responsable RH suit les actions ; le
  dossier se clôt quand elles sont terminées.
- **Écarts aux suivis** (W2-10 Δ6) : sur la liste des suivis 1/3/6 mois, « Add Development
  Action » ouvre une action pour le salarié.
- **Turnover trimestriel** (W2-10 Δ4-5, Rec. 44) : pendant le premier mois d'un trimestre, le
  rapport du trimestre précédent est produit (une société en échec est réessayée le lendemain, une
  société sans salarié n'en a pas) et **figé** (Quality of Work Life > Generate pour un trimestre
  passé). Il contient :
  - les effectifs au début, à la fin et en moyenne ;
  - les départs effectifs par motif et par motif principal ;
  - le taux global et par département, par responsable et par ancienneté (< 1, 1-3, 3-5, > 5 ans) ;
  - au T4, l'année entière.

  Le coût de chaque départ additionne :
  - la formation reçue sur 24 mois ;
  - le coût de recrutement du remplaçant (champs « Replaces » et « Recruitment Cost » de
    l'embauche) ;
  - une estimation de remplacement (salaire × facteur). Tant que le facteur est vide, cette part est
    omise et le rapport le dit.

  Le PDF va à la Responsable RH et au Directeur. Talent écrit l'analyse et propose des actions ; le
  Directeur accepte ou refuse chacune. Une action acceptée pour un salarié devient une action de
  développement, et la Responsable RH la suit jusqu'à « Done ».
- **Motif de départ** : « Quality of work life » s'ajoute à la liste de la vague 1 (Rec. 42).

## Rôles

| Rôle | Droits |
|---|---|
| Talents | Campagnes et réponses individuelles, notes des responsables, vue Talent, dossiers de rétention, rapports et actions de turnover. |
| Responsable RH | Idem (le rôle implique Talents) ; suit les actions. |
| Directeur exécutif (RH) | Feu tricolore d'équipe et rapports de turnover ; décide des actions trimestrielles. Jamais une réponse ni une note individuelle. |
| Responsable d'équipe | Note son équipe chaque mois ; ni réponses, ni résultats d'équipe, ni dossiers. |
| Formation RH | Reçoit les propositions de formation managériale. |
| Salarié | Répond par son lien ; ne voit ni son résultat dans le back-office ni sa note. |

## Valeurs à valider

| Paramètre | Défaut | Source |
|---|---|---|
| Campagnes QVP / Alertes de rétention | éteintes / éteintes | Loi 18-07, Rec. 43 |
| Jour d'envoi, relance, clôture | 1er, après 7 jours, dernier jour du mois | Rec. 39 |
| Nouveaux venus exclus | premier mois | choix de conception (les suivis les couvrent) |
| Seuils de couleur | vert ≥ 70 %, rouge < 50 % | choix de conception |
| Répondants minimum pour un résultat d'équipe | 5 | W2-10 Δ2 |
| Satisfaction basse | ≤ 2 sur 5 | choix de conception |
| Anomalies injustifiées (signal) | ≥ 3 dans le mois | choix de conception |
| Signaux pour un dossier de rétention | 2 | Rec. 43 « seuil à fixer » ; choix de conception |
| Tranches d'ancienneté | < 1, 1-3, 3-5, > 5 ans | choix de conception |
| Facteur de coût de remplacement (mois de salaire) | vide | Rec. 44 |

## Mise en route

1. Adapter le questionnaire « Quality of Work Life » (Sondages) et le texte d'information.
2. Informer le personnel, puis allumer « QVP Campaigns ».
3. Après la validation juridique du profilage, allumer « Retention Alerts ».
4. Fixer le facteur de coût de remplacement quand la RH l'a décidé.
5. Le premier rapport de turnover arrive au début du trimestre suivant ; « Generate » produit les
   trimestres passés à partir des départs de la vague 1.

## Limites connues

- Le score d'une réponse est celui du module Sondages : toutes les réponses à 1 donnent 20 %.
- Une réponse arrivée après la clôture est gardée mais ne compte pas dans la photo de l'équipe.
- L'effectif à une date compte les salariés dont le premier contrat a commencé et qui ne sont pas
  partis ; un salarié sans date de contrat n'est pas compté, ni un salarié archivé sans départ
  enregistré.
- Le responsable d'un départ est le responsable enregistré sur la fiche au moment du rapport.
