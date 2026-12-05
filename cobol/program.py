#!/usr/bin/env python3
"""Reimplementation of src/program.cbl for GnuCOBOL 3.

Run from the cobol/ directory (or any directory that contains data/ and src/).
Reads src/INPUT.DAT and updates data/ACCOUNTS.DAT, data/BOOKS.DAT, and
data/TRANSACTIONS.DAT the same way GnuCOBOL 3.1 record-sequential I/O does.
"""

from __future__ import annotations

import sys
from pathlib import Path

MASK64 = (1 << 64) - 1

ACCT_LEN = 34
BOOK_LEN = 28
IN_LEN = 22

# ASSIGN names as they appear in libcob diagnostics.
INPUT_ASSIGN = "src/INPUT.DAT"
ACCOUNTS_ASSIGN = "data/ACCOUNTS.DAT"
BOOKS_ASSIGN = "data/BOOKS.DAT"
TRANS_ASSIGN = "data/TRANSACTIONS.DAT"


def project_root() -> Path:
    """Directory that holds data/ and src/, matching COBOL's relative ASSIGN."""
    cwd = Path.cwd()
    if (cwd / "data").is_dir() or (cwd / "src").is_dir():
        return cwd
    return Path(__file__).resolve().parent


def _assign_dir(assign: str) -> str:
    return assign.split("/", 1)[0]


def file_missing(select_name: str, assign: str) -> None:
    folder = _assign_dir(assign)
    sys.stderr.write(
        "libcob: error: file does not exist (status = 35) "
        f"for file {select_name} ('{folder}' => {assign})\n"
    )
    sys.exit(1)


def read_not_done(select_name: str, assign: str) -> None:
    """GnuCOBOL aborts a REWRITE that has no current full record."""
    folder = _assign_dir(assign)
    sys.stderr.write(
        "libcob: error: READ must be executed first (status = 43) "
        f"for file {select_name} ('{folder}' => {assign})\n"
    )
    sys.stderr.write(
        f"libcob: warning: implicit CLOSE of {select_name} ('{assign}')\n"
    )
    sys.exit(1)


def iter_records(data: bytes, rec_len: int):
    """Fixed-length sequential reads.

    The record buffer starts as NUL. A full read replaces it. A short read at
    EOF copies only the bytes that exist and leaves the rest of the previous
    buffer in place (GnuCOBOL status 04). The first short read therefore looks
    NUL-padded; a later short read overlays the tail of the prior record.
    """
    buffer = bytearray(rec_len)
    offset = 0
    total = len(data)
    while offset < total:
        take = min(rec_len, total - offset)
        buffer[:take] = data[offset : offset + take]
        short = take < rec_len
        yield bytes(buffer), short
        if short:
            return
        offset += rec_len


def display_mpz(data: bytes) -> int:
    """GnuCOBOL 3.1.2 numeric DISPLAY to integer (cob_decimal_set_display).

    The result is the unscaled mpz. The field's scale is applied by the caller.
    A leading 0x00 is -10**len and a leading 0xFF is +10**len. Otherwise each
    byte contributes (byte - ord('0')), accumulated in an unsigned 64-bit
    register, after skipping leading bytes whose low nibble is zero.
    """
    if not data:
        return 0
    if data[0] == 255:
        return 10 ** len(data)
    if data[0] == 0:
        return -(10 ** len(data))

    index = 0
    size = len(data)
    while size > 1 and (data[index] & 0x0F) == 0:
        index += 1
        size -= 1

    number = 0
    for pos in range(size):
        if number:
            number = (number * 10) & MASK64
        number = (number + (data[index + pos] - 48)) & MASK64
    return number


def apply_amount(balance: bytes, amount: bytes, subtract: bool) -> bytes:
    """SUBTRACT/ADD WS-AMOUNT (9(10)V99) from/to a PIC 9(10) balance.

    No ROUNDED phrase and no ON SIZE ERROR: truncate toward zero, take the
    absolute value (unsigned PIC 9), and keep the low-order 10 digits.
    """
    bal = display_mpz(balance) * 100
    amt = display_mpz(amount)
    result = bal - amt if subtract else bal + amt
    if result < 0:
        result = -result
    result //= 100
    text = str(result)
    if len(text) > 10:
        text = text[-10:]
    else:
        text = text.zfill(10)
    return text.encode("ascii")


def to_ws_amount(amount: bytes) -> bytes:
    """MOVE PIC 9(10) TO PIC 9(10)V99 (store_common_region).

    NUL and space become '0'. The two implied decimal digits are '0'.
    Every other byte is copied unchanged.
    """
    stored = bytearray(b"0" * 12)
    for index, byte in enumerate(amount):
        if byte not in (0, 32):
            stored[index] = byte
    return bytes(stored)


def update_sequential(path: Path, rec_len: int, select_name: str, assign: str, transform):
    """Apply REWRITE the way GnuCOBOL does for fixed sequential files.

    transform(record) -> (new_record, kind) where kind is "none", "single",
    or "double". A second REWRITE without another READ, and any REWRITE of a
    short final record, are fatal status 43. Earlier successful rewrites stay
    on disk.
    """
    original = path.read_bytes()
    updated = bytearray(original)
    buffer = bytearray(rec_len)
    changed = False
    offset = 0
    total = len(original)
    while offset < total:
        take = min(rec_len, total - offset)
        buffer[:take] = original[offset : offset + take]
        short = take < rec_len
        new_record, kind = transform(bytes(buffer))
        if kind != "none":
            if short or kind == "double":
                if kind == "double" and not short:
                    updated[offset : offset + rec_len] = new_record
                    buffer[:] = new_record
                    changed = True
                if changed:
                    path.write_bytes(updated)
                read_not_done(select_name, assign)
            updated[offset : offset + rec_len] = new_record
            buffer[:] = new_record
            changed = True
        if short:
            break
        offset += rec_len
    if changed:
        path.write_bytes(updated)


def account_transform(buyer: bytes, seller: bytes, ws_amount: bytes):
    def transform(record: bytes):
        account_id = record[:4]
        balance = record[24:34]
        if account_id == buyer and account_id == seller:
            # SUBTRACT rewrites successfully; the following ADD's REWRITE
            # is rejected because no new READ happened.
            balance = apply_amount(balance, ws_amount, subtract=True)
            return record[:24] + balance, "double"
        if account_id == buyer:
            balance = apply_amount(balance, ws_amount, subtract=True)
            return record[:24] + balance, "single"
        if account_id == seller:
            balance = apply_amount(balance, ws_amount, subtract=False)
            return record[:24] + balance, "single"
        return record, "none"

    return transform


def book_transform(book_id: bytes, buyer: bytes):
    def transform(record: bytes):
        if record[:4] == book_id:
            return record[:24] + buyer, "single"
        return record, "none"

    return transform


def require_file(path: Path, select_name: str, assign: str) -> None:
    if not path.is_file():
        file_missing(select_name, assign)


def main() -> None:
    root = project_root()
    input_path = root / "src" / "INPUT.DAT"
    accounts_path = root / "data" / "ACCOUNTS.DAT"
    books_path = root / "data" / "BOOKS.DAT"
    trans_path = root / "data" / "TRANSACTIONS.DAT"

    require_file(input_path, "INPUT-FILE", INPUT_ASSIGN)
    incoming = input_path.read_bytes()
    if not incoming:
        sys.stdout.write("Error: Input file is empty\n")
        sys.stderr.write(
            "libcob: warning: implicit CLOSE of INPUT-FILE ('src/INPUT.DAT')\n"
        )
        return

    raw = incoming[:IN_LEN]
    if len(raw) < IN_LEN:
        raw = raw + bytes(IN_LEN - len(raw))
    buyer = raw[0:4]
    seller = raw[4:8]
    book_id = raw[8:12]
    ws_amount = to_ws_amount(raw[12:22])

    require_file(accounts_path, "ACCOUNTS-FILE", ACCOUNTS_ASSIGN)
    account_bytes = accounts_path.read_bytes()
    require_file(books_path, "BOOKS-FILE", BOOKS_ASSIGN)
    book_bytes = books_path.read_bytes()

    buyer_found = False
    seller_found = False
    for record, _short in iter_records(account_bytes, ACCT_LEN):
        if record[:4] == buyer:
            buyer_found = True
        if record[:4] == seller:
            seller_found = True

    book_found = False
    valid_owner = False
    for record, _short in iter_records(book_bytes, BOOK_LEN):
        if record[:4] == book_id:
            book_found = True
            if record[24:28] == seller:
                valid_owner = True

    sys.stdout.write(" \n")
    sys.stdout.flush()
    if not (buyer_found and seller_found and book_found and valid_owner):
        sys.stdout.write("Transaction failed due to validation errors\n")
        return

    update_sequential(
        accounts_path,
        ACCT_LEN,
        "ACCOUNTS-FILE",
        ACCOUNTS_ASSIGN,
        account_transform(buyer, seller, ws_amount),
    )
    update_sequential(
        books_path,
        BOOK_LEN,
        "BOOKS-FILE",
        BOOKS_ASSIGN,
        book_transform(book_id, buyer),
    )

    require_file(trans_path, "TRANSACTIONS-FILE", TRANS_ASSIGN)
    with trans_path.open("ab") as handle:
        handle.write(book_id + ws_amount[:10] + seller + buyer)
    sys.stdout.write("Transaction completed successfully\n")


if __name__ == "__main__":
    main()
