package com.atlasbank.data;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class AuditLog {
    private final JdbcTemplate jdbc;

    public AuditLog(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public void record(long account, String outcome) {
        jdbc.update("INSERT INTO AUDIT_LOG (account_id, outcome) VALUES (?, ?)", account, outcome);
    }
}
