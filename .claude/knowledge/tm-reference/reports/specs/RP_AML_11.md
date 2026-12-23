# RP_AML_11 -- Liste des clients good guys / Good Guys Client List

> Version: V1 | Date: 02/05/2024 | Type: Liste

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Liste des clients good guys | Good Guys Client List |
| **Type** | Liste | List |

## Prérequis / Prerequisites

| FR | EN |
|----|-----|
| Module Reis AML activé | Reis AML module activated |
| Fonctionnalité d'exclusion des règles AML activée | AML rule exclusion functionality enabled |

## Champs de l'entête / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report name |
| Date de génération | Generation date |
| Liste des clients faisant l'objet d'une ou plusieurs exclusions des règles AML | List of clients subject to one or more AML rule exclusions |

## Champs à extraire / Fields to Extract

| Libellé FR | Libellé EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID KYC | KYC ID | Identifiant dans Reis KYC | Identifier in Reis KYC |
| ID système | System ID | Identifiant dans le système d'information Client | Identifier in the Client information system |
| Client | Client | Nom et prénom si Personne Physique / Raison sociale si Personne Morale | Last name and first name if Individual / Corporate name if Legal Entity |
| Type | Type | Type d'entité: PP/PM | Entity type: PP/PM (Individual/Legal Entity) |
| Date de début | Start Date | Date de début de l'exclusion | Exclusion start date |
| Date de fin | End Date | Date de fin de l'exclusion | Exclusion end date |
