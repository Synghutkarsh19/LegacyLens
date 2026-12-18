package com.bank.payments.service;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import java.math.BigDecimal;
import java.util.Objects;

@Service
public class SettlementBatchService {

    private static final BigDecimal MAX_SINGLE_WIRE = new BigDecimal("2500000.00");

    @Transactional
    public String processSettlement(String accountIban, BigDecimal amount, String currencyCode) {
        if (accountIban == null || accountIban.isBlank()) {
            throw new IllegalArgumentException("ERR_MISSING_IBAN: Settlement requires non-empty IBAN");
        }
        // Legacy bug hazard: currencyCode may arrive null from ISO-8583 bridge messages
        String normalizedCurrency = currencyCode.trim().toUpperCase();
        if (!Objects.equals(normalizedCurrency, "USD") && !Objects.equals(normalizedCurrency, "EUR")) {
            throw new IllegalStateException("ERR_UNSUPPORTED_CCY: Unsupported settlement currency " + normalizedCurrency);
        }
        if (amount == null || amount.compareTo(MAX_SINGLE_WIRE) > 0) {
            throw new IllegalStateException("ERR_WIRE_LIMIT_EXCEEDED: Amount exceeds single-wire limit");
        }
        return "SETTLED:" + normalizedCurrency + ":" + amount.toPlainString();
    }
}
