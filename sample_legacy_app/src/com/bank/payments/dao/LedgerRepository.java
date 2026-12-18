package com.bank.payments.dao;

import org.springframework.stereotype.Repository;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import javax.sql.DataSource;

@Repository
public class LedgerRepository {

    private final DataSource dataSource;

    public LedgerRepository(DataSource dataSource) {
        this.dataSource = dataSource;
    }

    public String findSettlementStatus(String batchRef) throws SQLException {
        String sql = "SELECT STATUS_CODE FROM T_SETTLEMENT_LEDGER WHERE BATCH_REF = ?";
        try (Connection conn = dataSource.getConnection();
             PreparedStatement ps = conn.prepareStatement(sql)) {
            ps.setString(1, batchRef);
            try (ResultSet rs = ps.executeQuery()) {
                return rs.next() ? rs.getString("STATUS_CODE") : "NOT_FOUND";
            }
        }
    }
}
