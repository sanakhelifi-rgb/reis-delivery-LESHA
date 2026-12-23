# Post Go-Live AML Monitoring Report -- Monitoring Post Go Live AML / Post Go-Live AML Monitoring Reporting

> Version: V1 | Date: 07/04/2025 | Type: Liste / Statistique

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Monitoring Post Go Live AML | Monitoring Post Go Live AML |
| **Type** | Liste / Statistique | List / Statistics |

## Champs de l'entête / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report Name |
| Date d'exploitation de Reis | Reis Operation Date |

## Données à extraire / Data to Extract

### Etat de l'alimentation des données AML / AML Data Feed Status

| Libellé FR | Libellé EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| Jour d'injection | Injection Day | Date d'injection des transactions et des contrats | Date of transaction and contract injection |
| Contrats injectés | Injected Contracts | Nombre de contrats injectés | Number of contracts injected |
| Transactions injectées | Injected Transactions | Nombre de transactions injectées | Number of transactions injected |

### Etat des balayages AML / AML Scan Status

| Libellé FR | Libellé EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID | ID | ID du balayage | Scan ID |
| Nom | Name | Nom du balayage | Scan name |
| Date de début | Start Date | Date de lancement du balayage | Scan start date |
| Date de fin | End Date | Date de fin du balayage | Scan end date |
| Durée d'exécution | Execution Duration | La durée d'exécution du balayage | Scan execution duration |
| Statut | Status | Statut du balayage | Scan status |
| Alertes | Alerts | Nombre d'alertes remontées | Number of alerts raised |
| Nombre d'écritures | Number of Entries | Le nombre d'entrées écrites | Number of entries written |

### Etat des workflows / Workflow Status

| Libellé FR | Libellé EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| Nombre de workflows déclenchés | Number of workflows triggered | Nombre de workflows déclenchés du jour | Number of workflows triggered |
| Nombre de workflows clôturés | Number of workflows completed | Nombre de workflows clôturés du jour | Number of workflows closed |

### Etat des tâches utilisateur dans les workflows / User Task Status in Workflows

| Libellé FR | Libellé EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| Nombre de workflows déclenchés | Number of workflows triggered | Nombre de workflows déclenchés du jour | Number of workflows triggered |
| Nombre de workflows clôturés | Number of workflows completed | Nombre de workflows clôturés du jour | Number of workflows closed |

### Etat des alertes / Alerts Status

| Libellé FR | Libellé EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| Statut de l'alerte et nombre d'alerte par statut | Alert Status and Count per Status | Statut de l'alerte: Non traitée / En cours / Confirmée / Ignorée | Alert status: Unprocessed / In Progress / Confirmed / Ignored |
| Nombre d'alertes par statut | Number of alerts per status | Nombre d'alertes par statut | Number of alerts per status |
| Nombre total des alertes AML | Total number of AML alerts | Nombre total des alertes AML | Total number of AML alerts |
| Nombre des clients suspects | Number of suspicious clients | Nombre des clients suspects | Number of suspicious clients |
