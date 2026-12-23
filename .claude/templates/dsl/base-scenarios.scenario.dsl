// Scenario: SCN-001 - Large Cash Transaction Detection
// Entity: CUSTOMER
// Description: Detect cumulative cash deposits exceeding threshold over a weekly period

// --- Assignment Rule (Type 0) ---
// Aggregates weekly cash deposit total
// Name: SCN-001_SUM_CASH_WEEKLY
aggregate(
  query('transaction.amountNationalCurrency')
  .abs()
  .sum()
  .backTo('WEEK', 1)
  .where(
    and(
      equal('transaction.is_cash', true),
      equal('transaction.field0', 'CREDIT')
    )
  )
)

// --- Monitoring Rule (Type 3) ---
// Triggers when weekly cash sum exceeds threshold
(#SCN001_SUM_CASH_WEEKLY != null)
and (#SCN001_SUM_CASH_WEEKLY > 0)
and (#SCN001_SUM_CASH_WEEKLY >= #MaxTotalAmount_Esp_CH_D)
