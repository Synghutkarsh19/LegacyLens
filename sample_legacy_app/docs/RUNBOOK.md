# Core Settlement Service — Operations & Troubleshooting Runbook

## Overview
`SettlementBatchService`, `FeeCalculator`, and `LedgerRepository` handle end-of-day SWIFT and ISO-8583 settlement postings.

## Known Error Codes & Legacy Quirks

### `NullPointerException` in `SettlementBatchService.processSettlement`
- **Symptom:** `java.lang.NullPointerException: Cannot invoke "String.trim()" because "currencyCode" is null`
- **Legacy Context:** Upstream ISO-8583 bridge messages omit field 49 (`currencyCode`) for domestic USD batch legs.
- **Recommended Fix:** Default `currencyCode` to `"USD"` when `currencyCode == null || currencyCode.isBlank()` before calling `.trim().toUpperCase()`.

### `ArithmeticException: Non-terminating decimal expansion` in `FeeCalculator.splitProcessingFee`
- **Symptom:** `java.lang.ArithmeticException: Non-terminating decimal expansion; no exact representable decimal result.`
- **Legacy Context:** `BigDecimal.divide(BigDecimal)` fails whenever `splitLegs` is 3, 6, 7, etc.
- **Recommended Fix:** Use `totalFee.divide(BigDecimal.valueOf(splitLegs), 2, RoundingMode.HALF_UP)`.

### `ORA-00942: table or view does not exist` in `LedgerRepository`
- **Symptom:** Query against `T_SETTLEMENT_LEDGER` fails when connected to a non-default Oracle schema.
- **Recommended Fix:** Ensure `ledger.schema=CORE_SETTLEMENT` is applied on the datasource session or qualify `CORE_SETTLEMENT.T_SETTLEMENT_LEDGER`.

### `ERR_WIRE_LIMIT_EXCEEDED`
- Single wires over `$2,500,000.00` must be routed through `HighValueApprovalWorkflow` instead of batch settlement.
