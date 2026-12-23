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
                # Ensure transaction_hashes exists (for backward compatibility)
                if "transaction_hashes" not in data:
                    data["transaction_hashes"] = {}
                return data
        except:
            pass
    return {"months": {}, "transaction_hashes": {}, "grand_total": 0.0}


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
    """Extract unique transaction ID from description."""
    match = re.search(r'NEFT_(?:IN|OUT):([A-Z0-9]+)', description)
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

    except Exception as e:
        print(f"Error processing {csv_path}: {e}")

    return payments, statement_period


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
        payments, statement_period = extract_hartron_payments(filepath)

        if not payments:
            return {
                "success": False,
                "error": "No Hartron payments found in statement",
                "filename": filename
            }

        data = load_data()
        seen_hashes = set(data["transaction_hashes"].keys())

        # Track statistics
        new_transactions = []
        duplicates_skipped = 0

        # Check each transaction for duplicates
        for payment in payments:
            if payment['month'] is None or payment['year'] is None:
                continue

            tx_hash = payment['hash']

            # Check for exact duplicate
            if tx_hash in seen_hashes:
                duplicates_skipped += 1
                continue

            # This is a new transaction
            new_transactions.append(payment)
            seen_hashes.add(tx_hash)

        if not new_transactions:
            return {
                "success": False,
                "error": f"All {len(payments)} transactions already processed",
                "duplicate": True,
                "filename": filename
            }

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
                        "source_file": filename,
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

        save_data(data)
        regenerate_markdown(data)

        total_added = sum(m["total"] for m in months_updated.values())
        months_list = ', '.join(sorted(months_updated.keys()))

        print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Processed {filename}: {len(new_transactions)} new, {duplicates_skipped} duplicates")

        return {
            "success": True,
            "new_transactions": len(new_transactions),
            "duplicates_skipped": duplicates_skipped,
            "months_updated": months_list,
            "total_added": total_added,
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
