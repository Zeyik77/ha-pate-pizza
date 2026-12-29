# Pâte à pizza pour Home Assistant

Intégration avec carte incluse : recette, planning à rebours depuis l'heure du repas, rappels sur le téléphone, journal des fournées.

![Recette, planning et journal](images/apercu.png)

## Installation avec HACS

[![Ouvrir dans HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Zeyik77&repository=ha-pate-pizza&category=integration)

1. Toucher le bouton, ou dans HACS : menu ⋮ → Dépôts personnalisés, coller `https://github.com/Zeyik77/ha-pate-pizza`, type **Intégration**.
2. Télécharger **Pâte à pizza**, puis redémarrer Home Assistant.
3. Paramètres → Appareils et services → Ajouter une intégration → **Pâte à pizza**.
4. Sur un tableau de bord : Ajouter une carte → **Pâte à pizza**. Recharger la page si elle n'apparaît pas.

## Installation manuelle

1. Copier le dossier `custom_components/pate_pizza` dans `/config/custom_components/`.
2. Redémarrer Home Assistant.
3. Paramètres → Appareils et services → Ajouter une intégration → **Pâte à pizza**.
4. Sur un tableau de bord : Ajouter une carte → **Pâte à pizza**. Recharger la page si elle n'apparaît pas.

La carte est déclarée toute seule dans les ressources.

```yaml
type: custom:pate-pizza-card
compact: false   # true : en-tête et bouton seulement
```

## Calculs

- La levure est saisie en équivalent levure fraîche : en % de la farine du préferment, ou de toute la farine en méthode directe. La levure sèche est obtenue en divisant (par 2 par défaut, réglable).
- Recettes fournies : « Mode pizzaiolo activé (biga) », d'après le [protocole de Mon Fournil](https://www.monfournil.fr/academie-de-la-pizza/les-protocoles/mode-pizzaiolo-active/), et les deux pâtes directes de l'e-book d'Aymeric Provence (« Direct 24h à TC », au froid ; « Direct 6 à 8h à TA », à température ambiante). Pour la seconde, la levure suit la température de la cuisine, de 15 à 25 °C.
- Eau d'une pâte directe : 60 − (température de la farine + de l'air + échauffement du pétrin).
- Eau de la biga : 20 °C si elle passe ensuite au frigo, sinon 55 − température ambiante − température de la farine (règle de Giorilli). La farine est supposée à température ambiante.
- Eau du pétrissage avec biga ou poolish : bilan thermique pour finir à la température visée, en tenant compte de l'échauffement du pétrin. Après une fournée, mesurer la pâte : si elle finit 2 °C trop chaude, ajouter 2 à « Échauffement au pétrissage ».

## Automatisations

L'événement `pate_pizza_step` part à chaque étape (`step` : `preferment`, `preferment_frigo`, `petrissage`, `frigo`, `boulage`, `patons_frigo`, `sortie`, `prechauffage`, `cuisson`).

```yaml
alias: Pizza - annonce des étapes
triggers:
  - trigger: event
    event_type: pate_pizza_step
actions:
  - action: persistent_notification.create
    data:
      title: "{{ trigger.event.data.name }}"
      message: "{{ trigger.event.data.text }}"
```

## Publier une nouvelle version

1. Changer le numéro dans `manifest.json`, `const.py` et `pate-pizza-card.js`, puis compléter `CHANGELOG.md`.
2. Pousser sur `main`. Si les tests passent, la version est publiée toute seule et HACS la propose.

## Licence

MIT
