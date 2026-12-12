package com.atlasbank.service;

import com.atlasbank.data.Account;
import com.atlasbank.data.AccountRepository;
import com.atlasbank.data.AuditLog;
import org.springframework.stereotype.Service;
import java.math.BigDecimal;

@Service
public class TransferService {
    private final AccountRepository accounts;
    private final FraudCheck fraud;
    private final AuditLog audit;

    public TransferService(AccountRepository accounts, FraudCheck fraud, AuditLog audit) {
        this.accounts = accounts;
        this.fraud = fraud;
        this.audit = audit;
    }

    public String transfer(long from, long to, BigDecimal amount) {
        if (amount.signum() <= 0) {
            throw new IllegalArgumentException("Amount must be positive");
        }
        Account source = accounts.findById(from);
        if (source.getBalance().compareTo(amount) < 0) {
            audit.record(from, "INSUFFICIENT_FUNDS");
            return "DECLINED";
        }
        if (fraud.isSuspicious(source, amount)) {
            audit.record(from, "FLAGGED");
            return "REVIEW";
        }
        Account target = accounts.findById(to);
        BigDecimal fee = calculateFee(amount);
        source.debit(amount.add(fee));
        target.credit(amount);
        accounts.save(source);
        accounts.save(target);
        audit.record(from, "TRANSFERRED");
        return "OK";
    }

    public BigDecimal balanceOf(long account) {
        return accounts.findById(account).getBalance();
    }

    private BigDecimal calculateFee(BigDecimal amount) {
        BigDecimal fee = amount.multiply(new BigDecimal("0.002"));
        return fee.min(new BigDecimal("25.00"));
    }
}
