// =============================================================
// SCN-002: Structuring / Smurfing Detection
// =============================================================
// Regulation: FATF Recommendation 20, EU 4AMLD Article 32
// Pattern: Multiple transactions just below reporting threshold
//          that aggregate above the threshold in a short period.
//
// Architecture:
//   1. Assignment rules define thresholds
//   2. Monitoring rule combines count + amount checks
// =============================================================


// =============================================================
// ASSIGNMENT Rules (Type 0) -- Thresholds
// =============================================================

// ----- Count of credit transactions in last 7 days near threshold -----
// Counts deposits between 9,000 and 10,000 (just under reporting limit)
structuring_count_7d = aggregate(
  query('transaction.amountNationalCurrency')
  .count()
  .backTo('DAY', 7)
  .where(and(
    equal('transaction.transactionType', 'CREDIT'),
    and(
      greaterOrEqual('transaction.amountNationalCurrency', 9000),
      less('transaction.amountNationalCurrency', 10000)
    )
  ))
)

// ----- Aggregate sum of credit transactions in last 7 days -----
structuring_sum_7d = aggregate(
  query('transaction.amountNationalCurrency')
  .abs()
  .sum()
  .backTo('DAY', 7)
  .where(and(
    equal('transaction.transactionType', 'CREDIT'),
    and(
      greaterOrEqual('transaction.amountNationalCurrency', 9000),
      less('transaction.amountNationalCurrency', 10000)
    )
  ))
)

// ----- Category-specific structuring threshold (95th percentile) -----
structuring_threshold = aggregate(
  query('transaction.amountNationalCurrency')
  .percentile(0.95)
  .backTo('YEAR', 1)
  .where(equal('transaction.transactionType', 'CREDIT'))
  .allCustomers()
)


// =============================================================
// TRANSACTION_MONITORING Rule (Type 3) -- Detection
// =============================================================

// ----- SCN-002: Structuring Detection Rule -----
// Fires when: 3+ deposits near threshold in 7 days AND
//             aggregate exceeds 15,000 AND
//             current transaction is also near threshold
//
// Note: All threshold references (#name) must be null-checked

(#structuring_count_7d != null) and (#structuring_count_7d >= 3)
and (#structuring_sum_7d != null) and (#structuring_sum_7d >= 15000)
and (#transac_amount != null) and (#transac_amount > 0)
and (#transac_amount >= 9000) and (#transac_amount < 10000)
and {'CREDIT'}.contains(transaction.operationNature)
and {'11','10','400','401','403'}.contains(transaction.transactionCode.code)


// =============================================================
// VARIANT: Structuring with dynamic threshold per segment
// =============================================================
// Uses perCategoryScope for segment-aware thresholds

// ----- Segment-specific structuring threshold -----
structuring_threshold_pro = aggregate(
  query('transaction.amountNationalCurrency')
  .percentile(0.95)
  .backTo('YEAR', 1)
  .where(equal('transaction.transactionType', 'CREDIT'))
  .perCategoryScope({'Professionnels'})
)

// ----- Detection with dynamic threshold -----
(#structuring_count_7d != null) and (#structuring_count_7d >= 3)
and (#structuring_sum_7d != null)
and (#structuring_sum_7d >= #structuring_threshold_pro)
and {'CREDIT'}.contains(transaction.operationNature)


// =============================================================
// Testing & Validation
// =============================================================
//
// Step 1: Test the count assignment on a known customer:
//   execute_rule(
//     customerId=462,
//     rule="aggregate(query('transaction.amountNationalCurrency').count().backTo('DAY', 7).where(and(equal('transaction.transactionType', 'CREDIT'), and(greaterOrEqual('transaction.amountNationalCurrency', 9000), less('transaction.amountNationalCurrency', 10000)))))",
//     operationId=0, transactionId=0, contractId=0
//   )
//
// Step 2: Backtest the full detection rule:
//   backtest_rule(
//     rule="the_boolean_rule_above",
//     entityType="AmlTransaction",
//     startDate="2025-01-01",
//     endDate="2025-12-31",
//     sampleSize=1000,
//     includeDetails=true
//   )
//
// Step 3: Optimize the threshold statistically:
//   optimize_thresholds(
//     daysBack=365,
//     minSamples=100,
//     transactionType="CREDIT",
//     isCash=false
//   )
//
// Step 4: Validate across segments:
//   analyze_all_segments_cohesion(sampleSize=200, daysBack=365)
