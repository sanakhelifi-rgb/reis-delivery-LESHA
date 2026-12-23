---
name: browser-testing
description: REIS web application UI testing using Playwright MCP. Use when running smoke tests, verifying form rendering, testing workflows, or conducting UAT sessions.
allowed-tools:
  - mcp__playwright__browser_navigate
  - mcp__playwright__browser_snapshot
  - mcp__playwright__browser_click
  - mcp__playwright__browser_fill_form
  - mcp__playwright__browser_take_screenshot
  - mcp__playwright__browser_select_option
  - mcp__playwright__browser_hover
  - mcp__playwright__browser_press_key
  - mcp__playwright__browser_wait_for
  - mcp__playwright__browser_type
  - mcp__playwright__browser_tabs
  - mcp__playwright__browser_close
argument-hint: "smoke-test kyc | test-forms tm | test-login"
---

# Browser Testing Skill — REIS Platform

## REIS Application Architecture

The REIS platform runs as **2 separate frontends** with a **shared backend**:

| Component | URL (env var) | Purpose |
|-----------|---------------|---------|
| KYC Frontend | `$REIS_KYC_URL` (default: `http://localhost:8081`) | KYC, onboarding, risk, screening, case management |
| AML Frontend | `$REIS_AML_URL` (default: `http://localhost:8082`) | Transaction monitoring, alerts, scenarios, scans |
| Backend API | `$REIS_BACKEND_URL` (default: `http://localhost:8080/kyc-web-restful`) | Shared REST API (Tomcat) |

Credentials: `$REIS_TEST_USERNAME` / `$REIS_TEST_PASSWORD` (configured in `.claude/settings.local.json`)

## Authentication Flow

Both frontends use the same login form and backend authentication.

```
1. Navigate to frontend URL (e.g., http://localhost:8081)
2. Redirects to /public/login?returnUrl=%2F
3. Fill "Nom d'utilisateur" + "Mot de passe"
4. Click "Se connecter"
5. Redirected to dashboard
```

Always use `browser_snapshot` after login to verify the dashboard loaded (look for menu items).

## KYC Frontend Menu Structure (port 8081)

| Menu Section | Key Items | Delivery Relevance |
|-------------|-----------|-------------------|
| **Flux de travail** | Mes tâches, Tâches en retard, Alertes de screening | Workflow testing |
| **Services client** | Recherche Rapide, Onboarding standard, Onboarding personnalisé, Import des clients | KYC form + workflow testing |
| **Paramètres de screening** | Variables, Règles métiers, Règles d'assignation, Listes des sanctions/PEP, Liste des valeurs | Screening config verification |
| **Paramètres de risques** | Niveaux de risques, Entités de risques, Pays à risque élevé, Fréquence de recertification | Risk config verification |
| **Paramètres de workflow** | Formulaires, Gabarits, Concepteur des processus, Processus déployés | Form + workflow config verification |
| **Paramètres des rapports** | Liste des rapports, Instances de rapports, Rapports planifiés | Report config verification |
| **Paramètres des files** | Règles de files, Liste des files | Queue config verification |
| **Paramètres de balayage** | Instances de balayage, Types de balayage, Progression | Scan management |
| **Administration technique** | Fonctionnalités, Import/Export, Import des configurations, Webhooks, Config mail | Platform admin |
| **Administration organisationnelle** | Tenants, Utilisateurs, Unités organisationnelles, Agences, Rôles | User + org setup |
| **Piste d'audit** | Historique de recherche, Historique d'accès, Processus en cours | Audit trail verification |
| **Statistiques** | Statistiques du flux de travail, Processus, Sanctions | Dashboard verification |
| **Référentiel client** | Référentiel client, Liste des clients, Clients "Good Guys" | Customer data verification |

## AML Frontend Menu Structure (port 8082)

Navigate to `$REIS_AML_URL` for transaction monitoring features:
- Alert management (alert list, investigation, case management)
- Scenario management (enable/disable scenarios)
- Scan management (on-demand, scheduled)
- TM-specific reports and statistics

## Testing Patterns

### Pattern 1: Smoke Test (Login + Navigation)

```
1. Navigate to frontend URL
2. Login with test credentials
3. Snapshot dashboard — verify menu sections visible
4. Click each major menu section
5. Snapshot — verify page loads without errors
6. Take screenshot for evidence
```

### Pattern 2: Form Verification

```
1. Login to KYC frontend
2. Navigate: Services client → Onboarding standard (or personnalisé)
3. Snapshot form — verify fields match FormIO configuration
4. Check field types (text, select, date, checkbox)
5. Check conditional visibility (if applicable)
6. Fill test data, submit
7. Snapshot result — verify success message or workflow started
```

### Pattern 3: Config Verification

```
1. Login to appropriate frontend
2. Navigate to config section (e.g., Paramètres de risques → Entités de risques)
3. Snapshot table — verify expected entities/values present
4. Compare against config artifacts in modules/{mod}/config/
```

### Pattern 4: Workflow Testing

```
1. Login, start an onboarding or trigger an alert
2. Snapshot — verify task appears in "Mes tâches"
3. Open task — verify form loads in context
4. Complete task action
5. Snapshot — verify status transition
```

### Pattern 5: Report Verification

```
1. Login, navigate: Paramètres des rapports → Liste des rapports
2. Snapshot — verify expected reports present
3. Trigger a report generation
4. Wait for generation, snapshot result
```

## Playwright MCP Tools Reference

| Tool | Purpose | When to Use |
|------|---------|-------------|
| `browser_navigate` | Go to a URL | Start of any test, page navigation |
| `browser_snapshot` | Get accessibility tree (text, 2-5KB) | **Primary inspection tool** — use instead of screenshot for verification |
| `browser_take_screenshot` | Capture PNG image | UAT evidence, visual bugs, test reports |
| `browser_click` | Click element by ref | Button clicks, menu navigation, link follows |
| `browser_fill_form` | Fill multiple fields at once | Login forms, onboarding forms, investigation forms |
| `browser_type` | Type text into focused element | Search fields, single inputs |
| `browser_select_option` | Select dropdown value | LOV fields, filters |
| `browser_hover` | Hover over element | Dropdown menus, tooltips |
| `browser_press_key` | Send keyboard input | Enter to submit, Escape to close, Tab to navigate |
| `browser_wait_for` | Wait for text/element | After submit, page load, async operations |
| `browser_tabs` | List open tabs | Multi-tab workflows |
| `browser_close` | Close browser | Cleanup after test |

## Best Practices

1. **Always snapshot before and after actions** — creates a clear before/after trail
2. **Use snapshot over screenshot** — snapshot is text-based (2-5KB), much more token-efficient. Use screenshot only for visual evidence.
3. **Use `ref` attributes from snapshot** — every interactive element has a `ref=eNN` identifier for clicking/filling
4. **Check for error banners** — REIS shows `"Une erreur est survenue."` on errors
5. **Save screenshots to UAT directory** — `modules/{mod}/uat/test-results/screenshots/`
6. **Close browser after test** — prevents resource leaks

## Test Result Artifacts

Save results to the module's UAT directory:

```
modules/{mod}/uat/test-results/
├── smoke-test-{date}.md           # Pass/fail per test case
├── screenshots/                    # Visual evidence
│   ├── login-success.png
│   ├── form-rendering.png
│   └── workflow-complete.png
└── uat-session-log.md             # Full UAT execution log
```

## Related

- **Form config:** `formio-config` skill — FormIO JSON structure and conventions
- **Workflow config:** `bpmn-workflow` skill — BPMN 2.0 workflow design
- **Quality checks:** `./qcheck run --tool kyc-referentiels-lov-checker|kyc-risk-entity-config-checker|aml-indicators-config-checker` (reis-quality-checks plugin) — DB-backed config verification
- **Validators:** `.claude/validators/` — Artifact syntax validation (pre-deployment)
