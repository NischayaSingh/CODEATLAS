package com.atlasbank.service;

import com.atlasbank.data.Account;
import org.springframework.stereotype.Service;
import java.math.BigDecimal;

@Service
public class FraudCheck {
    private static final BigDecimal LIMIT = new BigDecimal("10000");

    public boolean isSuspicious(Account account, BigDecimal amount) {
        if (amount.compareTo(LIMIT) > 0) {
            return true;
        }
        return account.isDormant() && amount.compareTo(account.getBalance()) == 0;
    }
}
