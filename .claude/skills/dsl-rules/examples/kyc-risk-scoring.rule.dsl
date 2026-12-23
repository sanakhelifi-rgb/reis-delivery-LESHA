// =============================================================
// KYC Risk Scoring Rules -- SpEL Examples
// =============================================================
// Rule Type: CLIENT_CATEGORY (Type 5) -- Boolean, customer entity
// When rule fires (true), customer is assigned to the segment
// named after the rule.
// =============================================================

// ----- Rule Name: "High_Risk_Country_Customers" -----
// Customers whose nationality is flagged as high-risk (RE)
// in the risk entity table. When fired, customer gets segment
// "High_Risk_Country_Customers".

getRiskEntityValue('nationality_customer', customer.nationality) == 'RE'


// ----- Rule Name: "PEP_Customers" -----
// Politically Exposed Persons identified by the PEP flag.

customer.forcePepStatus == true


// ----- Rule Name: "High_Risk_Score" -----
// Customers with risk value exceeding 80.

customer.riskValue > 80


// ----- Rule Name: "High_Value_Corporate" -----
// Corporate entities with annual revenue above 500,000.

customer.entityType == 'PM' && customer.revenuTotalAnnee > 500000


// ----- Rule Name: "Young_Adults" -----
// Age-based segmentation for customers 18-35.

customer.age >= 18 && customer.age <= 35


// =============================================================
// ASSIGNMENT Rules (Type 0) -- Dynamic risk thresholds
// These calculate values used by other rules via #thresholdName
// =============================================================

// ----- Risk threshold based on 95th percentile of transactions -----
// Name: risk_threshold_p95
risk_threshold_p95 = aggregate(
  query('transaction.amountNationalCurrency')
  .percentile(0.95)
  .backTo('YEAR', 1)
  .allCustomers()
)


// ----- Category-specific threshold for professionals -----
// Name: risk_threshold_pro
risk_threshold_pro = aggregate(
  query('transaction.amountNationalCurrency')
  .percentile(0.95)
  .backTo('YEAR', 1)
  .perCategoryScope({'Professionnels'})
)
