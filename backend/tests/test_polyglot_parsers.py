from __future__ import annotations

from app.ingestion.java_parser import parse_file_to_chunks


COBOL_SAMPLE = """       IDENTIFICATION DIVISION.
       PROGRAM-ID. SWIFTPOST.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 WS-AMT PIC 9(9)V99.
       PROCEDURE DIVISION.
       VALIDATE-ACCT.
           IF WS-AMT = 0
              DISPLAY "ERR_ZERO_AMT"
           END-IF.
       POST-LEDGER.
           DISPLAY "POSTED".
"""

PYTHON_SAMPLE = """class SettlementEngine:
    def validate_iban(self, iban: str) -> bool:
        return bool(iban and len(iban) >= 15)

def compute_fee(amount: float) -> float:
    return round(amount * 0.0015, 2)
"""

CSHARP_SAMPLE = """public class WireValidator {
    public bool ValidateSwift(string bic) {
        if (string.IsNullOrEmpty(bic)) {
            return false;
        }
        return bic.Length == 8 || bic.Length == 11;
    }
}
"""


def test_cobol_python_and_csharp_parsers() -> None:
    cbl_chunks = parse_file_to_chunks(COBOL_SAMPLE, "src/SWIFTPOST.cbl", ".cbl")
    cbl_names = [c["symbol_name"] for c in cbl_chunks]
    assert "SWIFTPOST.VALIDATE-ACCT" in cbl_names
    assert "SWIFTPOST.POST-LEDGER" in cbl_names

    py_chunks = parse_file_to_chunks(PYTHON_SAMPLE, "src/engine.py", ".py")
    py_names = [c["symbol_name"] for c in py_chunks]
    assert "SettlementEngine.validate_iban" in py_names
    assert "compute_fee" in py_names

    cs_chunks = parse_file_to_chunks(CSHARP_SAMPLE, "src/WireValidator.cs", ".cs")
    cs_names = [c["symbol_name"] for c in cs_chunks]
    assert "ValidateSwift" in cs_names
