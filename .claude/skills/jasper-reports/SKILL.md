---
name: jasper-reports
description: >
  Jasper report template (JRXML) configuration for the Vneuron REIS platform.
  Use when customizing regulatory reports (STR/SAR, CTR), operational reports,
  or management dashboards.
argument-hint: "[report-type] e.g., str-sar, ctr, operational, dashboard"
---

# Skill: Jasper Reports Configuration

## Context

You are helping configure Jasper report templates (JRXML) for the Vneuron REIS AML platform.
Reports are XML-based templates rendered by JasperReports via the platform's JDBC connection
to a PostgreSQL database. Output formats include PDF, Excel, CSV, and HTML.

**Reference:** Plugin templates at `.claude/plugins/reis-config/templates/` for JRXML examples.
**Validation:** Run `.claude/validators/validate-jrxml.sh` on all report files.

## When This Skill Applies

- Creating or customizing Jasper report templates for a client
- Adding fields, parameters, or sections to reports
- Configuring report data sources and SQL queries
- Adapting report layouts for regulatory requirements
- Building subreports for nested data (e.g., transactions within an alert)

## JRXML Structure Overview

A JRXML file is structured into bands that render in order:

```xml
<jasperReport ...>
  <parameter name="..." class="..."/>    <!-- Input parameters -->
  <queryString><![CDATA[ SQL ]]></queryString>  <!-- Data source query -->
  <field name="..." class="..."/>        <!-- Mapped query columns -->

  <!-- Bands (render top to bottom) -->
  <title>          <!-- First page only: report title, logo -->
  <pageHeader>     <!-- Top of every page: date, report name -->
  <columnHeader>   <!-- Column headings for tabular data -->
  <detail>         <!-- Repeats per row: main data display -->
  <columnFooter>   <!-- Bottom of column area -->
  <pageFooter>     <!-- Bottom of every page: page numbers -->
  <lastPageFooter> <!-- Bottom of final page only -->
  <summary>        <!-- After all data: totals, charts, signatures -->
</jasperReport>
```

## Parameter Definitions

Parameters drive dynamic filtering. Common patterns for REIS reports:

```xml
<parameter name="START_DATE" class="java.util.Date">
  <defaultValueExpression><![CDATA[new java.util.Date()]]></defaultValueExpression>
</parameter>
<parameter name="END_DATE" class="java.util.Date"/>
<parameter name="BRANCH_ID" class="java.lang.Long"/>
<parameter name="ENTITY_TYPE" class="java.lang.String"/>
<parameter name="RISK_LEVEL" class="java.lang.String"/>
<parameter name="SUBREPORT_DIR" class="java.lang.String">
  <defaultValueExpression><![CDATA[""]]></defaultValueExpression>
</parameter>
```

## Field Declarations

Fields map SQL result columns to report variables:

```xml
<field name="customer_name" class="java.lang.String"/>
<field name="risk_value" class="java.lang.Integer"/>
<field name="transaction_amount" class="java.math.BigDecimal"/>
<field name="operation_date" class="java.sql.Timestamp"/>
<field name="is_pep" class="java.lang.Boolean"/>
```

## Expression Patterns

Common `<textFieldExpression>` patterns:

```xml
<!-- Simple field reference -->
<textFieldExpression><![CDATA[$F{customer_name}]]></textFieldExpression>

<!-- Null-safe display -->
<textFieldExpression><![CDATA[$F{risk_value} != null ? $F{risk_value}.toString() : "N/A"]]></textFieldExpression>

<!-- Date formatting -->
<textFieldExpression><![CDATA[new java.text.SimpleDateFormat("dd/MM/yyyy").format($F{operation_date})]]></textFieldExpression>

<!-- Currency formatting -->
<textFieldExpression><![CDATA[java.text.NumberFormat.getCurrencyInstance().format($F{transaction_amount})]]></textFieldExpression>

<!-- Conditional text -->
<textFieldExpression><![CDATA[$F{is_pep} ? "PEP" : ""]]></textFieldExpression>

<!-- Parameter reference -->
<textFieldExpression><![CDATA["Report generated: " + new java.text.SimpleDateFormat("dd/MM/yyyy HH:mm").format(new java.util.Date())]]></textFieldExpression>
```

## SQL Query Patterns for REIS Reports

Queries use tables from the REIS database schema (see `.claude/knowledge/database-schema.md`).

### STR/SAR Report Query
```sql
SELECT c.whole_name, c.entity_type, c.nationality, c.birth_date,
       c.nid, c.passeport, c.risk_value, c.is_pep, c.is_sanctioned,
       c.profession, c.activity_sector,
       ct.num_contract, ct.product_type, ct.contract_balance,
       t.transaction_id, t.amount_national_currency, t.currency,
       t.operation_date, t.transaction_type, t.is_cash,
       t.counterparty_name, t.counterparty_country, t.label
FROM customers c
  LEFT JOIN aml_dm_contract ct ON ct.kyc_customer_id = c.id
  LEFT JOIN aml_dm_transaction t ON t.contract_id = ct.num_contract
WHERE c.id = $P{CUSTOMER_ID}
  AND t.operation_date BETWEEN $P{START_DATE} AND $P{END_DATE}
ORDER BY t.operation_date DESC
```

### Customer Risk Profile Query
```sql
SELECT c.id, c.whole_name, c.entity_type, c.nationality,
       c.risk_value, c.current_risk_rate, c.is_pep, c.is_sanctioned,
       c.enhanced_vigilance, c.categories_name,
       rl.name AS risk_level_name, rl.label AS risk_level_label,
       rcr.created_on AS score_date, rcr.id AS calc_id
FROM customers c
  LEFT JOIN risk_calculation_result rcr ON rcr.customer_id = c.id
  LEFT JOIN risk_level rl ON rl.risk_level_start <= c.risk_value
    AND rl.risk_level_end >= c.risk_value
WHERE c.risk_value >= $P{MIN_RISK_SCORE}
  AND ($P{ENTITY_TYPE} IS NULL OR c.entity_type = $P{ENTITY_TYPE})
ORDER BY c.risk_value DESC
```

### Alert Summary Query
```sql
SELECT r.name AS rule_name, r.description AS rule_desc,
       r.type AS rule_type, r.score AS rule_score,
       c.whole_name AS customer_name, c.entity_type,
       c.risk_value, c.categories_name,
       t.amount_national_currency, t.currency,
       t.operation_date, t.transaction_type
FROM rules r
  CROSS JOIN LATERAL (
    SELECT * FROM aml_dm_transaction
    WHERE operation_date BETWEEN $P{START_DATE} AND $P{END_DATE}
    LIMIT 1000
  ) t
  LEFT JOIN customers c ON c.id = t.kyc_customer_id
WHERE r.type = 3 AND r.is_enabled = true
ORDER BY r.score DESC, t.operation_date DESC
```

### Transaction Monitoring Dashboard Query
```sql
SELECT DATE_TRUNC('month', t.operation_date) AS period,
       t.transaction_type,
       COUNT(*) AS txn_count,
       SUM(t.amount_national_currency) AS total_amount,
       AVG(t.amount_national_currency) AS avg_amount,
       SUM(CASE WHEN t.is_cash THEN 1 ELSE 0 END) AS cash_count,
       SUM(CASE WHEN t.suspect THEN 1 ELSE 0 END) AS suspicious_count
FROM aml_dm_transaction t
WHERE t.operation_date BETWEEN $P{START_DATE} AND $P{END_DATE}
  AND ($P{BRANCH_ID} IS NULL OR t.branch_id = $P{BRANCH_ID})
GROUP BY DATE_TRUNC('month', t.operation_date), t.transaction_type
ORDER BY period, t.transaction_type
```

## Report Types and Templates

### 1. STR/SAR Report (Regulatory)
- **File:** `str-sar-{jurisdiction}.jrxml`
- **Bands:** title (institution header, report number), detail (customer info, transaction list), summary (declaration, signatures)
- **Parameters:** CUSTOMER_ID, START_DATE, END_DATE, REPORT_NUMBER, BRANCH
- **Subreports:** transaction list, related parties, account summary

### 2. Customer Risk Profile Report
- **File:** `customer-risk-profile.jrxml`
- **Bands:** title (customer header), detail (risk factors breakdown), summary (risk score, recommendation)
- **Parameters:** CUSTOMER_ID, MIN_RISK_SCORE, ENTITY_TYPE
- **Key fields:** risk_value, risk factors from risk_entity/risk_value tables

### 3. Alert Summary Report
- **File:** `ops-alert-summary.jrxml`
- **Bands:** title (period header), columnHeader (table headers), detail (alert rows), summary (totals)
- **Parameters:** START_DATE, END_DATE, RULE_TYPE, BRANCH_ID
- **Key fields:** rule name, alert score, customer info, transaction details

### 4. Transaction Monitoring Dashboard
- **File:** `dash-tm-overview.jrxml`
- **Bands:** title (dashboard header), detail (period rows), summary (charts, KPIs)
- **Parameters:** START_DATE, END_DATE, BRANCH_ID
- **Key fields:** aggregated transaction counts, amounts, suspicious ratios

## Report Location

Reports live within each module's config:
- `modules/kyc/config/reports/` -- KYC-related reports (risk profiles, due diligence)
- `modules/tm/config/reports/` -- TM-related reports (alerts, dashboards, STR/SAR)
- `modules/ts/config/reports/` -- TS-related reports (screening results, match reports)

## Workflow: Creating a New Report

1. Copy a base template from `.claude/plugins/reis-config/templates/` to the module's `config/reports/`
2. Define parameters for dynamic filtering
3. Write the SQL query using REIS database tables
4. Declare fields matching query column names and Java types
5. Design bands with text fields, tables, and conditional formatting
6. Add subreports for nested data if needed
7. Validate with `.claude/validators/validate-jrxml.sh`
8. Test with sample data to verify layout and data accuracy

## Validation Checklist

1. JRXML is valid XML (parseable, well-formed)
2. Root element is `<jasperReport>`
3. Contains at least one `<band>` element
4. Contains `<queryString>` with a valid SQL query
5. No empty `<textFieldExpression>` elements
6. All `<field>` names match SQL query column aliases
7. All `<parameter>` elements have correct Java class types
8. Date parameters use the client's timezone convention
9. SQL queries are valid against the REIS database schema
10. Subreport paths use `$P{SUBREPORT_DIR}` prefix
11. Export formats render correctly (PDF, Excel, CSV)
12. Regulatory fields match jurisdiction-specific requirements
