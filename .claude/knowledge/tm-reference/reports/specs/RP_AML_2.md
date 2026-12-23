# RP_AML_2 -- Liste de workflows AML / AML Workflows List

> Version: V1 | Date: 20/02/2024 | Type: Liste

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Liste de workflows AML | AML Workflows List |
| **Type** | Liste | List |
| **Paramètres** | Période à couvrir pour la date de déclenchement des workflows AML | Period to cover for AML workflow trigger date |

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
| ID système | System ID | Identifiant du client dans le système d'information | Identifier in the Client information system |
| Client | Client | Nom et prénom si Personne Physique / Raison sociale si Personne Morale | Last name and first name if Individual / Corporate name if Legal Entity |
| Type | Type | Type de l'entité: PP/PM | Entity type: PP/PM (Individual/Legal Entity) |
| Date de déclenchement du workflow | Workflow trigger date | Date de déclenchement du workflow | Workflow trigger date |
| Statut du Workflow | Workflow Status | En cours / Clôturé | In Progress / Closed |
| Délai de traitement | Processing Time | Délai de traitement: Si le workflow est clôturé, délai entre la date/heure de clôture et la date/heure de déclenchement. Si le workflow est en cours de traitement, délai entre date/heure de génération du rapport et date/heure de déclenchement du workflow | Processing time: If the workflow is closed, time between the closing date/time and the trigger date/time. If the workflow is in progress, time between the report generation date/time and the workflow trigger date/time |
