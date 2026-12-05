#!/usr/bin/env python3
"""
Re-implementation of the COBOL BOOKFORUM program.
Reads from src/INPUT.DAT and updates data/*.DAT files accordingly.
Designed to be run from the cobol/ directory.
"""

import os
from pathlib import Path

# Record layouts (fixed length, no delimiters)
ACCOUNT_LEN = 4 + 20 + 10  # 34
BOOK_LEN = 4 + 20 + 4      # 28
TRANS_LEN = 4 + 10 + 4 + 4 # 22
INPUT_LEN = 4 + 4 + 4 + 10 # 22

def read_fixed_records(path, record_len):
    """Read a sequential fixed-length file into list of byte records.
    Pads the last incomplete record with spaces if necessary.
    """
    data = Path(path).read_bytes()
    records = []
    for i in range(0, len(data), record_len):
        rec = data[i:i + record_len]
        if len(rec) < record_len:
            rec = rec.ljust(record_len, b' ')
        records.append(rec)
    return records

def write_fixed_records(path, records):
    """Write list of fixed-length records back to file."""
    data = b''.join(records)
    Path(path).write_bytes(data)

def main():
    # Ensure we are looking relative to cobol/ (script location or cwd)
    base = Path(__file__).parent
    input_path = base / "src" / "INPUT.DAT"
    accounts_path = base / "data" / "ACCOUNTS.DAT"
    books_path = base / "data" / "BOOKS.DAT"
    trans_path = base / "data" / "TRANSACTIONS.DAT"

    if not input_path.exists() or input_path.stat().st_size == 0:
        print("Error: Input file is empty")
        return

    # Read single input record
    input_data = input_path.read_bytes()
    if len(input_data) < INPUT_LEN:
        input_data = input_data.ljust(INPUT_LEN, b' ')
    else:
        input_data = input_data[:INPUT_LEN]

    buyer_id = input_data[0:4].decode('ascii').strip()
    seller_id = input_data[4:8].decode('ascii').strip()
    book_id = input_data[8:12].decode('ascii').strip()
    amount_str = input_data[12:22].decode('ascii').strip()
    try:
        amount = int(amount_str) if amount_str else 0
    except ValueError:
        amount = 0

    # Validation
    buyer_found = False
    seller_found = False
    book_found = False
    valid_owner = False

    # Check accounts
    if accounts_path.exists():
        accounts = read_fixed_records(accounts_path, ACCOUNT_LEN)
        for rec in accounts:
            acc_id = rec[0:4].decode('ascii').strip()
            if acc_id == buyer_id:
                buyer_found = True
            if acc_id == seller_id:
                seller_found = True

    # Check books
    if books_path.exists():
        books = read_fixed_records(books_path, BOOK_LEN)
        for rec in books:
            b_id = rec[0:4].decode('ascii').strip()
            owner = rec[24:28].decode('ascii').strip()
            if b_id == book_id:
                book_found = True
                if owner == seller_id:
                    valid_owner = True

    print(" ")  # Matches the DISPLAY " " in COBOL

    if not (buyer_found and seller_found and book_found and valid_owner):
        print("Transaction failed due to validation errors")
        return

    # Process transaction
    # Update accounts balances
    accounts = read_fixed_records(accounts_path, ACCOUNT_LEN)
    for i, rec in enumerate(accounts):
        acc_id = rec[0:4].decode('ascii').strip()
        if acc_id in (buyer_id, seller_id):
            balance_str = rec[24:34].decode('ascii').strip()
            balance = int(balance_str) if balance_str.isdigit() else 0
            if acc_id == buyer_id:
                balance -= amount
            if acc_id == seller_id:
                balance += amount
            # Ensure non-negative? COBOL doesn't check, but keep as is
            new_balance = f"{balance:010d}".encode('ascii')
            accounts[i] = rec[:24] + new_balance
    write_fixed_records(accounts_path, accounts)

    # Update book owner
    books = read_fixed_records(books_path, BOOK_LEN)
    for i, rec in enumerate(books):
        b_id = rec[0:4].decode('ascii').strip()
        if b_id == book_id:
            new_owner = buyer_id.ljust(4)[:4].encode('ascii')
            books[i] = rec[:24] + new_owner
    write_fixed_records(books_path, books)

    # Append transaction
    trans_amount = f"{amount:010d}".encode('ascii')
    new_trans = (
        book_id.ljust(4)[:4].encode('ascii') +
        trans_amount +
        seller_id.ljust(4)[:4].encode('ascii') +
        buyer_id.ljust(4)[:4].encode('ascii')
    )
    with open(trans_path, 'ab') as f:
        f.write(new_trans)

    print("Transaction completed successfully")

if __name__ == "__main__":
    main()
