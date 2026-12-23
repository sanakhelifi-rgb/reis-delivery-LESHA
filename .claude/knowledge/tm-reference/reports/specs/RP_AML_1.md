# RP_AML_1 -- Liste des alertes AML / AML Alerts List

> Version: V1 | Date: 20/02/2024 | Type: Liste

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Liste des alertes AML | AML Alerts List |
| **Type** | Liste | List |
| **Paramètres** | Période à couvrir pour la date de création des alertes | Period to cover for alert creation date |

## Champs de l'entête / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report name |
| Date de génération | Generation date |
| Période | Period |

## Champs à extraire / Fields to Extract

| Libellé FR | Libellé EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID KYC | KYC ID | Identifiant dans Reis KYC | Identifier in Reis KYC |
| ID système | System ID | Identifiant dans le système d'information Client | Identifier in the Client information system |
| Client | Client | Nom et prénom si PP / Raison sociale si PM | Last name and first name if Individual / Corporate name if Legal Entity |
| Type | Type | Type de l'entité: PP/PM | Entity type: PP/PM |
| Date de l'alerte | Alert date | Date de création de l'alerte | Alert creation date |
| Indicateur | Indicator | Nom de l'indicateur qui a déclenché l'alerte | Name of the indicator that triggered the alert |
| Comportement suspect | Suspicious Behavior | Nom du comportement suspect qui a déclenché l'alerte | Name of the suspicious behavior that triggered the alert |
| Statut de l'alerte | Alert Status | Non traitée/Confirmée/Ignorée | Not processed/Confirmed/Ignored |
| Délai de traitement | Processing Time | Délai de traitement de l'alerte | Alert processing time |
