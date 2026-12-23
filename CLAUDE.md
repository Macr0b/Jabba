# Jabba — la charte du projet

Ce fichier rassemble les règles de Jabba. Toute personne (ou tout assistant) qui touche au code les suit. La
plupart sont vérifiées par les essais : une règle cassée fait échouer les tests, et une version ne se publie
qu'avec des tests verts.

## Principes

- **Le moins possible à faire pour l'humain.** On veut un outil : on l'ajoute dans l'Établi, Jabba installe et
  règle tout. Une saisie n'est demandée que si elle est indispensable. Ce qui peut être automatisé sans risque
  l'est, dans Jabba ou dans le script d'installation ; ce qui pourrait casser le serveur sans qu'on comprenne
  pourquoi reste manuel, et expliqué.
- **Pour tout le monde.** Chaque changement marche pour quiconque installe son serveur avec la méthode, et sur un
  serveur installé de zéro, du premier coup, sans étape de rattrapage.
- **La sécurité d'abord.** Moindre privilège, rien de secret dans le dépôt, actions du serveur validées
  (`app/host/actions*.py`), chaque version signée. Chaque route de l'API est inscrite sous son niveau dans
  `tests/route_rights.py` (la carte des droits) : les essais vérifient que le code le demande et qu'en dessous on est
  refusé.
- **Natif plutôt qu'un programme de plus.** Ce qui peut être fait dans le code de Jabba l'est, en reprenant ce
  que les outils remplacés font de mieux.
- **Sobre.** Ne pas réveiller un disque ni faire tourner le processeur pour rien ; les tâches lourdes vont dans
  les heures de travail choisies.
- **Tester tout le champ.** Une correction vaut pour tous les cas voisins (tous les formats, tous les écrans,
  ordinateur et téléphone), pas seulement celui signalé.
- **Pas de conflit entre les capacités.** Avant d'ajouter une capacité (un miroir, un outil, une tâche de fond…),
  lister tout ce qu'elle touche déjà dans Jabba (disques, veille, chiffrement, sauvegardes, installation, écrans…),
  régler chaque point, et en faire un test. Exemple : un disque d'un miroir n'est jamais pris pour un disque
  externe, ni proposé à l'effacement seul.

## Code

- Noms, données, API et tests en anglais ; **commentaires en français**.
- Chaque fichier commence par un commentaire avec un **Sommaire** qui nomme chacune de ses fonctions.
- **Une instruction par ligne**, jamais de code compressé.
- **Un fichier = une responsabilité.** Au plus 600 lignes par fichier Python, 500 par fichier de l'interface.
- **Des fonctions courtes** : 50 lignes en Python, 80 dans l'interface. Pas trop de chemins dans une fonction
  (ruff, C901).
- **Pas de code recopié** : un bloc qui revient devient une fonction partagée.
- **Pas d'export inutile** dans l'interface.
- Feuilles de style : une responsabilité chacune, au plus 450 lignes.
- Tout le code respecte ces limites (la liste DEBT de `tests/test_code_shape.py` est vide) : un dépassement fait
  échouer les tests, on redécoupe avant de pousser.
- **Des tests avec chaque changement**, et jamais de code poussé sans essais.

## Ergonomie

- S'inspirer des meilleures applis du genre, sans complexifier.
- **Un seul nom par outil**, partout : menu, titre, Établi, Guide.
- **Les boutons d'un écran** : dans un écran à onglets, sous les onglets (`tabToolbarHtml`) ; sans onglets, dans
  l'en-tête. **Un seul bouton principal** visible à la fois ; les boutons des listes et des cartes restent
  simples.
- **Un écran vide montre une seule chose : la première action.** Pas de compteurs à zéro, pas de bouton qui ne
  peut encore servir à rien.
- **Rien ne déborde**, sur ordinateur comme sur téléphone ; les zones à toucher font au moins 24 px ; un champ ne
  fait pas zoomer le téléphone.
- **Navigation** : retour et avant marchent partout ; un sous-écran déclare son parent (`<a hidden data-parent>`).
- **Le Guide** : chaque écran a sa fiche (bouton « ? », `PAGE_TOPIC`), et chaque option un peu complexe aussi.
- Un écran long sur téléphone se découpe en onglets (`components/tabs.js`).
- Tout outil utile peut s'installer comme une appli sur le téléphone.
- Accessibilité : WCAG 2.2 AA, vérifiée sur chaque écran.

## Textes

- On tutoie, en français simple.
- **Aucune marque ni appli du commerce** dans les notes de version, les commentaires et les données de test :
  « téléphone », « ordinateur », « navigateur »… Les textes de l'appli ne nomment un système que si l'usager en a
  besoin pour agir. Les logiciels libres peuvent être nommés.
- Toutes les phrases de l'interface passent par `t()` (le catalogue `app/static/locales/fr.json` se régénère).
- Notes de version (`app/versions.json`) : rangées par type (`new`, `improved`, `fixed`, `security`, `internal`),
  écrites pour l'usager, sans émoji.

## Avant chaque commit

```
prettier --write <fichiers js et css changés>
node tests/js_tools/standards.cjs app/static/js
node tests/js_tools/tag_texts.cjs app/static/js --verifier
node tests/js_tools/extract_texts.cjs
node tests/js_tools/icons.cjs            # si la liste des icônes a changé
ruff check app tests && ruff format app tests
cd app && python -m pytest ../tests -q --ignore=../tests/ui
cd app && python -m pytest ../tests/ui -q   # l'interface, dans un vrai navigateur (une dizaine de minutes)
```

`tests/ui/test_zz_audit.py` passe chaque écran au crible des règles d'ergonomie ci-dessus. Ce qu'aucun test ne
juge (est-ce clair ? agréable ?) se regarde à l'œil, avec des captures de chaque écran, à chaque nouvel outil et
une fois par trimestre.

## Publier

Une version = tests verts sur GitHub, puis une signature faite par le mainteneur avec sa clé (jamais dans le
dépôt) : `signatures/vX.Y.Z.sig`. Les serveurs vérifient cette signature avant d'installer une mise à jour. On
regroupe les changements pour publier le moins souvent possible.
