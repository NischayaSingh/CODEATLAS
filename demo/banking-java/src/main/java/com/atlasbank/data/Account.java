package com.atlasbank.data;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.math.BigDecimal;

@Entity
@Table(name = "ACCOUNTS")
public class Account {
    @Id
    private Long id;
    private BigDecimal balance;
    private boolean dormant;

    public BigDecimal getBalance() {
        return balance;
    }

    public boolean isDormant() {
        return dormant;
    }

    public void debit(BigDecimal value) {
        balance = balance.subtract(value);
    }

    public void credit(BigDecimal value) {
        balance = balance.add(value);
    }
}
