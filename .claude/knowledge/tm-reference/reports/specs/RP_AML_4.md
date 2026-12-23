# RP_AML_4 -- Liste des DOS / Suspicious Transaction Report (STR) List

> Version: V1 | Date: 20/02/2024 | Type: Liste

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Liste des DOS | Suspicious Transaction Report (STR) List |
| **Type** | Liste | List |
| **Paramètres** | Période à couvrir pour la date de création des DOS | Period to cover for STR trigger date |

## Champs de l'entête / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report name |
| Date de génération | Generation date |
| Période | Period |

## Champs à extraire / Fields to Extract

| Libellé FR | Libellé EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID KYC | KYC ID | Identifiant du client dans Reis KYC | Identifier in Reis KYC |
| ID système | System ID | Identifiant du client dans le système d'information Client | Identifier in the Client information system |
| Client | Client | Nom et prénom si Personne Physique / Raison sociale si Personne Morale | Last name and first name if Individual / Corporate name if Legal Entity |
| Type | Type | Type d'entité: PP/PM | Entity type: PP/PM (Individual/Legal Entity) |
| Nationalité | Nationality | Nationalité du client | Nationality if Individual / Country if Legal Entity |
| Agence | Branch | Agence à laquelle le client est affilié | Branch to which the client is affiliated |
| N° DOS | STR Number | Numéro de la déclaration de soupçon | Suspicious Transaction Report number |
| Création | Creation | Date de création | Creation date |
| Validation | Validation | Date de validation | Validation date |
