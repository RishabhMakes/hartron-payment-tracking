#!/usr/bin/env python3
"""
Hartron Payment Watcher
Monitors a folder for new CSV bank statements and extracts
payments from Haryana State Electricity (Hartron).
Updates a running markdown file with monthly totals.

Duplicate Prevention: Transaction-level fingerprinting using MD5 hashes.
- Handles multi-month statements automatically
- Uses transaction date (not statement period)
- Fingerprint: date|amount|transaction_id
- O(1) hash lookup for fast deduplication
"""

import os
import re
import csv
import json
import time
import logging
import hashlib
from datetime import datetime
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# Configuration
WATCH_FOLDER = os.path.dirname(os.path.abspath(__file__))
MARKDOWN_FILE = os.path.join(WATCH_FOLDER, "Hartron payments.md")
LOG_FILE = os.path.join(WATCH_FOLDER, "hartron_watcher.log")
DATA_FILE = os.path.join(WATCH_FOLDER, "hartron_data.json")  # Stores monthly data
HTML_FILE = os.path.join(WATCH_FOLDER, "hartron_dashboard_standalone.html")  # Standalone dashboard

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Month names for display
MONTH_NAMES = {
    1: "January", 2: "February", 3: "March", 4: "April",
    5: "May", 6: "June", 7: "July", 8: "August",
    9: "September", 10: "October", 11: "November", 12: "December"
}


def load_data():
    """Load existing monthly data from JSON file."""
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, 'r') as f:
                data = json.load(f)
                # Ensure transaction_hashes exists (for backward compatibility)
                if "transaction_hashes" not in data:
                    data["transaction_hashes"] = {}
                return data
        except:
            pass
    return {"months": {}, "transaction_hashes": {}, "grand_total": 0.0}


def save_data(data):
    """Save monthly data to JSON file."""
    with open(DATA_FILE, 'w') as f:
        json.dump(data, f, indent=2)


def parse_amount(amount_str):
    """Convert amount string like '5,544.00' to float."""
    if not amount_str or amount_str.strip() == '':
        return 0.0
    cleaned = amount_str.replace(',', '').strip()
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def extract_transaction_id(description):
    """
    Extract unique transaction ID from description.
    Examples:
      NEFT_IN:33HDFCH00762336801HDFC0000240//... → 33HDFCH00762336801
      NEFT_OUT:PUNBN62026013058081504/... → PUNBN62026013058081504
    """
    # Match NEFT_IN: or NEFT_OUT: followed by alphanumeric ID
    match = re.search(r'NEFT_(?:IN|OUT):([A-Z0-9]+)', description)
    if match:
        return match.group(1)

    # Fallback: use first 50 chars of description if no NEFT ID found
    return description[:50].strip()


def create_transaction_hash(date, amount, description):
    """
    Create a unique hash for a transaction.
    Fingerprint: date|amount|transaction_id
    """
    tx_id = extract_transaction_id(description)
    fingerprint = f"{date}|{amount:.2f}|{tx_id}"
    return hashlib.md5(fingerprint.encode()).hexdigest()


def parse_transaction_date(date_str):
    """
    Parse transaction date and return (month, year).
    Expected format: DD-MM-YYYY
    """
    try:
        match = re.match(r'(\d{2})-(\d{2})-(\d{4})', date_str)
        if match:
            day, month, year = match.groups()
            return int(month), int(year)
    except:
        pass
    return None, None


def extract_month_year(rows):
    """Extract month and year from statement period (e.g., '01-01-2026 to 31-01-2026')."""
    for row in rows[:20]:
        row_text = ','.join(str(cell) for cell in row)
        if 'Statement Period' in row_text:
            # Look for dates in DD-MM-YYYY format
            for cell in row:
                match = re.search(r'(\d{2})-(\d{2})-(\d{4})', str(cell))
                if match:
                    month = int(match.group(2))
                    year = int(match.group(3))
                    return month, year
    return None, None


def extract_statement_period(rows):
    """Extract the full statement period string from the CSV header."""
    for row in rows[:20]:
        row_text = ','.join(str(cell) for cell in row)
        if 'Statement Period' in row_text:
            dates = []
            for cell in row:
                if cell and re.match(r'\d{2}-\d{2}-\d{4}', str(cell)):
                    dates.append(str(cell))
            if dates:
                return ' to '.join(dates)
    return "Unknown Period"


def extract_hartron_payments(csv_path):
    """
    Extract all HARYANA STATE ELEC payments from the CSV.
    Returns: list of payment dicts with date, amount, description, hash
    """
    payments = []
    statement_period = "Unknown Period"

    try:
        with open(csv_path, 'r', encoding='utf-8', errors='ignore') as f:
            reader = csv.reader(f)
            rows = list(reader)

            # Extract statement period (for logging only)
            statement_period = extract_statement_period(rows)

            # Find the header row
            header_row_idx = None
            for i, row in enumerate(rows):
                row_text = ','.join(str(cell).lower() for cell in row)
                if 'txn no' in row_text or 'description' in row_text:
                    header_row_idx = i
                    break

            if header_row_idx is None:
                logger.warning(f"Could not find header row in {csv_path}")
                return payments, statement_period

            # Process data rows
            for row in rows[header_row_idx + 1:]:
                if len(row) < 11:
                    continue

                description = str(row[5]) if len(row) > 5 else ''

                if 'HARYANA STATE ELEC' in description.upper():
                    txn_date = str(row[3]) if len(row) > 3 else ''
                    cr_amount_str = str(row[10]) if len(row) > 10 else ''

                    amount = parse_amount(cr_amount_str)
                    if amount > 0:
                        tx_hash = create_transaction_hash(txn_date, amount, description.strip())
                        month, year = parse_transaction_date(txn_date)

                        payments.append({
                            'date': txn_date,
                            'amount': amount,
                            'desc': description.strip(),
                            'hash': tx_hash,
                            'month': month,
                            'year': year
                        })
                        logger.info(f"Found Hartron payment: {txn_date} - Rs. {amount:,.2f}")

    except Exception as e:
        logger.error(f"Error processing {csv_path}: {e}")

    return payments, statement_period


def regenerate_markdown(data):
    """Regenerate the entire markdown file from stored data."""
    with open(MARKDOWN_FILE, 'w') as f:
        f.write("# Hartron (Haryana State Electricity) Payments Log\n\n")
        f.write("This file tracks payments received from Haryana State Electricity across bank statements.\n\n")

        # Monthly Summary Table
        f.write("## Monthly Summary\n\n")
        f.write("| Month | Year | Amount (Rs.) | Transactions |\n")
        f.write("|-------|------|-------------:|:------------:|\n")

        # Sort months by year then month
        sorted_keys = sorted(data["months"].keys(),
                           key=lambda x: (int(x.split('-')[1]), int(x.split('-')[0])))

        for key in sorted_keys:
            month_data = data["months"][key]
            month_num, year = key.split('-')
            month_name = MONTH_NAMES.get(int(month_num), month_num)
            f.write(f"| {month_name} | {year} | {month_data['total']:,.2f} | {month_data['count']} |\n")

        f.write(f"\n**Grand Total: Rs. {data['grand_total']:,.2f}**\n\n")
        f.write("---\n\n")

        # Detailed entries for each month
        f.write("## Detailed Transactions\n\n")

        for key in sorted_keys:
            month_data = data["months"][key]
            month_num, year = key.split('-')
            month_name = MONTH_NAMES.get(int(month_num), month_num)

            f.write(f"### {month_name} {year}\n")
            f.write(f"**Source:** {month_data['source_file']}\n")
            f.write(f"**Period:** {month_data['period']}\n")
            f.write(f"**Processed:** {month_data['processed_at']}\n\n")

            if month_data['payments']:
                f.write("| Date | Amount (Rs.) | Reference |\n")
                f.write("|------|-------------:|----------|\n")
                for payment in month_data['payments']:
                    # Extract transaction ID for cleaner display
                    tx_id = extract_transaction_id(payment['desc'])
                    short_desc = payment['desc'][:50] + "..." if len(payment['desc']) > 50 else payment['desc']
                    f.write(f"| {payment['date']} | {payment['amount']:,.2f} | {short_desc} |\n")
                f.write(f"\n**Month Total: Rs. {month_data['total']:,.2f}**\n")
            else:
                f.write("*No Hartron payments found in this statement.*\n")

            f.write("\n---\n\n")

    logger.info(f"Regenerated {MARKDOWN_FILE}")


def regenerate_html_dashboard(data):
    """Regenerate the standalone HTML dashboard."""
    try:
        from generate_dashboard import generate
        generate()
        logger.info(f"Regenerated {HTML_FILE}")
    except Exception as e:
        logger.warning(f"Could not regenerate HTML dashboard: {e}")


def process_csv(csv_path):
    """Process a single CSV file with transaction-level deduplication."""
    csv_filename = os.path.basename(csv_path)
    logger.info(f"Processing: {csv_filename}")

    payments, statement_period = extract_hartron_payments(csv_path)

    if not payments:
        logger.warning(f"No Hartron payments found in {csv_filename}")
        return False

    # Load existing data
    data = load_data()
    seen_hashes = set(data["transaction_hashes"].keys())

    # Track statistics
    new_transactions = []
    duplicates_skipped = 0
    similar_warnings = []

    # Check each transaction for duplicates
    for payment in payments:
        if payment['month'] is None or payment['year'] is None:
            logger.warning(f"Could not parse date for transaction: {payment['date']}")
            continue

        tx_hash = payment['hash']

        # Check for exact duplicate
        if tx_hash in seen_hashes:
            duplicates_skipped += 1
            logger.debug(f"Skipping duplicate: {payment['date']} - Rs. {payment['amount']:,.2f}")
            continue

        # Check for similar transactions (same date, close amount, ~1% difference)
        month_key = f"{payment['month']:02d}-{payment['year']}"
        if month_key in data["months"]:
            for existing in data["months"][month_key]["payments"]:
                if (existing['date'] == payment['date'] and
                    abs(existing['amount'] - payment['amount']) / max(existing['amount'], payment['amount']) < 0.01 and
                    existing['amount'] != payment['amount']):
                    similar_warnings.append({
                        'existing': existing,
                        'new': payment
                    })

        # This is a new transaction
        new_transactions.append(payment)
        seen_hashes.add(tx_hash)

    if not new_transactions and not similar_warnings:
        logger.info(f"All {len(payments)} transactions already processed. No new data added.")
        return False

    # Log similar transaction warnings
    for warning in similar_warnings:
        logger.warning(f"⚠️  Similar transactions detected (both will be added):")
        logger.warning(f"   Existing: {warning['existing']['date']} | Rs. {warning['existing']['amount']:,.2f}")
        logger.warning(f"   New:      {warning['new']['date']} | Rs. {warning['new']['amount']:,.2f}")

    # Group new transactions by month
    months_updated = {}
    for payment in new_transactions:
        month_key = f"{payment['month']:02d}-{payment['year']}"

        if month_key not in months_updated:
            # Get existing month data or create new
            if month_key in data["months"]:
                months_updated[month_key] = data["months"][month_key]
            else:
                months_updated[month_key] = {
                    "total": 0.0,
                    "count": 0,
                    "period": statement_period,
                    "source_file": csv_filename,
                    "processed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "payments": []
                }

        # Add transaction to month
        months_updated[month_key]["payments"].append({
            "date": payment['date'],
            "amount": payment['amount'],
            "desc": payment['desc'],
            "hash": payment['hash']
        })
        months_updated[month_key]["total"] += payment['amount']
        months_updated[month_key]["count"] += 1

        # Store hash in global index
        data["transaction_hashes"][payment['hash']] = True

    # Update data structure
    for month_key, month_data in months_updated.items():
        data["months"][month_key] = month_data

    # Update grand total
    data["grand_total"] = sum(m["total"] for m in data["months"].values())

    # Save data
    save_data(data)

    # Regenerate markdown
    regenerate_markdown(data)

    # Regenerate HTML dashboard
    regenerate_html_dashboard(data)

    # Log summary
    logger.info(f"Processed {csv_filename}:")
    logger.info(f"  New transactions: {len(new_transactions)}")
    logger.info(f"  Duplicates skipped: {duplicates_skipped}")
    logger.info(f"  Months updated: {', '.join(sorted(months_updated.keys()))}")
    logger.info(f"Grand Total: Rs. {data['grand_total']:,.2f}")

    return True


class CSVHandler(FileSystemEventHandler):
    """Handle new CSV files in the watched folder."""

    def __init__(self):
        self.processed_files = set()
        data = load_data()
        for month_data in data["months"].values():
            self.processed_files.add(month_data.get("source_file", ""))

    def on_created(self, event):
        if event.is_directory:
            return

        if event.src_path.lower().endswith('.csv'):
            time.sleep(1)  # Wait for file to be fully written
            filename = os.path.basename(event.src_path)
            if filename not in self.processed_files:
                if process_csv(event.src_path):
                    self.processed_files.add(filename)

    def on_moved(self, event):
        """Handle files moved into the folder."""
        if event.is_directory:
            return

        if event.dest_path.lower().endswith('.csv'):
            time.sleep(1)
            filename = os.path.basename(event.dest_path)
            if filename not in self.processed_files:
                if process_csv(event.dest_path):
                    self.processed_files.add(filename)


def main():
    """Main function to start the file watcher."""
    logger.info("=" * 60)
    logger.info("Starting Hartron Payment Watcher")
    logger.info(f"Watching folder: {WATCH_FOLDER}")
    logger.info(f"Markdown file: {MARKDOWN_FILE}")

    # Show current status
    data = load_data()
    if data["months"]:
        logger.info(f"Months tracked: {len(data['months'])}")
        logger.info(f"Grand Total: Rs. {data['grand_total']:,.2f}")
    else:
        logger.info("No months tracked yet.")

    logger.info("=" * 60)

    event_handler = CSVHandler()
    observer = Observer()
    observer.schedule(event_handler, WATCH_FOLDER, recursive=True)
    observer.start()

    logger.info("Watcher is running. Drop a CSV file to process it.")
    logger.info("Press Ctrl+C to stop.")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Stopping watcher...")
        observer.stop()

    observer.join()
    logger.info("Watcher stopped.")


if __name__ == "__main__":
    main()
