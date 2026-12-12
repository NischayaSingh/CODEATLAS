package com.atlasbank.api;

import com.atlasbank.service.TransferService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import java.math.BigDecimal;

@RestController
@RequestMapping("/api/transfers")
public class TransferController {
    private final TransferService transfers;

    public TransferController(TransferService transfers) {
        this.transfers = transfers;
    }

    @PostMapping("/")
    public String submit(long from, long to, BigDecimal amount) {
        return transfers.transfer(from, to, amount);
    }

    @GetMapping("/balance")
    public BigDecimal balance(long account) {
        return transfers.balanceOf(account);
    }
}
