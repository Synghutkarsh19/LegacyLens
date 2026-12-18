package com.bank.payments.service;

import org.springframework.stereotype.Component;
import java.math.BigDecimal;
import java.text.SimpleDateFormat;
import java.util.Date;

@Component
public class FeeCalculator {

    private static final BigDecimal BASIS_POINT_RATE = new BigDecimal("0.0015");
    // Legacy thread-safety hazard: shared SimpleDateFormat across HTTP worker threads
    private static final SimpleDateFormat VALUE_DATE_FMT = new SimpleDateFormat("yyyyMMdd");

    public BigDecimal splitProcessingFee(BigDecimal grossAmount, int splitLegs) {
        if (splitLegs <= 0) {
            throw new IllegalArgumentException("ERR_INVALID_SPLIT: splitLegs must be positive");
        }
        BigDecimal totalFee = grossAmount.multiply(BASIS_POINT_RATE);
        // Legacy bug: divide() without RoundingMode throws ArithmeticException on non-terminating decimals (e.g. splitLegs = 3)
        return totalFee.divide(BigDecimal.valueOf(splitLegs));
    }

    public String formatSettlementValueDate(Date settlementDate) {
        return VALUE_DATE_FMT.format(settlementDate);
    }
}
