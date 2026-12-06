# his_hr_leave — congés, arrêts, visites médicales et un compte pour chaque salarié

Spec : `docs/superpowers/specs/2026-12-01-hr-wave2-time-to-pay-design.md` (§ 6.2, 6.3). Plan :
`docs/superpowers/plans/2026-12-01-hr-wave2-pr1-leave.md` (décisions numérotées).

Tous les salariés, enseignants compris. Le module natif **Congés** (`hr_holidays`) porte les
demandes, soldes et approbations ; ce module ajoute ce que le TO-BE demande en plus.

- **Un compte pour chaque salarié.** Action « Créer les comptes Odoo » sur la liste des salariés
  (Administration RH) : identifiant = courriel pro, sinon matricule ; les autres sont listés avec
  leur motif. À la signature d'une embauche, le compte est créé d'office. Sans courriel : « Imprimer
  les fiches de première connexion » pose un mot de passe neuf et l'imprime une seule fois.
- **Libre-service salarié** : donné par le poste à tout salarié (`hr.job._his_groupes_du_poste`),
  revu par la revue d'accès comme les autres rôles. Le salarié lit ses propres documents des types
  « visibles du salarié » (titres de congé, justificatifs, bulletins), rien d'autre.
- **Types de congé** (valeurs à valider, `noupdate`) : annuel (responsable seul), sans solde et
  absence exceptionnelle (responsable puis RH), maternité, maladie, accident du travail (RH), visite
  médicale (heures, saisie par la RH : jamais une absence injustifiée). **Jours calendaires**
  (Loi 90-11 art. 41) : week-ends compris, jours fériés exclus sauf « Jours fériés inclus ».
- **Approbation** : relance de l'approbateur après 48 h, escalade à l'Administration RH 48 h plus
  tard. Tout refus passe par un motif, envoyé au salarié.
- **Titre de congé** : PDF à la validation, classé au dossier (type « Titre de congé ») et envoyé
  par courriel. **Registre légal** : Dossiers RH > Congés > Registre légal des congés, par période,
  colonne de signature.
- **Droit annuel** : chaque 1er juillet, une attribution validée par salarié pour l'année de
  référence écoulée (30 jours × jours ouvrant droit / longueur de l'année, arrondi à la demi-
  journée, 30 au plus), valable jusqu'au 30 juin suivant. Le congé sans solde n'ouvre pas droit.
  « Congé annuel en cours d'acquisition » sur la fiche.
- **Arrêts (maladie, accident du travail, maternité)** : le salarié déclare avec la photo du
  justificatif. La pièce quitte le congé pour le dossier (type « Justificatif d'absence »,
  Sensible, médical) : **le responsable voit le type et les dates, jamais la pièce** ; la Paie RH
  la lit (Adm. 26). Déclaration tardive signalée ; liste de contrôle et procédures (plans
  d'activités, modifiables par la RH) lancées pour l'Administration RH ; accident du travail :
  échéance à 48 h dans l'échéancier et déclaration pré-remplie (libellés provisoires) ; arrêt
  long : visite de reprise à J-5 dans l'échéancier et retour préparé par le responsable.
- **Visites médicales** : Dossiers RH > Congés > Visites médicales. Un résultat solde la visite
  attendue (embauche ou reprise) ; le responsable voit apte / apte avec réserves / inapte, jamais
  les réserves.

## Réglages (Dossiers RH > Configuration > Réglages, bloc « Congés et absences »)

| Paramètre | Défaut | Source |
|---|---|---|
| Approbation du responsable | 48 h | Adm. 1 (« rappel automatique sous 48 h ») |
| Escalade à la RH après | 48 h de plus | W2-01 Δ3 (délai à fixer par la RH) |
| Début de l'année de référence | 7 (juillet) | Loi 90-11 |
| Transmission du justificatif | 48 h | Adm. 23 (délai à valider) |
| Déclaration d'accident du travail | 48 h | Adm. 24 |
| Alerte visite de reprise | 5 jours avant | W2-03 Δ7 |

Visite de reprise : à partir de 21 jours d'arrêt (maladie, accident), sur le type de congé.

## Mise en route

1. Installer, puis « Créer les comptes Odoo » sur tous les salariés ; imprimer les fiches de
   première connexion de ceux qui n'ont pas de courriel.
2. Soldes d'ouverture : import Odoo standard des attributions (Congés > Gestion > Attributions >
   Importer), modèle `data/templates/opening_balances.csv`.
3. Saisir les jours fériés de l'année (Congés > Configuration > Jours fériés) : les fêtes
   religieuses changent de date chaque année.

## Quitter la page avec une demande ouverte

Le client web d'Odoo enregistre un formulaire ouvert quand l'onglet se ferme, se
recharge ou passe en arrière-plan. Pour une demande de congé **nouvelle** (fenêtre
« Nouveau congé » comme formulaire complet), ce module l'en empêche
(`static/src/leave_form_unload.js`) : rien ne part chez le responsable sans clic sur
« Soumettre la demande », et le navigateur demande confirmation si la demande a été
commencée (audit UX RH, bug 5). Quitter une demande commencée par le fil d'Ariane ou
un menu demande de l'abandonner ou de rester ; l'enregistrer (icône nuage) la soumet,
comme le bouton « Soumettre ». Les autres formulaires gardent le comportement d'Odoo.

## Limite connue (comportement d'Odoo)

- **Période qui chevauche une autre demande** : Odoo affiche l'avertissement en tête
  de la fenêtre et retire le bouton « Soumettre la demande » (ordinateur comme
  téléphone) tant que le chevauchement existe. Il faut annuler ou modifier l'autre
  demande d'abord (audit UX RH, bug 20).
