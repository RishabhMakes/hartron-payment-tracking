#!/usr/bin/env python3
"""
Simple HTTP server for Hartron Dashboard
- Serves static files
- Handles CSV uploads
- Processes uploads and returns updated data

Run: python3 server.py [port]
Default port: 8080

No external dependencies - uses Python standard library only.
"""

import os
import re
import csv
import json
import sys
import io
import hashlib
from http.server import HTTPServer, SimpleHTTPRequestHandler
from datetime import datetime


def parse_multipart(fp, headers):
    """Parse multipart/form-data without the removed cgi module."""
    content_type = headers.get('Content-Type', '')
    content_length = int(headers.get('Content-Length', 0))

    boundary = None
    for part in content_type.split(';'):
        part = part.strip()
        if part.startswith('boundary='):
            boundary = part[9:].strip('"')
            break
    if not boundary:
        return {}

    body = fp.read(content_length)
    delimiter = ('--' + boundary).encode()

    class _Field:
        def __init__(self, filename, data):
            self.filename = filename
            self.file = io.BytesIO(data)

    fields = {}
    for chunk in body.split(delimiter)[1:]:
        if chunk.startswith(b'--'):
            break
        chunk = chunk.lstrip(b'\r\n')
        if b'\r\n\r\n' not in chunk:
            continue
        raw_headers, _, content = chunk.partition(b'\r\n\r\n')
        content = content.rstrip(b'\r\n')

        name = filename = None
        for line in raw_headers.decode('utf-8', errors='ignore').splitlines():
            if line.lower().startswith('content-disposition'):
                for item in line.split(';'):
                    item = item.strip()
                    if item.startswith('name='):
                        name = item[5:].strip('"')
                    elif item.startswith('filename='):
                        filename = item[9:].strip('"')
        if name:
            fields[name] = _Field(filename, content)
    return fields

# Configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_STATEMENTS_DIR = os.path.join(SCRIPT_DIR, "raw_statements")
DATA_FILE = os.path.join(SCRIPT_DIR, "hartron_data.json")
MARKDOWN_FILE = os.path.join(SCRIPT_DIR, "Hartron payments.md")

# Ensure directories exist
os.makedirs(RAW_STATEMENTS_DIR, exist_ok=True)

# Outgoing payees: key -> description substrings (upper case) that identify them.
# Checked in order; the first payee with a matching substring wins.
OUTGOING_PAYEES = {
    "agroha": ["HARTRON AGR"],
    "bhattu": ["HARTRON BHA"],
    # Agroha trainer, Rs. 20,000/month. The bank sometimes labels it "HARTON Agroha Tra".
    "bhawna": ["BHAWNA", "AGROHA TRA"],
}

# Month names for display
MONTH_NAMES = {
    1: "January", 2: "February", 3: "March", 4: "April",
    5: "May", 6: "June", 7: "July", 8: "August",
    9: "September", 10: "October", 11: "November", 12: "December"
}


def load_data():
    """Load existing data from JSON file."""
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, 'r') as f:
                data = json.load(f)
            if "transaction_hashes" not in data:
                data["transaction_hashes"] = {}
            ensure_outgoing(data)
            return data
        except:
            pass
    return ensure_outgoing({"months": {}, "transaction_hashes": {}, "grand_total": 0.0})


def ensure_outgoing(data):
    """Make sure every outgoing payee has a section in the data."""
    outgoing = data.setdefault("outgoing", {})
    for payee in OUTGOING_PAYEES:
        outgoing.setdefault(payee, {"months": {}, "grand_total": 0.0, "transaction_hashes": {}})
    return data


def save_data(data):
    """Save data to JSON file."""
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
    """Extract unique transaction ID from description.

    Outgoing NEFT refs differ between PNB export formats for the same transfer
    (e.g. PUNBN62026010652279989 vs 2026010652279989), so they are keyed on
    their last 10 digits.
    """
    match = re.search(r'NEFT_OUT:([A-Z0-9]+)', description)
    if match:
        digits = re.sub(r'\D', '', match.group(1))
        return digits[-10:] if len(digits) >= 10 else match.group(1)
    match = re.search(r'NEFT_IN:([A-Z0-9]+)', description)
    if match:
        return match.group(1)
    return description[:50].strip()


def create_transaction_hash(date, amount, description):
    """Create a unique hash for a transaction."""
    tx_id = extract_transaction_id(description)
    fingerprint = f"{date}|{amount:.2f}|{tx_id}"
    return hashlib.md5(fingerprint.encode()).hexdigest()


def parse_transaction_date(date_str):
    """Parse transaction date and return (month, year)."""
    try:
        match = re.match(r'(\d{2})-(\d{2})-(\d{4})', date_str)
        if match:
            day, month, year = match.groups()
            return int(month), int(year)
    except:
        pass
    return None, None


def extract_month_year(rows):
    """Extract month and year from statement period."""
    for row in rows[:20]:
        row_text = ','.join(str(cell) for cell in row)
        if 'Statement Period' in row_text:
            for cell in row:
                match = re.search(r'(\d{2})-(\d{2})-(\d{4})', str(cell))
                if match:
                    month = int(match.group(2))
                    year = int(match.group(3))
                    return month, year
    return None, None


def extract_statement_period(rows):
    """Extract the full statement period string."""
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
    """Extract HARYANA STATE ELEC payments from CSV."""
    payments = []
    statement_period = "Unknown Period"

    try:
        with open(csv_path, 'r', encoding='utf-8', errors='ignore') as f:
            reader = csv.reader(f)
            rows = list(reader)

            statement_period = extract_statement_period(rows)

            # Find header row
            header_row_idx = None
            for i, row in enumerate(rows):
                row_text = ','.join(str(cell).lower() for cell in row)
                if 'txn no' in row_text or 'description' in row_text:
                    header_row_idx = i
                    break

            if header_row_idx is None:
                return payments, statement_period

            # Determine column indices from header row
            header = [str(cell).strip().lower() for cell in rows[header_row_idx]]
            date_col = next((i for i, h in enumerate(header) if 'txn date' in h or 'date' in h), 3)
            desc_col = next((i for i, h in enumerate(header) if 'description' in h), 5)
            cr_col = next((i for i, h in enumerate(header) if 'cr amount' in h or 'cr. amount' in h), 10)

            # Process data rows
            for row in rows[header_row_idx + 1:]:
                if len(row) <= cr_col:
                    continue

                description = str(row[desc_col]) if len(row) > desc_col else ''

                if 'HARYANA STATE ELEC' in description.upper():
                    txn_date = str(row[date_col]) if len(row) > date_col else ''
                    cr_amount_str = str(row[cr_col]) if len(row) > cr_col else ''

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

    except Exception as e:
        print(f"Error processing {csv_path}: {e}")

    return payments, statement_period


def extract_outgoing_payments(csv_path):
    """Extract outgoing payments (see OUTGOING_PAYEES) from CSV."""
    payments = []
    try:
        with open(csv_path, 'r', encoding='utf-8', errors='ignore') as f:
            rows = list(csv.reader(f))

        header_row_idx = None
        for i, row in enumerate(rows):
            row_text = ','.join(str(cell).lower() for cell in row)
            if 'txn no' in row_text or 'description' in row_text:
                header_row_idx = i
                break

        if header_row_idx is None:
            return payments

        header = [str(cell).strip().lower() for cell in rows[header_row_idx]]
        date_col = next((i for i, h in enumerate(header) if 'txn date' in h or 'date' in h), 3)
        desc_col = next((i for i, h in enumerate(header) if 'description' in h), 5)
        dr_col = next((i for i, h in enumerate(header) if 'dr amount' in h or 'dr. amount' in h), 8)

        for row in rows[header_row_idx + 1:]:
            if len(row) <= dr_col:
                continue
            description = str(row[desc_col]) if len(row) > desc_col else ''
            desc_upper = description.upper()

            payee = next((key for key, needles in OUTGOING_PAYEES.items()
                          if any(n in desc_upper for n in needles)), None)
            if payee is None:
                continue

            txn_date = str(row[date_col]) if len(row) > date_col else ''
            amount = parse_amount(str(row[dr_col]))
            if amount > 0:
                tx_hash = create_transaction_hash(txn_date, amount, description.strip())
                month, year = parse_transaction_date(txn_date)
                payments.append({
                    'date': txn_date, 'amount': amount,
                    'desc': description.strip(), 'hash': tx_hash,
                    'month': month, 'year': year, 'payee': payee
                })

    except Exception as e:
        print(f"Error extracting outgoing from {csv_path}: {e}")
    return payments


def regenerate_markdown(data):
    """Regenerate the markdown file."""
    with open(MARKDOWN_FILE, 'w') as f:
        f.write("# Hartron (Haryana State Electricity) Payments Log\n\n")
        f.write("This file tracks payments received from Haryana State Electricity.\n\n")

        f.write("## Monthly Summary\n\n")
        f.write("| Month | Year | Amount (Rs.) | Transactions |\n")
        f.write("|-------|------|-------------:|:------------:|\n")

        sorted_keys = sorted(data["months"].keys(),
                           key=lambda x: (int(x.split('-')[1]), int(x.split('-')[0])))

        for key in sorted_keys:
            month_data = data["months"][key]
            month_num, year = key.split('-')
            month_name = MONTH_NAMES.get(int(month_num), month_num)
            f.write(f"| {month_name} | {year} | {month_data['total']:,.2f} | {month_data['count']} |\n")

        f.write(f"\n**Grand Total: Rs. {data['grand_total']:,.2f}**\n\n")
        f.write("---\n\n")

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
                    short_desc = payment['desc'][:50] + "..." if len(payment['desc']) > 50 else payment['desc']
                    f.write(f"| {payment['date']} | {payment['amount']:,.2f} | {short_desc} |\n")
                f.write(f"\n**Month Total: Rs. {month_data['total']:,.2f}**\n")

            f.write("\n---\n\n")


class HartronHandler(SimpleHTTPRequestHandler):
    """Custom handler with upload support."""

    def do_GET(self):
        """Handle GET requests."""
        if self.path == '/api/data':
            self.send_json_response(load_data())
        elif self.path == '/api/status':
            data = load_data()
            self.send_json_response({
                "status": "ok",
                "months_tracked": len(data.get("months", {})),
                "grand_total": data.get("grand_total", 0)
            })
        else:
            super().do_GET()

    def do_POST(self):
        """Handle POST requests (file upload)."""
        if self.path == '/api/upload':
            self.handle_upload()
        else:
            self.send_error(404, "Not Found")

    def handle_upload(self):
        """Process CSV file upload."""
        try:
            content_type = self.headers.get('Content-Type', '')

            if 'multipart/form-data' in content_type:
                form = parse_multipart(self.rfile, self.headers)

                if 'file' not in form:
                    self.send_json_response({"error": "No file provided"}, 400)
                    return

                file_item = form['file']
                if not file_item.filename:
                    self.send_json_response({"error": "No file selected"}, 400)
                    return

                filename = os.path.basename(file_item.filename)
                if not filename.lower().endswith('.csv'):
                    self.send_json_response({"error": "Only CSV files allowed"}, 400)
                    return

                # Save to raw_statements
                filepath = os.path.join(RAW_STATEMENTS_DIR, filename)
                with open(filepath, 'wb') as f:
                    f.write(file_item.file.read())

                print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Uploaded: {filename}")

                # Process the file
                result = self.process_csv(filepath, filename)
                self.send_json_response(result)
            else:
                self.send_json_response({"error": "Invalid content type"}, 400)

        except Exception as e:
            self.send_json_response({"error": str(e)}, 500)

    def process_csv(self, filepath, filename):
        """Process uploaded CSV with transaction-level deduplication."""
        incoming, statement_period = extract_hartron_payments(filepath)
        outgoing = extract_outgoing_payments(filepath)

        if not incoming and not outgoing:
            return {
                "success": False,
                "error": "No Hartron payments found in statement",
                "filename": filename
            }

        data = load_data()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        stats = {"new": 0, "dupes": 0}

        # --- Process incoming ---
        seen = set(data["transaction_hashes"].keys())
        for payment in incoming:
            if payment['month'] is None or not payment['hash']:
                continue
            if payment['hash'] in seen:
                stats["dupes"] += 1
                continue
            seen.add(payment['hash'])
            stats["new"] += 1
            month_key = f"{payment['month']:02d}-{payment['year']}"
            if month_key not in data["months"]:
                data["months"][month_key] = {
                    "total": 0.0, "count": 0, "period": statement_period,
                    "source_file": filename, "processed_at": now, "payments": []
                }
            data["months"][month_key]["payments"].append({
                "date": payment['date'], "amount": payment['amount'],
                "desc": payment['desc'], "hash": payment['hash']
            })
            data["months"][month_key]["total"] += payment['amount']
            data["months"][month_key]["count"] += 1
            data["transaction_hashes"][payment['hash']] = True

        data["grand_total"] = sum(m["total"] for m in data["months"].values())

        # --- Process outgoing (see OUTGOING_PAYEES) ---
        for payment in outgoing:
            if payment['month'] is None or not payment['hash']:
                continue
            payee = payment['payee']
            seen_out = set(data["outgoing"][payee]["transaction_hashes"].keys())
            if payment['hash'] in seen_out:
                stats["dupes"] += 1
                continue
            stats["new"] += 1
            month_key = f"{payment['month']:02d}-{payment['year']}"
            if month_key not in data["outgoing"][payee]["months"]:
                data["outgoing"][payee]["months"][month_key] = {
                    "total": 0.0, "count": 0, "period": statement_period,
                    "source_file": filename, "processed_at": now, "payments": []
                }
            data["outgoing"][payee]["months"][month_key]["payments"].append({
                "date": payment['date'], "amount": payment['amount'],
                "desc": payment['desc'], "hash": payment['hash']
            })
            data["outgoing"][payee]["months"][month_key]["total"] += payment['amount']
            data["outgoing"][payee]["months"][month_key]["count"] += 1
            data["outgoing"][payee]["transaction_hashes"][payment['hash']] = True

        for payee in OUTGOING_PAYEES:
            data["outgoing"][payee]["grand_total"] = sum(
                m["total"] for m in data["outgoing"][payee]["months"].values()
            )

        if stats["new"] == 0:
            return {
                "success": False,
                "error": f"All {stats['dupes']} transactions already processed",
                "duplicate": True, "filename": filename
            }

        save_data(data)
        regenerate_markdown(data)

        print(f"[{now}] Processed {filename}: {stats['new']} new, {stats['dupes']} duplicates")

        return {
            "success": True,
            "new_transactions": stats["new"],
            "duplicates_skipped": stats["dupes"],
            "grand_total": data["grand_total"],
            "filename": filename,
            "data": data
        }

    def send_json_response(self, data, status=200):
        """Send JSON response."""
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_OPTIONS(self):
        """Handle CORS preflight."""
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def log_message(self, format, *args):
        """Custom log format."""
        print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {args[0]}")


def run_server(port=8080):
    """Start the server."""
    os.chdir(SCRIPT_DIR)
    server = HTTPServer(('0.0.0.0', port), HartronHandler)
    print("=" * 50)
    print("Hartron Dashboard Server")
    print("=" * 50)
    print(f"Serving at: http://localhost:{port}")
    print(f"Dashboard:  http://localhost:{port}/hartron_dashboard.html")
    print(f"API Data:   http://localhost:{port}/api/data")
    print(f"Upload:     POST http://localhost:{port}/api/upload")
    print("=" * 50)
    print("Press Ctrl+C to stop\n")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
        server.shutdown()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    run_server(port)
