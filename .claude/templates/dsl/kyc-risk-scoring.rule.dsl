// Rule: KYC-RSK-001 - PEP Risk Scoring
// Entity: CUSTOMER
// Type: TRANSACTION_MONITORING (Type 3)
// Description: Assign high risk score to Politically Exposed Persons

// --- Risk Factor: PEP Status ---
(customer.isPep == true) ? 40 : 0

// --- Risk Factor: High-Risk Country ---
// Uses risk entity lookup for nationality
(getRiskEntityValue('NATIONALITY', upper(customer.nationality)) == 'HIGH') ? 30 : 0

// --- Risk Factor: High-Risk Activity Sector ---
(getRiskEntityValue('ACTIVITY_SECTOR', customer.activitySector) == 'HIGH') ? 20 : 0

// --- Combined Risk Score ---
// Sum of all risk factors, capped at 100
// min(
//   ((customer.isPep == true) ? 40 : 0)
//   + ((getRiskEntityValue('NATIONALITY', upper(customer.nationality)) == 'HIGH') ? 30 : 0)
//   + ((getRiskEntityValue('ACTIVITY_SECTOR', customer.activitySector) == 'HIGH') ? 20 : 0),
//   100
// )
