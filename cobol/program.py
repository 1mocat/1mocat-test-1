#!/usr/bin/env python3
"""
Re-implementation of the COBOL program BOOKFORUM (cobol/src/program.cbl).

Reads a transaction request from src/INPUT.DAT and, if valid,
updates data/ACCOUNTS.DAT, data/BOOKS.DAT and appends to data/TRANSACTIONS.DAT.

Designed to be run from the cobol/ directory so relative paths match the COBOL.
"""

import os
import sys

# Fixed record layouts (matching COBOL PIC clauses)
# ACCOUNT-RECORD: X(4) + X(20) + 9(10) = 34
ACCOUNT_LEN = 34
ACCOUNT_ID = slice(0, 4)
ACCOUNT_NAME = slice(4, 24)
ACCOUNT_BALANCE = slice(24, 34)

# BOOK-RECORD: X(4) + X(20) + X(4) = 28
BOOK_LEN = 28
BOOK_ID = slice(0, 4)
BOOK_TITLE = slice(4, 24)
BOOK_OWNER = slice(24, 28)

# TRANSACTION-RECORD: X(4) + 9(10) + X(4) + X(4) = 22
TRANS_LEN = 22
TRANS_BOOK = slice(0, 4)
TRANS_AMOUNT = slice(4, 14)
TRANS_SELLER = slice(14, 18)
TRANS_BUYER = slice(18, 22)

# INPUT-RECORD: X(4) + X(4) + X(4) + 9(10) = 22
INPUT_LEN = 22
INPUT_BUYER = slice(0, 4)
INPUT_SELLER = slice(4, 8)
INPUT_BOOK = slice(8, 12)
INPUT_AMOUNT = slice(12, 22)


def read_fixed_file(path, record_len):
    """Read a sequential fixed-length file into a list of records.
    Short last record is padded with spaces (GnuCOBOL default behaviour).
    """
    if not os.path.exists(path):
        return []
    with open(path, "rb") as f:
        data = f.read()
    records = []
    i = 0
    while i < len(data):
        chunk = data[i:i + record_len]
        if len(chunk) < record_len:
            chunk = chunk + b" " * (record_len - len(chunk))
        records.append(chunk)
        i += record_len
    return records


def write_fixed_file(path, records):
    """Write records back as a concatenated fixed-length file."""
    with open(path, "wb") as f:
        for rec in records:
            f.write(rec)


def parse_amount(amount_bytes):
    """Convert a PIC 9 field (possibly space-padded) to an integer.
    Takes the leading digit characters, matching typical COBOL numeric move.
    """
    s = amount_bytes.decode("ascii", errors="replace").rstrip()
    digits = "".join(c for c in s if c.isdigit())
    return int(digits) if digits else 0


def format_balance(value):
    """Format an integer balance as PIC 9(10) zero-padded."""
    # Clamp to 10 digits; COBOL would typically truncate or error, but we keep non-negative for safety
    if value < 0:
        value = 0
    return f"{value:010d}".encode("ascii")


def main():
    # Paths relative to current working directory (expected to be cobol/)
    input_path = "src/INPUT.DAT"
    accounts_path = "data/ACCOUNTS.DAT"
    books_path = "data/BOOKS.DAT"
    transactions_path = "data/TRANSACTIONS.DAT"

    # ---- Read input ----
    input_records = read_fixed_file(input_path, INPUT_LEN)
    if not input_records:
        print("Error: Input file is empty")
        return

    rec = input_records[0]
    buyer_id = rec[INPUT_BUYER]
    seller_id = rec[INPUT_SELLER]
    book_id = rec[INPUT_BOOK]
    amount = parse_amount(rec[INPUT_AMOUNT])

    # ---- Validate users and book ----
    buyer_found = False
    seller_found = False
    book_found = False
    valid_owner = False

    accounts = read_fixed_file(accounts_path, ACCOUNT_LEN)
    for acc in accounts:
        if acc[ACCOUNT_ID] == buyer_id:
            buyer_found = True
        if acc[ACCOUNT_ID] == seller_id:
            seller_found = True

    books = read_fixed_file(books_path, BOOK_LEN)
    for bk in books:
        if bk[BOOK_ID] == book_id:
            book_found = True
            if bk[BOOK_OWNER] == seller_id:
                valid_owner = True

    print(" ")  # matches the DISPLAY " " in VALIDATE-USERS-AND-BOOK

    if not (buyer_found and seller_found and book_found and valid_owner):
        print("Transaction failed due to validation errors")
        return

    # ---- Process transaction ----
    # Update accounts (buyer -= amount, seller += amount)
    for i, acc in enumerate(accounts):
        if acc[ACCOUNT_ID] == buyer_id:
            bal = int(acc[ACCOUNT_BALANCE].decode("ascii") or "0")
            bal -= amount
            accounts[i] = acc[:ACCOUNT_BALANCE.start] + format_balance(bal)
        if acc[ACCOUNT_ID] == seller_id:
            bal = int(acc[ACCOUNT_BALANCE].decode("ascii") or "0")
            bal += amount
            accounts[i] = acc[:ACCOUNT_BALANCE.start] + format_balance(bal)

    write_fixed_file(accounts_path, accounts)

    # Update book owner
    for i, bk in enumerate(books):
        if bk[BOOK_ID] == book_id:
            books[i] = bk[:BOOK_OWNER.start] + buyer_id
    write_fixed_file(books_path, books)

    # Append transaction
    amount_str = f"{amount:010d}".encode("ascii")
    new_trans = book_id + amount_str + seller_id + buyer_id
    with open(transactions_path, "ab") as f:
        f.write(new_trans)

    print("Transaction completed successfully")


if __name__ == "__main__":
    main()
