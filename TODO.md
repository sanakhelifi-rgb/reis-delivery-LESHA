# PROJECT WBS -- Task Tracker

> **This file is the single source of truth for project progress.**
> Generated from `docs/WBS_REIS.xlsx` with chantier-based structure.
> Compatible with `scripts/internal/check-quality-gates.py` and all project tooling.
>
> **Legend:**
> - `[ ]` -- Not started
> - `[~]` -- In progress (with assignee)
> - `[x]` -- Completed (with timestamp and validator result)
> - `[!]` -- Blocked (with reason)
> - `🔒 GATE` -- Review/approval checkpoint
> - `📎 DISABLED` -- TFS module not enabled in PROJECT.yaml

---

## Phase 1: Project Kickoff & Requirements

### 1.1 Project Management -- Kickoff

**Chantier: PM-START** — Initiation projet et Kick off

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 1 | PM-START-01 | Handover Sales | PM | [ ] | -- | -- |
| 2 | PM-START-02 | Etude du périmètre projet | PM | [ ] | PM-START-01 | -- |
| 3 | PM-START-03 | Constitution de l'équipe projet | PM | [ ] | PM-START-02 | -- |
| 4 | PM-START-04B | Documentation des exigences réglementaires par juridiction | SA | [ ] | PM-START-03 | -- |
| 5 | PM-START-04 | Elaboration et livraison de la liste des pré-requis | PM | [ ] | PM-START-04B | -- |
| 6 | PM-START-05 | 🔒 GATE: Revue qualité interne de la liste des prérequis | PM | [ ] | PM-START-01..PM-START-04 | -- |
| 7 | PM-START-06 | Livraison des pré-requis | PM | [ ] | PM-START-05 | -- |
| 8 | PM-START-07 | Elaboration et validation du planning projet | PM | [ ] | PM-START-06 | -- |
| 9 | PM-START-08 | Elaboration du support de kick-off | PM | [ ] | PM-START-07 | -- |
| 10 | PM-START-09 | 🔒 GATE: Revue qualité interne du support de kick-off | PM | [ ] | PM-START-01..PM-START-08 | -- |
| 11 | PM-START-10 | Réunions de cadrage, pré-kick-off et kick-off | PM | [ ] | PM-START-09 | -- |

### 1.2 Environment Setup

**Chantier: SETUP-INSTALL** — Setup environnement et Installation de Reis

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 12 | SETUP-INSTALL-01 | Livraison de l'environnement de recette | IE | [ ] | -- | -- |
| 13 | SETUP-INSTALL-02 | Livraison de l'environnement de production | IE | [ ] | SETUP-INSTALL-01 | -- |
| 14 | SETUP-INSTALL-03 | Installation de Reis sur l'environnement de recette | IE | [ ] | SETUP-INSTALL-02 | -- |
| 15 | SETUP-INSTALL-04 | Installation de Reis sur l'environnement de production | IE | [ ] | SETUP-INSTALL-03 | -- |
| 16 | SETUP-INSTALL-05 | Déploiement des watchlists sur l'environnement de recette | IE | [ ] | SETUP-INSTALL-04 | -- |
| 17 | SETUP-INSTALL-06 | Déploiement des watchlists sur l'environnement de production | IE | [ ] | SETUP-INSTALL-05 | -- |
| 18 | SETUP-INSTALL-07 | 🔒 GATE: Revue qualité technique des installations de Reis | IE | [ ] | SETUP-INSTALL-01..SETUP-INSTALL-06 | -- |

### 1.3 KYC Functional Specifications

**Chantier: KYC-SFD** — Définition de la cible : aspects fonctionnels

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 19 | KYC-SFD-01 | Définition des listes de surveillances | FC | [ ] | -- | -- |
| 20 | KYC-SFD-02 | Définition du workflow décisionnel d'entrée en relation | SA | [ ] | KYC-SFD-01 | -- |
| 21 | KYC-SFD-03 | Définition du workflow d'initiation | SA | [ ] | KYC-SFD-02 | -- |
| 22 | KYC-SFD-04 | Définition du workflow de recertification | SA | [ ] | KYC-SFD-03 | -- |
| 23 | KYC-SFD-05 | Définition de la matrice des risques | SA | [ ] | KYC-SFD-04 | -- |
| 24 | KYC-SFD-06 | Définition des Fiches clients | FC | [ ] | KYC-SFD-05 | -- |
| 25 | KYC-SFD-07 | Définition des reportings | FC | [ ] | KYC-SFD-06 | -- |
| 26 | KYC-SFD-08 | Définition des balayages | SA | [ ] | KYC-SFD-07 | -- |
| 27 | KYC-SFD-09 | Définition de la matrice des habilitations | SA | [ ] | KYC-SFD-08 | -- |
| 28 | KYC-SFD-10 | Elaboration et livraison des spécifications fonctionnelles détaillées KYC | FC | [ ] | KYC-SFD-09 | -- |
| 29 | KYC-SFD-11 | 🔒 GATE: Revue qualité interne des SFD | QA | [ ] | KYC-SFD-01..KYC-SFD-10 | -- |
| 30 | KYC-SFD-12 | 🔒 GATE: Validation SFD KYC (Signature du PV) | PM | [ ] | KYC-SFD-01..KYC-SFD-11 | -- |

### 1.4 KYC Technical Specifications

**Chantier: KYC-STD** — Définition de la cible : aspects techniques

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 31 | KYC-STD-01 | Définition du mécanisme d'intégration KYC | IE | [ ] | -- | -- |
| 32 | KYC-STD-02 | Définition du Datamapping KYC et du mode d'import du stock clients | IE | [ ] | KYC-STD-01 | -- |
| 33 | KYC-STD-03 | Elaboration et livraison des spécifications techniques détaillées KYC | FC, IE | [ ] | KYC-STD-02 | -- |
| 34 | KYC-STD-04 | 🔒 GATE: Revue qualité interne des STD | QA | [ ] | KYC-STD-01..KYC-STD-03 | -- |
| 35 | KYC-STD-05 | 🔒 GATE: Validation STD KYC (Signature du PV) | PM | [ ] | KYC-STD-01..KYC-STD-04 | -- |

### 1.5 AML Functional Specifications

**Chantier: AML-SFD** — Définition de la cible AML : aspects fonctionnels

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 36 | AML-SFD-01 | Définition du workflow de traitement des alertes | SA | [ ] | -- | -- |
| 37 | AML-SFD-02 | Définition des segments AML | SA | [ ] | AML-SFD-01 | -- |
| 38 | AML-SFD-03 | Définition des indicateurs | SA | [ ] | AML-SFD-02 | -- |
| 39 | AML-SFD-04 | Définition des reportings | FC | [ ] | AML-SFD-03 | -- |
| 40 | AML-SFD-05 | Définition des habilitations | SA | [ ] | AML-SFD-04 | -- |
| 41 | AML-SFD-06 | Elaboration des spécifications fonctionnelles détaillées AML | FC | [ ] | AML-SFD-05 | -- |
| 42 | AML-SFD-07 | 🔒 GATE: Revue qualité interne des SFD | QA | [ ] | AML-SFD-01..AML-SFD-06 | -- |
| 43 | AML-SFD-08 | 🔒 GATE: Validation SFD AML (Signature du PV) | PM | [ ] | AML-SFD-01..AML-SFD-07 | -- |

### 1.6 AML Technical Specifications

**Chantier: AML-STD** — Définition de la cible AML : aspects techniques

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 44 | AML-STD-01 | 🔒 GATE: Définition du mécanisme d'intégration et Datamapping AML (Signature du PV) | IE | [ ] | -- | -- |
| 45 | AML-STD-02 | Elaboration des spécifications techniques détaillées AML | FC, IE | [ ] | AML-STD-01 | -- |
| 46 | AML-STD-03 | 🔒 GATE: Revue qualité interne des STD | QA | [ ] | AML-STD-01..AML-STD-02 | -- |
| 47 | AML-STD-04 | 🔒 GATE: Validation STD AML (Signature du PV) | PM | [ ] | AML-STD-01..AML-STD-03 | -- |

### 1.7 TFS Functional Specifications 📎 DISABLED

**Chantier: TFS-SFD** — Définition de la cible TFS : aspects fonctionnels

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 48 | TFS-SFD-01 | Définition du workflow de traitement des alertes | -- | [ ] 📎 DISABLED | -- | -- |
| 49 | TFS-SFD-02 | Définition des listes de surveillance et seuils TFS | -- | [ ] 📎 DISABLED | TFS-SFD-01 | -- |
| 50 | TFS-SFD-03 | Définition des indicateurs TFS | -- | [ ] 📎 DISABLED | TFS-SFD-02 | -- |
| 51 | TFS-SFD-04 | Définition des reportings TFS | -- | [ ] 📎 DISABLED | TFS-SFD-03 | -- |
| 52 | TFS-SFD-05 | Définition des habilitations TFS | -- | [ ] 📎 DISABLED | TFS-SFD-04 | -- |
| 53 | TFS-SFD-06 | Elaboration des spécifications fonctionnelles détaillées TFS | -- | [ ] 📎 DISABLED | TFS-SFD-05 | -- |
| 54 | TFS-SFD-07 | 🔒 GATE: Revue qualité interne des SFD | -- | [ ] 📎 DISABLED | TFS-SFD-01..TFS-SFD-06 | -- |
| 55 | TFS-SFD-08 | 🔒 GATE: Validation SFD TFS (Signature du PV) | -- | [ ] 📎 DISABLED | TFS-SFD-01..TFS-SFD-07 | -- |

### 1.8 TFS Technical Specifications 📎 DISABLED

**Chantier: TFS-STD** — Définition de la cible TFS: aspects techniques

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 56 | TFS-STD-01 | 🔒 GATE: Définition du mécanisme d'intégration TFS (Signature du PV) | -- | [ ] 📎 DISABLED | -- | -- |
| 57 | TFS-STD-02 | Elaboration des spécifications techniques détaillées TFS | -- | [ ] 📎 DISABLED | TFS-STD-01 | -- |
| 58 | TFS-STD-03 | 🔒 GATE: Revue qualité interne des STD | -- | [ ] 📎 DISABLED | TFS-STD-01..TFS-STD-02 | -- |
| 59 | TFS-STD-04 | 🔒 GATE: Validation STD TFS(Signature du PV) | -- | [ ] 📎 DISABLED | TFS-STD-01..TFS-STD-03 | -- |

---

## Phase 2: Configuration

### 2.1 KYC Stock Import & Scanning

**Chantier: KYC-STOCK** — Import du stock et balayage

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 60 | KYC-STOCK-01 | Livraison du stock client | IE | [ ] | -- | -- |
| 61 | KYC-STOCK-02 | Elaboration et test interne du job d'import des clients | IE | [ ] | KYC-STOCK-01 | -- |
| 62 | KYC-STOCK-03 | Fiabilisation des données du stock client | IE | [ ] | KYC-STOCK-02 | -- |
| 63 | KYC-STOCK-04 | Import du stock client | IE | [ ] | KYC-STOCK-03 | -- |
| 64 | KYC-STOCK-05 | Balayage de screening du stock clients | IE | [ ] | KYC-STOCK-04 | -- |
| 65 | KYC-STOCK-06 | Analyse d'impact du balayage de screening du stock clients | SA | [ ] | KYC-STOCK-05 | -- |
| 66 | KYC-STOCK-07 | Balayage de calcul du risque du stock clients | IE | [ ] | KYC-STOCK-06 | -- |
| 67 | KYC-STOCK-08 | Elaboration et livraison du compte rendu des balayages exécutés | FC | [ ] | KYC-STOCK-07 | -- |

### 2.2 KYC Configuration

**Chantier: KYC-CONFIG** — Construction de la cible

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 68 | KYC-CONFIG-01 | Configuration  listes de surveillance | FC | [ ] | -- | -- |
| 69 | KYC-CONFIG-02 | Configuration  matrice des risques | SA | [ ] | KYC-CONFIG-01 | -- |
| 70 | KYC-CONFIG-03 | Configuration  workflow décisionnel d'EER | SA | [ ] | KYC-CONFIG-02 | -- |
| 71 | KYC-CONFIG-04 | Configuration  workflow d'initiation | SA | [ ] | KYC-CONFIG-03 | -- |
| 72 | KYC-CONFIG-05 | Configuration  workflow de recertification | SA | [ ] | KYC-CONFIG-04 | -- |
| 73 | KYC-CONFIG-06 | Configuration  fiches clients | FC | [ ] | KYC-CONFIG-05 | -- |
| 74 | KYC-CONFIG-07 | Configuration  reportings | FC | [ ] | KYC-CONFIG-06 | -- |
| 75 | KYC-CONFIG-08 | Configuration  balayages | SA | [ ] | KYC-CONFIG-07 | -- |
| 76 | KYC-CONFIG-09 | Configuration  habilitations | SA | [ ] | KYC-CONFIG-08 | -- |
| 77 | KYC-CONFIG-09B | Configuration des vues de gestion des dossiers (case management) | FC | [ ] | KYC-CONFIG-09 | -- |
| 78 | KYC-CONFIG-09C | Configuration des exigences documentaires | FC | [ ] | KYC-CONFIG-09B | -- |
| 79 | KYC-CONFIG-10 | Implementation du mécanisme d'intégration KYC | IE | [ ] | KYC-CONFIG-09C | -- |
| 80 | KYC-CONFIG-11 | Elaboration et livraison des scénarios de tests d'intégration KYC | FC, IE | [ ] | KYC-CONFIG-10 | -- |
| 81 | KYC-CONFIG-12 | Tests d'intégration KYC | FC, IE | [ ] | KYC-CONFIG-11 | -- |
| 82 | KYC-CONFIG-13 | 🔒 GATE: Revue qualité technique de l'intégration et de la configuration | SA, PM | [ ] | KYC-CONFIG-01..KYC-CONFIG-12 | -- |

### 2.3 AML Stock Import & Fine-tuning

**Chantier: AML-STOCK** — Import du stock et fine-tuning

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 83 | AML-STOCK-01 | Livraison du stock des transactions et contrats | IE | [ ] | -- | -- |
| 84 | AML-STOCK-02 | Elaboration et test interne du job d'import AML | IE | [ ] | AML-STOCK-01 | -- |
| 85 | AML-STOCK-03 | Fiabilisation des données du stock AML | IE | [ ] | AML-STOCK-02 | -- |
| 86 | AML-STOCK-04 | Import du stock AML | IE | [ ] | AML-STOCK-03 | -- |
| 87 | AML-STOCK-05 | Balayages du stock AML | IE, SA | [ ] | AML-STOCK-04 | -- |
| 88 | AML-STOCK-06 | Analyse d'impact du balayage AML sur un échantillon du stock | SA | [ ] | AML-STOCK-05 | -- |
| 89 | AML-STOCK-07 | Elaboration et livraison du compte rendu de l'analyse d'impact | FC | [ ] | AML-STOCK-06 | -- |
| 90 | AML-STOCK-08 | Fine-tuning des seuils des indicateurs | SA | [ ] | AML-STOCK-07 | -- |

### 2.4 AML Configuration

**Chantier: AML-CONFIG** — Construction de la cible AML

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 91 | AML-CONFIG-01 | Configuration du workflow de traitement des alertes | SA | [ ] | -- | -- |
| 92 | AML-CONFIG-02 | Configuration des segments AML | SA | [ ] | AML-CONFIG-01 | -- |
| 93 | AML-CONFIG-03 | Configuration des indicateurs | SA | [ ] | AML-CONFIG-02 | -- |
| 94 | AML-CONFIG-03B | Configuration des formulaires d'investigation des alertes | FC | [ ] | AML-CONFIG-03 | -- |
| 95 | AML-CONFIG-03C | Configuration de la gestion des dossiers AML (case management) | FC | [ ] | AML-CONFIG-03B | -- |
| 96 | AML-CONFIG-04 | Configuration des reportings | FC | [ ] | AML-CONFIG-03C | -- |
| 97 | AML-CONFIG-05 | Configuration des habilitations | SA | [ ] | AML-CONFIG-04 | -- |
| 98 | AML-CONFIG-06 | Revue Technique de la configuration | SA, PM | [ ] | AML-CONFIG-05 | -- |

### 2.5 TFS Configuration 📎 DISABLED

**Chantier: TFS-CONFIG** — Construction de la cible TFS

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 99 | TFS-CONFIG-01 | Implementation du mécanisme d'intégration TFS | -- | [ ] 📎 DISABLED | -- | -- |
| 100 | TFS-CONFIG-02 | Configuration du workflow de traitement des alertes | -- | [ ] 📎 DISABLED | TFS-CONFIG-01 | -- |
| 101 | TFS-CONFIG-03 | Configuration des listes de surveillance et seuils TFS | -- | [ ] 📎 DISABLED | TFS-CONFIG-02 | -- |
| 102 | TFS-CONFIG-04 | Configuration des indicateurs | -- | [ ] 📎 DISABLED | TFS-CONFIG-03 | -- |
| 103 | TFS-CONFIG-05 | Configuration des reportings | -- | [ ] 📎 DISABLED | TFS-CONFIG-04 | -- |
| 104 | TFS-CONFIG-06 | Configuration des habilitations | -- | [ ] 📎 DISABLED | TFS-CONFIG-05 | -- |
| 105 | TFS-CONFIG-07 | 🔒 GATE: Revue qualité technique de la configuration et de l'intégration | -- | [ ] 📎 DISABLED | TFS-CONFIG-01..TFS-CONFIG-06 | -- |

### 2.6 Phase 2 Completion

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 106 | XMOD-CONFIG-01 | 🔒 GATE: Revue de configuration complète (tous modules) | SA, PM | [ ] | KYC-CONFIG-13, AML-CONFIG-06 | -- |

---

## Phase 3: Integration Testing & UAT

### 3.1 KYC Validation & Recette

**Chantier: KYC-RECETTE** — Validation & Recette

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 107 | KYC-RECETTE-01 | Elaboration du cahier de recette KYC | FC | [ ] | -- | -- |
| 108 | KYC-RECETTE-02 | 🔒 GATE: Revue qualité interne du CDR (Go pour validation) | QA | [ ] | KYC-RECETTE-01 | -- |
| 109 | KYC-RECETTE-03 | Test et validation internes KYC | FC, IE | [ ] | KYC-RECETTE-02 | -- |
| 110 | KYC-RECETTE-04 | Traitement des retours internes KYC | FC | [ ] | KYC-RECETTE-03 | -- |
| 111 | KYC-RECETTE-05 | 🔒 GATE: Revue qualité interne (GO pour Recette) | QA | [ ] | KYC-RECETTE-01..KYC-RECETTE-04 | -- |
| 112 | KYC-RECETTE-06 | Recette client | FC, PM | [ ] | KYC-RECETTE-05 | -- |
| 113 | KYC-RECETTE-07 | Traitement des retours client | FC | [ ] | KYC-RECETTE-06 | -- |
| 114 | KYC-RECETTE-08 | 🔒 GATE: Validation des retours client et levée des réserves KYC (Signature du PV) | PM | [ ] | KYC-RECETTE-01..KYC-RECETTE-07 | -- |
| 115 | KYC-RECETTE-09 | 🔒 GATE: Revue qualité interne  (GO pour Production) | QA | [ ] | KYC-RECETTE-01..KYC-RECETTE-08 | -- |

### 3.2 AML Validation & Recette

**Chantier: AML-RECETTE** — Validation & Recette

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 116 | AML-RECETTE-01 | Elaboration du cahier de recette CDR | FC | [ ] | -- | -- |
| 117 | AML-RECETTE-02 | 🔒 GATE: Revue qualité interne du CDR (Go pour validation) | QA | [ ] | AML-RECETTE-01 | -- |
| 118 | AML-RECETTE-03 | Test et validation internes | SA, IE | [ ] | AML-RECETTE-02 | -- |
| 119 | AML-RECETTE-04 | Traitement des retours internes | SA | [ ] | AML-RECETTE-03 | -- |
| 120 | AML-RECETTE-05 | 🔒 GATE: Revue qualité interne (GO pour Recette) | QA | [ ] | AML-RECETTE-01..AML-RECETTE-04 | -- |
| 121 | AML-RECETTE-06 | Recette client | FC, PM | [ ] | AML-RECETTE-05 | -- |
| 122 | AML-RECETTE-07 | Traitement des retours client | SA | [ ] | AML-RECETTE-06 | -- |
| 123 | AML-RECETTE-08 | 🔒 GATE: Validation des retours client et levée des réserves AML (Signature du PV) | PM | [ ] | AML-RECETTE-01..AML-RECETTE-07 | -- |
| 124 | AML-RECETTE-09 | 🔒 GATE: Revue qualité interne  (GO pour Production) | QA | [ ] | AML-RECETTE-01..AML-RECETTE-08 | -- |

### 3.3 TFS Validation & Recette 📎 DISABLED

**Chantier: TFS-RECETTE** — Validation & Recette

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 125 | TFS-RECETTE-01 | Test d'intégration TFS | -- | [ ] 📎 DISABLED | -- | -- |
| 126 | TFS-RECETTE-02 | Elaboration du cahier de recette TFS | -- | [ ] 📎 DISABLED | TFS-RECETTE-01 | -- |
| 127 | TFS-RECETTE-03 | 🔒 GATE: Revue qualité interne du CDR (Go pour validation) | -- | [ ] 📎 DISABLED | TFS-RECETTE-01..TFS-RECETTE-02 | -- |
| 128 | TFS-RECETTE-04 | Test internes TFS | -- | [ ] 📎 DISABLED | TFS-RECETTE-03 | -- |
| 129 | TFS-RECETTE-05 | Traitement des retours internes et validation interne TFS | -- | [ ] 📎 DISABLED | TFS-RECETTE-04 | -- |
| 130 | TFS-RECETTE-06 | 🔒 GATE: Revue qualité interne (GO pour Recette) | -- | [ ] 📎 DISABLED | TFS-RECETTE-01..TFS-RECETTE-05 | -- |
| 131 | TFS-RECETTE-07 | Recette client | -- | [ ] 📎 DISABLED | TFS-RECETTE-06 | -- |
| 132 | TFS-RECETTE-08 | 🔒 GATE: Traitement des retours client et levée des réserves TFS (Signature du PV) | -- | [ ] 📎 DISABLED | TFS-RECETTE-01..TFS-RECETTE-07 | -- |
| 133 | TFS-RECETTE-09 | 🔒 GATE: Revue qualité interne  (GO pour Production) | -- | [ ] 📎 DISABLED | TFS-RECETTE-01..TFS-RECETTE-08 | -- |

---

## Phase 4: Training

### 4.1 KYC Training

**Chantier: KYC-FORMATIONS** — Formations

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 134 | KYC-FORMATIONS-01 | Elaboration du support de formation pré-recette KYC | FC | [ ] | -- | -- |
| 135 | KYC-FORMATIONS-02 | Formation pré-recette | FC | [ ] | KYC-FORMATIONS-01 | -- |
| 136 | KYC-FORMATIONS-03 | Elaboration du support de formation des key-users KYC | FC | [ ] | KYC-FORMATIONS-02 | -- |
| 137 | KYC-FORMATIONS-04 | Formation KYC des key users | FC | [ ] | KYC-FORMATIONS-03 | -- |
| 138 | KYC-FORMATIONS-05 | Elaboration du support de formation des end-users KYC | FC | [ ] | KYC-FORMATIONS-04 | -- |
| 139 | KYC-FORMATIONS-06 | Formation KYC des end users | FC | [ ] | KYC-FORMATIONS-05 | -- |
| 140 | KYC-FORMATIONS-07 | Elaboration du support de formation d'administration KYC | FC | [ ] | KYC-FORMATIONS-06 | -- |
| 141 | KYC-FORMATIONS-08 | Formation d'administration KYC | FC | [ ] | KYC-FORMATIONS-07 | -- |
| 142 | KYC-FORMATIONS-09 | 🔒 GATE: Revue qualité interne des supports de formation | QA | [ ] | KYC-FORMATIONS-01..KYC-FORMATIONS-08 | -- |

### 4.2 AML Training

**Chantier: AML-FORMATIONS** — Formations

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 143 | AML-FORMATIONS-01 | Elaboration du support de formation pré-recette AML | FC | [ ] | -- | -- |
| 144 | AML-FORMATIONS-02 | Formation pré-recette | FC | [ ] | AML-FORMATIONS-01 | -- |
| 145 | AML-FORMATIONS-03 | Elaboration du support de formation des end-users AML | FC | [ ] | AML-FORMATIONS-02 | -- |
| 146 | AML-FORMATIONS-04 | Formation AML des end users | FC | [ ] | AML-FORMATIONS-03 | -- |
| 147 | AML-FORMATIONS-05 | Elaboration du support de formation d'administration AML | FC | [ ] | AML-FORMATIONS-04 | -- |
| 148 | AML-FORMATIONS-06 | Formation d'administration AML | FC | [ ] | AML-FORMATIONS-05 | -- |
| 149 | AML-FORMATIONS-07 | 🔒 GATE: Revue qualité interne des supports de formation | QA | [ ] | AML-FORMATIONS-01..AML-FORMATIONS-06 | -- |

### 4.3 TFS Training 📎 DISABLED

**Chantier: TFS-FORMATIONS** — Formations

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 150 | TFS-FORMATIONS-01 | Elaboration du support de formation pré-recette TFS | -- | [ ] 📎 DISABLED | -- | -- |
| 151 | TFS-FORMATIONS-02 | Formation pré-recette | -- | [ ] 📎 DISABLED | TFS-FORMATIONS-01 | -- |
| 152 | TFS-FORMATIONS-03 | Elaboration du support de formation des end-users TFS | -- | [ ] 📎 DISABLED | TFS-FORMATIONS-02 | -- |
| 153 | TFS-FORMATIONS-04 | Formation TFS des end users | -- | [ ] 📎 DISABLED | TFS-FORMATIONS-03 | -- |
| 154 | TFS-FORMATIONS-05 | Elaboration du support de formation d'administration TFS | -- | [ ] 📎 DISABLED | TFS-FORMATIONS-04 | -- |
| 155 | TFS-FORMATIONS-06 | Formation d'administration TFS | -- | [ ] 📎 DISABLED | TFS-FORMATIONS-05 | -- |
| 156 | TFS-FORMATIONS-07 | 🔒 GATE: Revue qualité interne des supports de formation | -- | [ ] 📎 DISABLED | TFS-FORMATIONS-01..TFS-FORMATIONS-06 | -- |

---

## Phase 5: Production Deployment & Go-Live

### 5.1 KYC Production Deployment

**Chantier: KYC-DEPLPROD** — Préparation du passage en production

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 157 | KYC-DEPLPROD-01 | Vérification des prérequis techniques | IE | [ ] | -- | -- |
| 158 | KYC-DEPLPROD-02 | Deploiement de la configuration KYC sur l'environnement de production | IE | [ ] | KYC-DEPLPROD-01 | -- |
| 159 | KYC-DEPLPROD-03 | Sanity check | IE | [ ] | KYC-DEPLPROD-02 | -- |
| 160 | KYC-DEPLPROD-04 | Création des comptes utilisateurs | IE | [ ] | KYC-DEPLPROD-03 | -- |
| 161 | KYC-DEPLPROD-05 | Mise à jours des paramétrages de production (notifs mails, etc) | IE | [ ] | KYC-DEPLPROD-04 | -- |
| 162 | KYC-DEPLPROD-06 | Elaboration et exécution des scripts de clean-up | IE | [ ] | KYC-DEPLPROD-05 | -- |

### 5.2 KYC Go-Live

**Chantier: KYC-GOLIVE** — Go Live & assistance post Go Live

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 163 | KYC-GOLIVE-01 | Validation de la date du Go Live | PM | [ ] | -- | -- |
| 164 | KYC-GOLIVE-02 | Livraison du stock client (Delta) | IE | [ ] | KYC-GOLIVE-01 | -- |
| 165 | KYC-GOLIVE-03 | Import du stock client (Delta) | IE | [ ] | KYC-GOLIVE-02 | -- |
| 166 | KYC-GOLIVE-04 | Balayage de screening du Delta stock client | IE | [ ] | KYC-GOLIVE-03 | -- |
| 167 | KYC-GOLIVE-05 | Balayage de calcul de risque du Delta stock client | IE | [ ] | KYC-GOLIVE-04 | -- |
| 168 | KYC-GOLIVE-06 | 🔒 GATE: Validation KYC Go Live (Signature du PV) | PM | [ ] | KYC-GOLIVE-01..KYC-GOLIVE-05 | -- |
| 169 | KYC-GOLIVE-07 | Assistance post Go Live KYC | FC, IE | [ ] | KYC-GOLIVE-06 | -- |

### 5.3 AML Production Deployment

**Chantier: AML-DEPLPROD** — Préparation du passage en production

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 170 | AML-DEPLPROD-01 | Vérification des prérequis techniques | IE | [ ] | -- | -- |
| 171 | AML-DEPLPROD-02 | Deploiement de la configuration AML sur l'environnement de production | IE | [ ] | AML-DEPLPROD-01 | -- |
| 172 | AML-DEPLPROD-03 | Sanity check | IE | [ ] | AML-DEPLPROD-02 | -- |
| 173 | AML-DEPLPROD-04 | Création des comptes utilisateurs | IE | [ ] | AML-DEPLPROD-03 | -- |
| 174 | AML-DEPLPROD-05 | Mise à jour des paramétrages de production (notifs mails, etc) | IE | [ ] | AML-DEPLPROD-04 | -- |
| 175 | AML-DEPLPROD-06 | Elaboration et exécution des scripts de clean-up | IE | [ ] | AML-DEPLPROD-05 | -- |

### 5.4 AML Go-Live

**Chantier: AML-GOLIVE** — Go Live & assistance post Go Live

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 176 | AML-GOLIVE-01 | Validation de la date du Go Live | PM | [ ] | -- | -- |
| 177 | AML-GOLIVE-02 | Livraison du stock AML (Delta) | IE | [ ] | AML-GOLIVE-01 | -- |
| 178 | AML-GOLIVE-03 | Import du stock AML (Delta) | IE | [ ] | AML-GOLIVE-02 | -- |
| 179 | AML-GOLIVE-04 | Balayage de segmentation des clients | IE, SA | [ ] | AML-GOLIVE-03 | -- |
| 180 | AML-GOLIVE-05 | 🔒 GATE: Validation AML Go Live (Signature du PV) | PM | [ ] | AML-GOLIVE-01..AML-GOLIVE-04 | -- |
| 181 | AML-GOLIVE-06 | Assistance post Go Live AML | FC, IE | [ ] | AML-GOLIVE-05 | -- |

### 5.5 TFS Production Deployment 📎 DISABLED

**Chantier: TFS-DEPLPROD** — Préparation du passage en production

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 182 | TFS-DEPLPROD-01 | Vérification des prérequis techniques | -- | [ ] 📎 DISABLED | -- | -- |
| 183 | TFS-DEPLPROD-02 | Deploiement de la configuration TFS sur l'environnement de production | -- | [ ] 📎 DISABLED | TFS-DEPLPROD-01 | -- |
| 184 | TFS-DEPLPROD-03 | Sanity check | -- | [ ] 📎 DISABLED | TFS-DEPLPROD-02 | -- |
| 185 | TFS-DEPLPROD-04 | Création des comptes utilisateurs | -- | [ ] 📎 DISABLED | TFS-DEPLPROD-03 | -- |
| 186 | TFS-DEPLPROD-05 | Mise à jour des paramétrages de production (notifs mails, etc) | -- | [ ] 📎 DISABLED | TFS-DEPLPROD-04 | -- |
| 187 | TFS-DEPLPROD-06 | Elaboration et exécution des scripts de clean-up | -- | [ ] 📎 DISABLED | TFS-DEPLPROD-05 | -- |

### 5.6 TFS Go-Live 📎 DISABLED

**Chantier: TFS-GOLIVE** — Go Live & assistance post Go Live

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 188 | TFS-GOLIVE-01 | Validation de la date du Go Live | -- | [ ] 📎 DISABLED | -- | -- |
| 189 | TFS-GOLIVE-02 | 🔒 GATE: Validation TFS Go Live (Signature du PV) | -- | [ ] 📎 DISABLED | TFS-GOLIVE-01 | -- |
| 190 | TFS-GOLIVE-03 | Assistance post Go Live TFS | -- | [ ] 📎 DISABLED | TFS-GOLIVE-02 | -- |

---

## Phase 6: Post Go-Live & Handover

### 6.1 KYC Handover

**Chantier: KYC-HANDOVER** — Handover au support

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 191 | KYC-HANDOVER-01 | Elaboration du dossier de handover Qualité Delivery | FC | [ ] | -- | -- |
| 192 | KYC-HANDOVER-02 | Traitement des retours Qualité Delivery | FC | [ ] | KYC-HANDOVER-01 | -- |
| 193 | KYC-HANDOVER-03 | Elaboration du dossier de handover Support | SA, IE | [ ] | KYC-HANDOVER-02 | -- |
| 194 | KYC-HANDOVER-04 | Traitement des retours Support | SA, IE | [ ] | KYC-HANDOVER-03 | -- |
| 195 | KYC-HANDOVER-05 | Réunion de passation Support | SA, IE | [ ] | KYC-HANDOVER-04 | -- |

### 6.2 AML Handover

**Chantier: AML-HANDOVER** — Handover au support

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 196 | AML-HANDOVER-01 | Elaboration du dossier de handover Qualité Delivery | FC | [ ] | -- | -- |
| 197 | AML-HANDOVER-02 | Traitement des retours Qualité Delivery | FC | [ ] | AML-HANDOVER-01 | -- |
| 198 | AML-HANDOVER-03 | Elaboration du dossier de handover Support | SA, IE | [ ] | AML-HANDOVER-02 | -- |
| 199 | AML-HANDOVER-04 | Traitement des retours Support | SA, IE | [ ] | AML-HANDOVER-03 | -- |
| 200 | AML-HANDOVER-05 | Réunion de passation Support | SA, IE | [ ] | AML-HANDOVER-04 | -- |

### 6.3 TFS Handover 📎 DISABLED

**Chantier: TFS-HANDOVER** — Handover au support

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 201 | TFS-HANDOVER-01 | Elaboration du dossier de handover Qualité Delivery | -- | [ ] 📎 DISABLED | -- | -- |
| 202 | TFS-HANDOVER-02 | Traitement des retours Qualité Delivery | -- | [ ] 📎 DISABLED | TFS-HANDOVER-01 | -- |
| 203 | TFS-HANDOVER-03 | Elaboration du dossier de handover Support | -- | [ ] 📎 DISABLED | TFS-HANDOVER-02 | -- |
| 204 | TFS-HANDOVER-04 | Traitement des retours Support | -- | [ ] 📎 DISABLED | TFS-HANDOVER-03 | -- |
| 205 | TFS-HANDOVER-05 | Réunion de passation Support | -- | [ ] 📎 DISABLED | TFS-HANDOVER-04 | -- |

### 6.4 Project Closure

**Chantier: PM-CLOTURE** — Clôture de projet

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 206 | PM-CLOTURE-01 | Elaboration du rapport de clôture | PM | [ ] | -- | -- |
| 207 | PM-CLOTURE-02 | Réunion de clôture | PM | [ ] | PM-CLOTURE-01 | -- |

---

## Ongoing: Project Monitoring

**Chantier: PM-SUIVI** — Suivi de projet

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 208 | PM-SUIVI-01 | Réunions de cadrage | PM | [ ] | -- | -- |
| 209 | PM-SUIVI-02 | Réunions de comité de projet | PM | [ ] | PM-SUIVI-01 | -- |
| 210 | PM-SUIVI-03 | Réunions de comité de pilotage | PM | [ ] | PM-SUIVI-02 | -- |
| 211 | PM-SUIVI-04 | Elaboration de supports et comptes rendus de réunions | PM | [ ] | PM-SUIVI-03 | -- |
| 212 | PM-SUIVI-05 | Elaboration des PSR | PM | [ ] | PM-SUIVI-04 | -- |
| 213 | PM-SUIVI-06 | Mises à jour du planning projet | PM | [ ] | PM-SUIVI-05 | -- |
| 214 | PM-SUIVI-07 | Validation des timesheets | PM | [ ] | PM-SUIVI-06 | -- |
| 215 | PM-SUIVI-08 | Réunion et revue interne | PM | [ ] | PM-SUIVI-07 | -- |

---

## Progress Summary

<!-- Claude Code updates this section automatically -->

> **Progress** = completed / total tasks (hard completion; in-progress tasks are not counted toward the percentage). TFS (disabled) tasks are included in totals as not-started.

> Totals below are **in-scope only** — the 49 TFS tasks are excluded (TFS module DISABLED in PROJECT.yaml). Full WBS incl. TFS = 215 tasks.

| Phase | Total Tasks | Completed | In Progress | Blocked | Progress |
|-------|-------------|-----------|-------------|---------|----------|
| Phase 1: Project Kickoff & Requirements | 47 | 36 | 7 | 0 | 77% |
| Phase 2: Configuration | 40 | 16 | 0 | 0 | 40% |
| Phase 3: Integration Testing & UAT | 18 | 7 | 0 | 0 | 39% |
| Phase 4: Training | 16 | 0 | 0 | 0 | 0% |
| Phase 5: Production Deployment & Go-Live | 25 | 0 | 0 | 0 | 0% |
| Phase 6: Post Go-Live & Handover | 12 | 0 | 0 | 0 | 0% |
| Ongoing: Project Monitoring | 8 | 0 | 0 | 0 | 0% |
| **TOTAL (in scope)** | **166** | **59** | **7** | **0** | **36%** |
| _TFS (out of scope, disabled)_ | _49_ | _0_ | _0_ | _0_ | _n/a_ |

**Last updated:** --
**Updated by:** --

---

## Completion Log

_Cleared for handover. Rows are added as tasks complete._


<!-- Claude Code appends entries here when tasks are marked done -->

