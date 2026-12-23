// Scenario: SCN-999 - Broken parens
aggregate(
  query('transaction.amountNationalCurrency')
  .sum()
  .backTo('WEEK', 1)
  .where(
    equal('transaction.is_cash', true)
  )
