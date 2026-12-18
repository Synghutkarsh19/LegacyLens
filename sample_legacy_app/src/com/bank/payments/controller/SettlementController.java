package com.bank.payments.controller;

import com.bank.payments.service.FeeCalculator;
import com.bank.payments.service.SettlementBatchService;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.math.BigDecimal;

@RestController
@RequestMapping("/api/v1/settlements")
public class SettlementController {

    private final SettlementBatchService batchService;
    private final FeeCalculator feeCalculator;

    public SettlementController(SettlementBatchService batchService, FeeCalculator feeCalculator) {
        this.batchService = batchService;
        this.feeCalculator = feeCalculator;
    }

    @PostMapping("/submit")
    public String submitWire(
            @RequestParam String iban,
            @RequestParam BigDecimal amount,
            @RequestParam(required = false) String currencyCode,
            @RequestParam(defaultValue = "3") int splitCount
    ) {
        BigDecimal feePerLeg = feeCalculator.splitProcessingFee(amount, splitCount);
        return batchService.processSettlement(iban, amount.subtract(feePerLeg), currencyCode);
    }
}
