# Task-to-Ecosystem Map

> Maps every task in `TODO.md` to its skill, knowledge, plugin, template,
> validator, script, and MCP tools. Organized by phase and section, matching the TODO.md structure.
> Used to configure `/start-task` context and to link tasks to the right tools.

---

## Phase 1: Project Kickoff & Requirements

### 1.1 Project Management -- Kickoff (PM-START)

| Code | Task | Skill | Knowledge | Plugin | Script | MCP |
|------|------|-------|-----------|--------|--------|-----|
| PM-START-01 | Handover Sales | `project-management` | -- | -- | -- | -- |
| PM-START-02 | Etude du perimetre projet | `project-management` | -- | -- | `init-project.sh` | -- |
| PM-START-03 | Constitution de l'equipe projet | `project-management` | -- | -- | `generate-project-yaml.py` | -- |
| PM-START-04B | Documentation exigences reglementaires (added from old 1.4) | `project-management` | -- | -- | -- | -- |
| PM-START-04 | Elaboration et livraison de la liste des pre-requis | `project-management` | `kyc-reference/specs/`, `tm-reference/` | `reis-config` (sfd_read.py) | `sfd_read.py` | -- |
| PM-START-05 | GATE: Revue qualite interne des prerequis | `project-management` | -- | `reis-quality-checks` | `check-quality-gates.py` | -- |
| PM-START-06 | Livraison des pre-requis | `project-management` | -- | -- | -- | -- |
| PM-START-07 | Elaboration et validation du planning | `project-management` | -- | -- | -- | -- |
| PM-START-08 | Elaboration du support de kick-off | `project-management` | -- | -- | -- | -- |
| PM-START-09 | GATE: Revue qualite interne du kick-off | `project-management` | -- | -- | `check-quality-gates.py` | -- |
| PM-START-10 | Reunions de cadrage, kick-off | `project-management` | -- | -- | -- | -- |

### 1.2 Environment Setup (SETUP-INSTALL)

| Code | Task | Skill | Knowledge | Plugin | Script | Template | Validator | MCP |
|------|------|-------|-----------|--------|--------|----------|-----------|-----|
| SETUP-INSTALL-01 | Livraison env recette | -- | `db-reference/database-schema.md` | -- | `verify-setup.sh` | -- | -- | -- |
| SETUP-INSTALL-02 | Livraison env production | -- | `db-reference/database-schema.md` | -- | `verify-setup.sh` | -- | -- | -- |
| SETUP-INSTALL-03 | Installation Reis recette | -- | `db-reference/` | -- | `verify-setup.sh` | -- | -- | `delivery-db` (schema check) |
| SETUP-INSTALL-04 | Installation Reis production | -- | `db-reference/` | -- | `verify-setup.sh` | -- | -- | `delivery-db` (schema check) |
| SETUP-INSTALL-05 | Deploiement watchlists recette | `ts-screening` | `ts-reference/` | -- | `seed-data/load-seed.sh` | -- | -- | `delivery-db` (inject) |
| SETUP-INSTALL-06 | Deploiement watchlists production | `ts-screening` | `ts-reference/` | -- | `seed-data/load-seed.sh` | -- | -- | `delivery-db` (inject) |
| SETUP-INSTALL-07 | GATE: Revue qualite technique | `browser-testing` | -- | `browser-testing` (playwright) | `check-quality-gates.py` | -- | -- | `playwright` (smoke test) |

### 1.3 KYC Functional Specifications (KYC-SFD)

| Code | Task | Skill | Knowledge | Plugin | Template | Validator | MCP |
|------|------|-------|-----------|--------|----------|-----------|-----|
| KYC-SFD-01 | Definition listes de surveillance | `project-management` | `kyc-reference/specs/` | -- | -- | -- | -- |
| KYC-SFD-02 | Definition workflow EER | `project-management` | `kyc-reference/workflows/wf-eer*` | -- | -- | -- | -- |
| KYC-SFD-03 | Definition workflow initiation | `project-management` | `kyc-reference/workflows/wf-init*` | -- | -- | -- | -- |
| KYC-SFD-04 | Definition workflow recertification | `project-management` | `kyc-reference/workflows/wf-recertification*` | -- | -- | -- | -- |
| KYC-SFD-05 | Definition matrice des risques | `project-management` | `kyc-reference/business-rules/` | -- | -- | -- | -- |
| KYC-SFD-06 | Definition fiches clients | `formio-config` | `kyc-reference/forms/` | -- | -- | -- | -- |
| KYC-SFD-07 | Definition reportings | `jasper-reports` | `kyc-reference/reports/specs/` | -- | -- | -- | -- |
| KYC-SFD-08 | Definition balayages | `project-management` | `kyc-reference/` | -- | -- | -- | -- |
| KYC-SFD-09 | Definition habilitations | `project-management` | `db-reference/` | -- | -- | -- | -- |
| KYC-SFD-10 | Elaboration et livraison SFD | `project-management` | -- | `reis-config` (sfd_read.py) | -- | -- | -- |
| KYC-SFD-11 | GATE: Revue qualite interne SFD | `project-management` | -- | `reis-quality-checks/kyc-spec-checker` | -- | -- | -- |
| KYC-SFD-12 | GATE: Validation SFD KYC (PV) | `project-management` | -- | -- | -- | -- | -- |

### 1.4 KYC Technical Specifications (KYC-STD)

| Code | Task | Skill | Knowledge | Plugin | Validator | MCP |
|------|------|-------|-----------|--------|-----------|-----|
| KYC-STD-01 | Definition mecanisme integration KYC | `data-mapping` | `kyc-reference/integration/`, `db-reference/` | -- | -- | `delivery-db` (schema) |
| KYC-STD-02 | Definition Datamapping KYC et import stock | `data-mapping` | `db-reference/database-schema.md`, `kyc-reference/integration/` | -- | -- | `delivery-db` (schema) |
| KYC-STD-03 | Elaboration et livraison STD KYC | `project-management` | -- | -- | -- | -- |
| KYC-STD-04 | GATE: Revue qualite interne STD | `project-management` | -- | -- | -- | -- |
| KYC-STD-05 | GATE: Validation STD KYC (PV) | `project-management` | -- | -- | -- | -- |

### 1.5 AML Functional Specifications (AML-SFD)

| Code | Task | Skill | Knowledge | Plugin | MCP |
|------|------|-------|-----------|--------|-----|
| AML-SFD-01 | Definition workflow alertes | `project-management` | `tm-reference/workflows/` | -- | -- |
| AML-SFD-02 | Definition segments AML | `tm-scenarios` | `tm-reference/scenarios/`, `tm-reference/thresholds/` | -- | `reis-aml` (list_customer_categories) |
| AML-SFD-03 | Definition indicateurs | `tm-scenarios` | `tm-reference/scenarios/lot1_cash/`, `lot2_transactions/` | -- | `reis-aml` (list_rules_by_type) |
| AML-SFD-04 | Definition reportings | `jasper-reports` | `tm-reference/reports/specs/` | -- | -- |
| AML-SFD-05 | Definition habilitations | `project-management` | `db-reference/` | -- | -- |
| AML-SFD-06 | Elaboration et livraison SFD AML | `project-management` | -- | `reis-config` (sfd_read.py) | -- |
| AML-SFD-07 | GATE: Revue qualite interne SFD | `project-management` | -- | `reis-quality-checks/aml-spec-checker` | -- |
| AML-SFD-08 | GATE: Validation SFD AML (PV) | `project-management` | -- | -- | -- |

### 1.6 AML Technical Specifications (AML-STD)

| Code | Task | Skill | Knowledge | Plugin | MCP |
|------|------|-------|-----------|--------|-----|
| AML-STD-01 | Definition mecanisme integration et Datamapping AML | `data-mapping` | `tm-reference/schemas/`, `tm-reference/integration/`, `db-reference/` | -- | `delivery-db` (schema) |
| AML-STD-02 | Elaboration STD AML | `project-management` | -- | -- | -- |
| AML-STD-03 | GATE: Revue qualite interne STD | `project-management` | -- | -- | -- |
| AML-STD-04 | GATE: Validation STD AML (PV) | `project-management` | -- | -- | -- |

### 1.7 TFS Functional Specifications (TFS-SFD) DISABLED

| Code | Task | Skill | Knowledge |
|------|------|-------|-----------|
| TFS-SFD-01 | Definition workflow alertes | `project-management` | `ts-reference/workflows/` |
| TFS-SFD-02 | Definition listes surveillance et seuils | `ts-screening` | `ts-reference/indicators/` |
| TFS-SFD-03 | Definition indicateurs TFS | `ts-screening` | `ts-reference/indicators/` |
| TFS-SFD-04 | Definition reportings TFS | `jasper-reports` | `ts-reference/reports/` |
| TFS-SFD-05 | Definition habilitations TFS | `project-management` | `db-reference/` |
| TFS-SFD-06 | Elaboration et livraison SFD TFS | `project-management` | -- |
| TFS-SFD-07 | GATE: Revue qualite interne SFD | `project-management` | -- |
| TFS-SFD-08 | GATE: Validation SFD TFS (PV) | `project-management` | -- |

### 1.8 TFS Technical Specifications (TFS-STD) DISABLED

| Code | Task | Skill | Knowledge |
|------|------|-------|-----------|
| TFS-STD-01 | Definition mecanisme integration TFS | `data-mapping` | `ts-reference/integration/`, `db-reference/` |
| TFS-STD-02 | Elaboration STD TFS | `project-management` | -- |
| TFS-STD-03 | GATE: Revue qualite interne STD | `project-management` | -- |
| TFS-STD-04 | GATE: Validation STD TFS (PV) | `project-management` | -- |

---

## Phase 2: Configuration

### 2.1 KYC Stock Import & Scanning (KYC-STOCK)

| Code | Task | Skill | Knowledge | Plugin | Template | Validator | MCP |
|------|------|-------|-----------|--------|----------|-----------|-----|
| KYC-STOCK-01 | Livraison stock client | `data-mapping` | `db-reference/` | -- | -- | -- | -- |
| KYC-STOCK-02 | Elaboration et test job import | `data-mapping` | `kyc-reference/integration/`, `db-reference/` | -- | `mappings/customer.mapping.yaml` | `validate-mapping.sh` | `delivery-db` (inject) |
| KYC-STOCK-03 | Fiabilisation donnees stock | `data-mapping` | `db-reference/` | `reis-quality-checks/stock-check` | -- | -- | `delivery-db` (run_quality_check) |
| KYC-STOCK-04 | Import stock client | `data-mapping` | -- | `--` | -- | -- | `delivery-db` (inject_config) |
| KYC-STOCK-05 | Balayage screening stock | `ts-screening` | `ts-reference/` | -- | -- | -- | `delivery-db` |
| KYC-STOCK-06 | Analyse impact balayage screening | `project-management` | -- | -- | -- | -- | `delivery-db` (query) |
| KYC-STOCK-07 | Balayage calcul risque stock | `dsl-rules` | `kyc-reference/business-rules/` | -- | -- | -- | `delivery-db` |
| KYC-STOCK-08 | Compte rendu balayages | `project-management` | -- | -- | -- | -- | -- |

### 2.2 KYC Configuration (KYC-CONFIG)

| Code | Task | Skill | Knowledge | Plugin | Template | Validator | MCP |
|------|------|-------|-----------|--------|----------|-----------|-----|
| KYC-CONFIG-01 | Config listes surveillance | `formio-config` | `kyc-reference/` | `reis-config/lov-agent` | -- | `validate-yaml.sh` | `delivery-db` (inject) |
| KYC-CONFIG-02 | Config matrice risques | `dsl-rules` | `kyc-reference/business-rules/` | `reis-config/risk-agent` | `dsl/kyc-risk-scoring.rule.dsl` | `validate-dsl.sh` | `delivery-db` (inject) |
| KYC-CONFIG-03 | Config workflow EER | `bpmn-workflow` | `kyc-reference/workflows/wf-eer*` | `reis-config/workflows-agent` | `bpmn/kyc-onboarding.bpmn20.xml` | `validate-bpmn.sh` | `delivery-db` (inject) |
| KYC-CONFIG-04 | Config workflow initiation | `bpmn-workflow` | `kyc-reference/workflows/wf-init*` | `reis-config/workflows-agent` | `bpmn/kyc-onboarding.bpmn20.xml` | `validate-bpmn.sh` | `delivery-db` (inject) |
| KYC-CONFIG-05 | Config workflow recertification | `bpmn-workflow` | `kyc-reference/workflows/wf-recertification*` | `reis-config/workflows-agent` | `bpmn/kyc-onboarding.bpmn20.xml` | `validate-bpmn.sh` | `delivery-db` (inject) |
| KYC-CONFIG-06 | Config fiches clients | `formio-config` | `kyc-reference/forms/fiche-pp-*.formio.json`, `fiche-pm-*.formio.json` | `reis-config/forms-agent` | `formio/individual-onboarding.formio.json`, `formio/corporate-onboarding.formio.json` | `validate-formio.sh` | `delivery-db` (inject) |
| KYC-CONFIG-07 | Config reportings | `jasper-reports` | `kyc-reference/reports/catalogue-fr/`, `reports/specs/` | `reis-config/reports-agent` | `jasper/str-sar-template.jrxml` | `validate-jrxml.sh` | `delivery-db` (query, inject) |
| KYC-CONFIG-08 | Config balayages | `dsl-rules` | `kyc-reference/` | -- | -- | `validate-dsl.sh` | `delivery-db` |
| KYC-CONFIG-09 | Config habilitations | `project-management` | `db-reference/` | `reis-config/roles-agent` | -- | `validate-yaml.sh` | `delivery-db` (inject) |
| KYC-CONFIG-09B | Config case management (added from old 2.2.6) | `project-management` | `db-reference/` | -- | -- | `validate-yaml.sh` | `delivery-db` (inject) |
| KYC-CONFIG-09C | Config document requirements (added from old 2.2.7) | `project-management` | `kyc-reference/` | -- | -- | `validate-yaml.sh` | -- |
| KYC-CONFIG-10 | Implementation integration KYC | `data-mapping` | `kyc-reference/integration/`, `db-reference/` | -- | `mappings/customer.mapping.yaml`, `mappings/account.mapping.yaml` | `validate-mapping.sh` | `delivery-db` (inject) |
| KYC-CONFIG-11 | Elaboration scenarios tests integration | `browser-testing` | -- | -- | `uat/kyc-uat-plan.md` | -- | -- |
| KYC-CONFIG-12 | Tests integration KYC | `browser-testing` | -- | `browser-testing` (playwright) | -- | -- | `playwright`, `delivery-db` |
| KYC-CONFIG-13 | GATE: Revue qualite technique | `project-management` | -- | `reis-quality-checks/kyc-referentiels-lov-checker` | -- | all validators | `delivery-db` (run_quality_check) |

### 2.3 AML Stock Import & Fine-tuning (AML-STOCK)

| Code | Task | Skill | Knowledge | Plugin | Template | Validator | MCP |
|------|------|-------|-----------|--------|----------|-----------|-----|
| AML-STOCK-01 | Livraison stock transactions et contrats | `data-mapping` | `tm-reference/schemas/` | -- | -- | -- | -- |
| AML-STOCK-02 | Elaboration et test job import AML | `data-mapping` | `tm-reference/integration/`, `tm-reference/schemas/` | -- | `mappings/transaction.mapping.yaml` | `validate-mapping.sh` | `delivery-db` (inject) |
| AML-STOCK-03 | Fiabilisation donnees stock AML | `data-mapping` | `tm-reference/referentials/` | `reis-quality-checks/stock-check-aml` | -- | -- | `delivery-db` (run_quality_check) |
| AML-STOCK-04 | Import stock AML | `data-mapping` | -- | `--` | -- | -- | `delivery-db` (inject_config) |
| AML-STOCK-05 | Balayages stock AML | `tm-scenarios` | `tm-reference/scenarios/` | -- | -- | -- | `reis-aml` (execute_rule, backtest_rule) |
| AML-STOCK-06 | Analyse impact balayage echantillon | `tm-scenarios` | `tm-reference/thresholds/` | -- | -- | -- | `reis-aml` (backtest_rule, compare_aml_periods) |
| AML-STOCK-07 | Compte rendu analyse impact | `project-management` | -- | -- | -- | -- | -- |
| AML-STOCK-08 | Fine-tuning seuils indicateurs | `tm-scenarios` | `tm-reference/thresholds/THRESHOLDS_DEFAULT.yaml` | -- | -- | `validate-dsl.sh` | `reis-aml` (optimize_thresholds, calculate_transaction_histogram) |

### 2.4 AML Configuration (AML-CONFIG)

| Code | Task | Skill | Knowledge | Plugin | Template | Validator | MCP |
|------|------|-------|-----------|--------|----------|-----------|-----|
| AML-CONFIG-01 | Config workflow alertes | `bpmn-workflow` | `tm-reference/workflows/` | `reis-config/workflows-agent` | `bpmn/alert-investigation.bpmn20.xml` | `validate-bpmn.sh` | `delivery-db` (inject) |
| AML-CONFIG-02 | Config segments AML | `dsl-rules` | `tm-reference/scenarios/` | -- | -- | `validate-dsl.sh` | `reis-aml` (list_customer_categories, analyze_segment_cohesion) |
| AML-CONFIG-03 | Config indicateurs | `tm-scenarios` | `tm-reference/scenarios/lot1_cash/`, `lot2_transactions/`, `thresholds/` | -- | `dsl/base-scenarios.scenario.dsl` | `validate-dsl.sh` | `reis-aml` (execute_rule, backtest_rule, optimize_thresholds) |
| AML-CONFIG-03B | Config alert investigation forms (added from old 2.3.6) | `formio-config` | -- | `reis-config/forms-agent` | `formio/alert-investigation.formio.json` | `validate-formio.sh` | `delivery-db` (inject) |
| AML-CONFIG-03C | Config AML case management (added from old 2.3.7) | `project-management` | `db-reference/` | -- | -- | `validate-yaml.sh` | `delivery-db` (inject) |
| AML-CONFIG-04 | Config reportings | `jasper-reports` | `tm-reference/reports/catalogue-fr/`, `reports/specs/` | `reis-config/reports-agent` | `jasper/str-sar-template.jrxml` | `validate-jrxml.sh` | `delivery-db` (query, inject) |
| AML-CONFIG-05 | Config habilitations | `project-management` | `db-reference/` | `reis-config/roles-agent` | -- | `validate-yaml.sh` | `delivery-db` (inject) |
| AML-CONFIG-06 | GATE: Revue technique configuration | `project-management` | -- | `reis-quality-checks/aml-indicators-config-checker` | -- | all validators | `delivery-db` (run_quality_check) |

### 2.5 TFS Configuration (TFS-CONFIG) DISABLED

| Code | Task | Skill | Knowledge | Template | Validator |
|------|------|-------|-----------|----------|-----------|
| TFS-CONFIG-01 | Implementation integration TFS | `data-mapping` | `ts-reference/integration/`, `db-reference/` | -- | `validate-mapping.sh` |
| TFS-CONFIG-02 | Config workflow alertes | `bpmn-workflow` | `ts-reference/workflows/` | `bpmn/alert-investigation.bpmn20.xml` | `validate-bpmn.sh` |
| TFS-CONFIG-03 | Config listes surveillance et seuils | `ts-screening` | `ts-reference/indicators/` | -- | -- |
| TFS-CONFIG-04 | Config indicateurs | `ts-screening` | `ts-reference/indicators/` | -- | -- |
| TFS-CONFIG-05 | Config reportings | `jasper-reports` | `ts-reference/reports/` | `jasper/str-sar-template.jrxml` | `validate-jrxml.sh` |
| TFS-CONFIG-06 | Config habilitations | `project-management` | `db-reference/` | -- | `validate-yaml.sh` |
| TFS-CONFIG-07 | GATE: Revue qualite technique | `project-management` | -- | -- | all validators |

---

### 2.6 Phase 2 Completion (XMOD-CONFIG)

| Code | Task | Skill | Plugin | MCP |
|------|------|-------|--------|-----|
| XMOD-CONFIG-01 | GATE: Full configuration review (all modules) | `project-management` | `reis-quality-checks/kyc-referentiels-lov-checker` | `delivery-db` (run_quality_check) |

---

## Phase 3: Integration Testing & UAT

### 3.1 KYC Validation & Recette (KYC-RECETTE)

| Code | Task | Skill | Knowledge | Plugin | Template | MCP |
|------|------|-------|-----------|--------|----------|-----|
| KYC-RECETTE-01 | Elaboration CDR KYC | `project-management` | -- | -- | `uat/kyc-uat-plan.md` | -- |
| KYC-RECETTE-02 | GATE: Revue qualite CDR (Go validation) | `project-management` | -- | `reis-quality-checks` | -- | -- |
| KYC-RECETTE-03 | Tests et validation internes KYC | `browser-testing` | -- | `browser-testing` (playwright) | `uat/smoke-test-plan.md` | `playwright`, `delivery-db` |
| KYC-RECETTE-04 | Traitement retours internes KYC | `formio-config`, `bpmn-workflow`, `dsl-rules` | same as KYC-CONFIG | -- | -- | `delivery-db` |
| KYC-RECETTE-05 | GATE: Revue qualite (GO Recette) | `project-management` | -- | `reis-quality-checks/kyc-referentiels-lov-checker` | -- | -- |
| KYC-RECETTE-06 | Recette client | `browser-testing` | -- | -- | -- | `playwright` |
| KYC-RECETTE-07 | Traitement retours client | `formio-config`, `bpmn-workflow`, `dsl-rules` | same as KYC-CONFIG | -- | -- | `delivery-db` |
| KYC-RECETTE-08 | GATE: Validation retours et PV KYC | `project-management` | -- | -- | -- | -- |
| KYC-RECETTE-09 | GATE: Revue qualite (GO Production) | `project-management` | -- | `reis-quality-checks/kyc-referentiels-lov-checker` | -- | `delivery-db` (run_quality_check) |

### 3.2 AML Validation & Recette (AML-RECETTE)

| Code | Task | Skill | Knowledge | Plugin | Template | MCP |
|------|------|-------|-----------|--------|----------|-----|
| AML-RECETTE-01 | Elaboration CDR | `project-management` | -- | -- | `uat/tm-uat-plan.md` | -- |
| AML-RECETTE-02 | GATE: Revue qualite CDR (Go validation) | `project-management` | -- | `reis-quality-checks` | -- | -- |
| AML-RECETTE-03 | Tests et validation internes | `browser-testing`, `tm-scenarios` | -- | `browser-testing` (playwright) | `uat/smoke-test-plan.md` | `playwright`, `reis-aml` (backtest), `delivery-db` |
| AML-RECETTE-04 | Traitement retours internes | `dsl-rules`, `tm-scenarios`, `bpmn-workflow` | same as AML-CONFIG | -- | -- | `reis-aml`, `delivery-db` |
| AML-RECETTE-05 | GATE: Revue qualite (GO Recette) | `project-management` | -- | `reis-quality-checks/aml-indicators-config-checker` | -- | -- |
| AML-RECETTE-06 | Recette client | `browser-testing` | -- | -- | -- | `playwright` |
| AML-RECETTE-07 | Traitement retours client | `dsl-rules`, `tm-scenarios`, `bpmn-workflow` | same as AML-CONFIG | -- | -- | `reis-aml`, `delivery-db` |
| AML-RECETTE-08 | GATE: Validation retours et PV AML | `project-management` | -- | -- | -- | -- |
| AML-RECETTE-09 | GATE: Revue qualite (GO Production) | `project-management` | -- | `reis-quality-checks/aml-indicators-config-checker` | -- | `delivery-db` (run_quality_check) |

### 3.3 TFS Validation & Recette (TFS-RECETTE) DISABLED

| Code | Task | Skill |
|------|------|-------|
| TFS-RECETTE-01 | Test integration TFS | `browser-testing`, `ts-screening` |
| TFS-RECETTE-02 | Elaboration CDR TFS | `project-management` |
| TFS-RECETTE-03 | GATE: Revue qualite CDR | `project-management` |
| TFS-RECETTE-04 | Tests internes TFS | `browser-testing` |
| TFS-RECETTE-05 | Traitement retours internes et validation | `ts-screening` |
| TFS-RECETTE-06 | GATE: Revue qualite (GO Recette) | `project-management` |
| TFS-RECETTE-07 | Recette client | `browser-testing` |
| TFS-RECETTE-08 | GATE: Traitement retours et PV TFS | `project-management` |
| TFS-RECETTE-09 | GATE: Revue qualite (GO Production) | `project-management` |

---

## Phase 4: Training

### 4.1 KYC Training (KYC-FORMATIONS)

| Code | Task | Skill | Knowledge |
|------|------|-------|-----------|
| KYC-FORMATIONS-01 | Elaboration support formation pre-recette | `project-management` | `kyc-reference/` |
| KYC-FORMATIONS-02 | Formation pre-recette | `project-management` | `kyc-reference/` |
| KYC-FORMATIONS-03 | Elaboration support formation key-users | `project-management` | `kyc-reference/forms/`, `kyc-reference/workflows/` |
| KYC-FORMATIONS-04 | Formation KYC key users | `project-management` | -- |
| KYC-FORMATIONS-05 | Elaboration support formation end-users | `project-management` | `kyc-reference/forms/` |
| KYC-FORMATIONS-06 | Formation KYC end users | `project-management` | -- |
| KYC-FORMATIONS-07 | Elaboration support formation admin | `project-management` | `kyc-reference/`, `db-reference/` |
| KYC-FORMATIONS-08 | Formation admin KYC | `project-management` | -- |
| KYC-FORMATIONS-09 | GATE: Revue qualite supports formation | `project-management` | -- |

### 4.2 AML Training (AML-FORMATIONS)

| Code | Task | Skill | Knowledge |
|------|------|-------|-----------|
| AML-FORMATIONS-01 | Elaboration support formation pre-recette | `project-management` | `tm-reference/` |
| AML-FORMATIONS-02 | Formation pre-recette | `project-management` | `tm-reference/` |
| AML-FORMATIONS-03 | Elaboration support formation end-users | `project-management` | `tm-reference/scenarios/`, `tm-reference/workflows/` |
| AML-FORMATIONS-04 | Formation AML end users | `project-management` | -- |
| AML-FORMATIONS-05 | Elaboration support formation admin | `project-management` | `tm-reference/`, `db-reference/` |
| AML-FORMATIONS-06 | Formation admin AML | `project-management` | -- |
| AML-FORMATIONS-07 | GATE: Revue qualite supports formation | `project-management` | -- |

### 4.3 TFS Training (TFS-FORMATIONS) DISABLED

| Code | Task | Skill |
|------|------|-------|
| TFS-FORMATIONS-01 to 07 | Same pattern as AML | `project-management` |

---

## Phase 5: Production Deployment & Go-Live

### 5.1 KYC Production Deployment (KYC-DEPLPROD)

| Code | Task | Skill | Plugin | MCP |
|------|------|-------|--------|-----|
| KYC-DEPLPROD-01 | Verification prerequis techniques | `browser-testing` | -- | `delivery-db` (schema check), `playwright` |
| KYC-DEPLPROD-02 | Deploiement config KYC production | `project-management` | `reis-quality-checks/kyc-referentiels-lov-checker` | `delivery-db` (inject_config) |
| KYC-DEPLPROD-03 | Sanity check | `browser-testing` | `browser-testing` (playwright) | `playwright` |
| KYC-DEPLPROD-04 | Creation comptes utilisateurs | `project-management` | -- | `delivery-db` (inject) |
| KYC-DEPLPROD-05 | MAJ parametrages production | `project-management` | -- | `delivery-db` |
| KYC-DEPLPROD-06 | Scripts de clean-up | `project-management` | -- | `delivery-db` (query) |

### 5.2 KYC Go-Live (KYC-GOLIVE)

| Code | Task | Skill | Plugin | MCP |
|------|------|-------|--------|-----|
| KYC-GOLIVE-01 | Validation date Go Live | `project-management` | -- | -- |
| KYC-GOLIVE-02 | Livraison stock client (Delta) | `data-mapping` | -- | -- |
| KYC-GOLIVE-03 | Import stock client (Delta) | `data-mapping` | `--` | `delivery-db` (inject) |
| KYC-GOLIVE-04 | Balayage screening Delta | `ts-screening` | -- | `delivery-db` |
| KYC-GOLIVE-05 | Balayage calcul risque Delta | `dsl-rules` | -- | `delivery-db` |
| KYC-GOLIVE-06 | GATE: Validation KYC Go Live (PV) | `project-management` | -- | -- |
| KYC-GOLIVE-07 | Assistance post Go Live KYC | `project-management`, `browser-testing` | -- | `playwright` |

### 5.3 AML Production Deployment (AML-DEPLPROD)

| Code | Task | Skill | Plugin | MCP |
|------|------|-------|--------|-----|
| AML-DEPLPROD-01 | Verification prerequis techniques | `browser-testing` | -- | `delivery-db`, `playwright` |
| AML-DEPLPROD-02 | Deploiement config AML production | `project-management` | `reis-quality-checks/aml-indicators-config-checker` | `delivery-db` (inject_config) |
| AML-DEPLPROD-03 | Sanity check | `browser-testing` | `browser-testing` (playwright) | `playwright` |
| AML-DEPLPROD-04 | Creation comptes utilisateurs | `project-management` | -- | `delivery-db` (inject) |
| AML-DEPLPROD-05 | MAJ parametrages production | `project-management` | -- | `delivery-db` |
| AML-DEPLPROD-06 | Scripts de clean-up | `project-management` | -- | `delivery-db` (query) |

### 5.4 AML Go-Live (AML-GOLIVE)

| Code | Task | Skill | Plugin | MCP |
|------|------|-------|--------|-----|
| AML-GOLIVE-01 | Validation date Go Live | `project-management` | -- | -- |
| AML-GOLIVE-02 | Livraison stock AML (Delta) | `data-mapping` | -- | -- |
| AML-GOLIVE-03 | Import stock AML (Delta) | `data-mapping` | `--` | `delivery-db` (inject) |
| AML-GOLIVE-04 | Balayage segmentation clients | `tm-scenarios` | -- | `reis-aml` (analyze_all_segments_cohesion) |
| AML-GOLIVE-05 | GATE: Validation AML Go Live (PV) | `project-management` | -- | -- |
| AML-GOLIVE-06 | Assistance post Go Live AML | `project-management`, `browser-testing` | -- | `playwright`, `reis-aml` |

### 5.5 TFS Production Deployment (TFS-DEPLPROD) DISABLED

| Code | Task | Skill |
|------|------|-------|
| TFS-DEPLPROD-01 to 06 | Same pattern as AML-DEPLPROD | `browser-testing`, `project-management` |

### 5.6 TFS Go-Live (TFS-GOLIVE) DISABLED

| Code | Task | Skill |
|------|------|-------|
| TFS-GOLIVE-01 to 03 | Same pattern as AML-GOLIVE | `project-management`, `browser-testing` |

---

## Phase 6: Post Go-Live & Handover

### 6.1 KYC Handover (KYC-HANDOVER)

| Code | Task | Skill | Plugin |
|------|------|-------|--------|
| KYC-HANDOVER-01 | Elaboration dossier handover Qualite Delivery | `project-management` | `reis-quality-checks (qcheck report)` |
| KYC-HANDOVER-02 | Traitement retours Qualite Delivery | `project-management` | -- |
| KYC-HANDOVER-03 | Elaboration dossier handover Support | `project-management` | -- |
| KYC-HANDOVER-04 | Traitement retours Support | `project-management` | -- |
| KYC-HANDOVER-05 | Reunion de passation Support | `project-management` | -- |

### 6.2 AML Handover (AML-HANDOVER)

| Code | Task | Skill | Plugin |
|------|------|-------|--------|
| AML-HANDOVER-01 | Elaboration dossier handover Qualite Delivery | `project-management` | `reis-quality-checks (qcheck report)` |
| AML-HANDOVER-02 | Traitement retours Qualite Delivery | `project-management` | -- |
| AML-HANDOVER-03 | Elaboration dossier handover Support | `project-management` | -- |
| AML-HANDOVER-04 | Traitement retours Support | `project-management` | -- |
| AML-HANDOVER-05 | Reunion de passation Support | `project-management` | -- |

### 6.3 TFS Handover (TFS-HANDOVER) DISABLED

| Code | Task | Skill |
|------|------|-------|
| TFS-HANDOVER-01 to 05 | Same pattern | `project-management` |

### 6.4 Project Closure (PM-CLOTURE)

| Code | Task | Skill | Plugin |
|------|------|-------|--------|
| PM-CLOTURE-01 | Elaboration rapport de cloture | `project-management` | `reis-quality-checks (qcheck report)` |
| PM-CLOTURE-02 | Reunion de cloture | `project-management` | -- |

---

## Ongoing: Project Monitoring (PM-SUIVI)

| Code | Task | Skill | Script |
|------|------|-------|--------|
| PM-SUIVI-01 | Reunions de cadrage | `project-management` | -- |
| PM-SUIVI-02 | Reunions comite de projet | `project-management` | -- |
| PM-SUIVI-03 | Reunions comite de pilotage | `project-management` | -- |
| PM-SUIVI-04 | Elaboration supports et CR reunions | `project-management` | -- |
| PM-SUIVI-05 | Elaboration des PSR | `project-management` | -- |
| PM-SUIVI-06 | MAJ planning projet | `project-management` | -- |
| PM-SUIVI-07 | Validation timesheets | `project-management` | -- |
| PM-SUIVI-08 | Reunion et revue interne | `project-management` | `check-quality-gates.py` |
