// =============================================================
// Threshold-Based Business Rules -- SpEL Examples
// =============================================================
// Rule Type: TRANSACTION_MONITORING (Type 3) -- Boolean
// Entity: AmlTransaction
// These rules reference thresholds (#name) defined by
// ASSIGNMENT rules and generate alerts when conditions are met.
// =============================================================

// ----- SCN-001: Large Credit Transaction -----
// Fires when credit transaction exceeds segment-specific threshold.
// Requires: #seg_4 (assignment rule per segment)

(#seg_4 != null) and (#seg_4 > 0)
and (#transac_amount != null) and (#transac_amount > 0)
and (#transac_amount >= #seg_4)
and {'CREDIT'}.contains(transaction.operationNature)
and {'161','9042','9052','9043'}.contains(transaction.transactionCode.code)


// ----- SCN-002: Cross-Border High Risk -----
// Fires when transaction goes to a high-risk country and exceeds threshold.
// Uses getRiskEntityValue to check country risk classification.
// Requires: #seg_5 (assignment rule)

(transaction.counterpartyCountry != null)
and (transaction.operationNature != null)
and (#seg_5 != null) and (#seg_5 >= 0)
and getRiskEntityValue('nationality_customer', transaction.counterpartyCountry) == 'RE'
and (#transac_amount) > #seg_5
and {'161','9042','9043','9041','9051','9052'}.contains(transaction.transactionCode.code)


// ----- SCN-003: Large Credit with Specific Segment -----
// Only fires for customers in segment 4.
// Requires: #seg_8 (assignment rule), getVariable('segment')

(#transac_amount != null) and (#transac_amount > 0)
and (#transac_amount >= #seg_8)
and {'CREDIT','DEBIT'}.contains(transaction.operationNature)
and {'11','10','20','400','401','403'}.contains(transaction.transactionCode.code)
and (getVariable('segment') == '4')


// ----- SCN-004: Cash + Profession Risk -----
// Combines cash transaction detection with profession-based risk lookup.
// Requires: #seg_9 (assignment rule)

(#transac_amount != null) and (#transac_amount > 0)
and (#seg_9 != null) and (#seg_9 >= 0)
and (#transac_amount >= #seg_9)
and getRiskEntityValue('profession', customer.profession) == 'RE'
and (
  (
    {'CREDIT'}.contains(transaction.operationNature)
    and (transaction.is_cash == true)
    and ({'10','11','400','401','403'}.contains(transaction.transactionCode.code))
  )
  or (
    {'161','9042','9043','9052'}.contains(transaction.transactionCode.code)
  )
)


// ----- SCN-005: High Frequency + High Value -----
// Combines transaction count and amount thresholds.
// Requires: #seg11_x (count threshold), #seg11_y (amount threshold),
//           #nb_transac_1mois_credit (assignment: credit count last month)

(
  (#seg11_x != null and #seg11_x > 0)
  and (#seg11_y != null and #seg11_y > 0)
  and (#transac_amount != null and #transac_amount > 0)
  and (#nb_transac_1mois_credit != null and #nb_transac_1mois_credit > 0)
  and (#transac_amount > #seg11_y)
  and (#nb_transac_1mois_credit >= #seg11_x)
  and ({'11','10','400','401','403','404'}.contains(transaction.transactionCode.code))
  and ({'CREDIT'}.contains(transaction.operationNature))
)


// =============================================================
// Supporting ASSIGNMENT Rules (Type 0)
// These define the thresholds referenced above
// =============================================================

// ----- Threshold: seg_4 (95th percentile credit by category) -----
seg_4 = aggregate(
  query('transaction.amountNationalCurrency')
  .abs()
  .percentile(0.95)
  .backTo('YEAR', 1)
  .where(equal('transaction.transactionType', 'CREDIT'))
  .perCategoryScope({'Professionnels','Associations'})
)

// ----- Threshold: nb_transac_1mois_credit (credit count last month) -----
nb_transac_1mois_credit = aggregate(
  query('transaction.amountNationalCurrency')
  .count()
  .backTo('MONTH', 1)
  .where(equal('transaction.transactionType', 'CREDIT'))
)

// ----- Threshold: transac_amount (current transaction amount shorthand) -----
transac_amount = transaction.amountNationalCurrency
