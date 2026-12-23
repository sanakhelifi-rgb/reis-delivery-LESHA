# RP_KYC_2 -- Etat des mises à jour d’une liste de surveillance privée sur une période donnée / Status of updates to a private watchlist over a given period

> **DEPRECATED** -- This report specification has been abandoned (abandonne).
>
> Version: V1 | Date: 22/03/2024 | Type: Liste / List

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Etat des mises à jour d’une liste de surveillance privée sur une période donnée | Status of updates to a private watchlist over a given period |
| **Type** | Liste | List |
| **Parametres** | Période à couvrir pour l’état des mises à jour | Period to cover for update status |

## Champs de l'entete / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report name |
| Date de génération | Generation date |
| Nom de la liste de surveillance | Watchlist name |
| Période | Period |

## Champs a extraire / Fields to Extract

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| Type de personne | Person Type | Personne/Entité/Véhicule/etc | Person/Entity/Vehicle/etc |
| Nombre de personnes ajoutées/modifiées | Number of Persons Added/Modified | Nombre de personnes ajoutées/modifiées pour le type précisé | Number of persons added/modified for the specified type |
| Nombre de personnes désactivées | Number of Persons Deactivated | Nombre de personnes désactivées de la liste pour le type précisé | Number of persons deactivated from the list for the specified type |
