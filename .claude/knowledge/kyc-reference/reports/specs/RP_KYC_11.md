# RP_KYC_11 -- Liste des clients bloqués / Blocked Client List

> Version: V1 | Date: 15/03/2024 | Type: Liste / List

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Liste des clients bloqués | Blocked Client List |
| **Type** | Liste | List |
| **Parametres** | Période à couvrir pour la date de blocage des clients | Period to be covered for the client blocking date |

## Champs de l'entete / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report name |
| Date de génération | Generation date |
| Nombre total de clients bloqués | Period covered for the client blocking date |
| Période couverte pour la date de blocage des clients | — |

## Champs a extraire / Fields to Extract

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID KYC | KYC ID | Identifiant dans Reis KYC | Identifier in Reis KYC |
| ID système | System ID | Identifiant dans le système d’information Client | Identifier in the Client information system |
| Client | Client | Nom et prénom si Personne Physique Raison sociale si Personne Morale | Last name and first name if Individual Corporate name if Legal Entity |
| Type | Type | Type d’entité: PP/PM | Entity type: PP/PM (Individual/Legal Entity) |
| Nationalité | Nationality | Nationalité du client | Nationality if Individual Country if Legal Entity |
| Agence | Branch | Agence à laquelle le client est affilié | Branch to which the client is affiliated |
| Date de création | Creation Date | Date de création de la fiche client sur Reis | Creation date of the client record on Reis |
| Date de blocage | Blocking Date | Date de blocage du client | Date the client was blocked |
