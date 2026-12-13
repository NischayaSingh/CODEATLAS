"""Give the banking demo a Git history, so History has something to show.

The history is sample data, not a record of how this project was written. Five
commits build the service up, and the last one matches demo/banking-java
exactly. It is written to demo/history/banking-java, which Git ignores.
"""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "demo/banking-java"
TARGET = ROOT / "demo/history/banking-java"
PACKAGE = "src/main/java/com/atlasbank/"
SERVICE = PACKAGE + "service/TransferService.java"
CONTROLLER = PACKAGE + "api/TransferController.java"
ACCOUNT = PACKAGE + "data/Account.java"


def without(files, path, *changes):
    """A copy of the files with each (old, new) change made to one of them."""
    text = files[path]
    for old, new in changes:
        if old not in text:
            raise SystemExit(f"demo_history.py no longer matches {path}: {old!r}")
        text = text.replace(old, new, 1)
    return {**files, path: text}


def before_fraud_screening(files):
    files = without(
        files,
        SERVICE,
        ("    private final FraudCheck fraud;\n", ""),
        ("FraudCheck fraud, ", ""),
        ("        this.fraud = fraud;\n", ""),
        (
            (
                "        if (fraud.isSuspicious(source, amount)) {\n"
                '            audit.record(from, "FLAGGED");\n'
                '            return "REVIEW";\n'
                "        }\n"
            ),
            "",
        ),
    )
    files = without(
        files,
        ACCOUNT,
        ("    private boolean dormant;\n", ""),
        ("    public boolean isDormant() {\n        return dormant;\n    }\n\n", ""),
    )
    del files[PACKAGE + "service/FraudCheck.java"]
    return files


def before_fees(files):
    return without(
        files,
        SERVICE,
        ("        BigDecimal fee = calculateFee(amount);\n", ""),
        ("source.debit(amount.add(fee));", "source.debit(amount);"),
        (
            (
                "\n    private BigDecimal calculateFee(BigDecimal amount) {\n"
                '        BigDecimal fee = amount.multiply(new BigDecimal("0.002"));\n'
                '        return fee.min(new BigDecimal("25.00"));\n'
                "    }\n"
            ),
            "",
        ),
    )


def before_balance_enquiry(files):
    files = without(
        files,
        SERVICE,
        (
            (
                "\n    public BigDecimal balanceOf(long account) {\n"
                "        return accounts.findById(account).getBalance();\n"
                "    }\n"
            ),
            "",
        ),
    )
    return without(
        files,
        CONTROLLER,
        ("import org.springframework.web.bind.annotation.GetMapping;\n", ""),
        (
            (
                '\n    @GetMapping("/balance")\n'
                "    public BigDecimal balance(long account) {\n"
                "        return transfers.balanceOf(account);\n"
                "    }\n"
            ),
            "",
        ),
    )


def before_audit_trail(files):
    files = without(
        files,
        SERVICE,
        ("import com.atlasbank.data.AuditLog;\n", ""),
        ("    private final AuditLog audit;\n", ""),
        (", AuditLog audit", ""),
        ("        this.audit = audit;\n", ""),
        ('            audit.record(from, "INSUFFICIENT_FUNDS");\n', ""),
        ('        audit.record(from, "TRANSFERRED");\n', ""),
    )
    del files[PACKAGE + "data/AuditLog.java"]
    return files


def versions():
    """(date, message, files) for each commit, oldest first."""
    today = {
        str(p.relative_to(SOURCE)): p.read_text()
        for p in sorted(SOURCE.rglob("*.java"))
    }
    screened = before_fraud_screening(today)
    free = before_fees(screened)
    silent = before_balance_enquiry(free)
    first = before_audit_trail(silent)
    return [
        ("2026-10-05T10:00:00", "Add money transfers between accounts", first),
        ("2026-10-19T15:30:00", "Keep an audit trail of every transfer", silent),
        ("2026-11-02T11:15:00", "Add a balance enquiry", free),
        ("2026-11-16T09:45:00", "Charge a transfer fee, capped at 25", screened),
        ("2026-11-30T16:20:00", "Screen suspicious transfers before paying", today),
    ]


def git(*args, date=None):
    env = {**os.environ}
    for role in ("AUTHOR", "COMMITTER"):
        env[f"GIT_{role}_NAME"] = "AtlasBank sample"
        env[f"GIT_{role}_EMAIL"] = "sample@atlasbank.example"
        if date:
            env[f"GIT_{role}_DATE"] = date
    subprocess.run(
        ["git", "-C", str(TARGET), "-c", "commit.gpgsign=false", *args],
        check=True,
        capture_output=True,
        env=env,
    )


def build():
    """Write the sample repository afresh and return its folder."""
    history = versions()
    shutil.rmtree(TARGET, ignore_errors=True)
    TARGET.mkdir(parents=True)
    git("init", "--quiet")
    for date, message, files in history:
        shutil.rmtree(TARGET / "src", ignore_errors=True)
        for name, text in files.items():
            path = TARGET / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        git("add", "--all")
        git("commit", "--quiet", "--no-verify", "-m", message, date=date)
    return TARGET.relative_to(ROOT)


if __name__ == "__main__":
    print(build())
