# Hartron Payments Tracker

A system to automatically track and analyze payments received from **Haryana State Electricity (Hartron)** from bank statement CSVs.

## Features

- **Automatic CSV Processing** - Drop bank statement CSVs and payments are extracted automatically
- **Smart Duplicate Prevention** - Transaction-level fingerprinting with O(1) hash lookups
- **Multi-Month Support** - Process statements covering multiple months without errors
- **Web Dashboard** - Interactive HTML dashboard with filtering by month/year
- **File Upload** - Drag-and-drop CSV upload via the web interface
- **Multiple Output Formats** - JSON data store, Markdown report, and HTML dashboard
- **VPS Ready** - Designed to work with nginx reverse proxy

---

## Project Structure

```
HARTRON_analysis/
├── server.py                      # HTTP server with upload API
├── hartron_watcher.py             # File watcher for automatic processing
├── hartron_dashboard.html         # Web dashboard (server version with upload)
├── hartron_dashboard_standalone.html  # Standalone dashboard (no server needed)
├── generate_dashboard.py          # Regenerates standalone HTML from JSON
├── hartron_data.json              # Data store (all payment records)
├── Hartron payments.md            # Markdown report
├── hartron_watcher.log            # Processing logs
├── raw_statements/                # Uploaded CSV files are stored here
└── sample_data/                   # Sample CSV files for reference
```

---

## File Descriptions

| File | Purpose |
|------|---------|
| `server.py` | Python HTTP server that serves the dashboard and handles CSV uploads. No external dependencies (uses stdlib only). |
| `hartron_watcher.py` | Watches for new CSV files in the folder and processes them automatically. Good for local use. |
| `hartron_dashboard.html` | Main web dashboard with drag-and-drop upload. Requires `server.py` to be running. |
| `hartron_dashboard_standalone.html` | Self-contained dashboard with embedded data. Can be opened directly in browser. |
| `generate_dashboard.py` | Regenerates the standalone HTML dashboard from `hartron_data.json`. |
| `hartron_data.json` | JSON database storing all processed transactions with MD5 hash index for fast duplicate detection. |
| `Hartron payments.md` | Human-readable Markdown report with monthly summaries. |
| `raw_statements/` | All uploaded CSV files are saved here for backup/audit. |

---

## Quick Start

### Option 1: Web Server (Recommended for VPS)

```bash
cd HARTRON_analysis
python3 server.py 8080
```

Then open: `http://localhost:8080/hartron_dashboard.html`

- Upload CSVs via drag-and-drop on the dashboard
- Files are saved to `raw_statements/`
- Dashboard updates automatically after upload

### Option 2: File Watcher (Local Use)

```bash
cd HARTRON_analysis
python3 hartron_watcher.py
```

- Drop CSV files directly into the `HARTRON_analysis` folder
- Watcher detects and processes them automatically
- Open `hartron_dashboard_standalone.html` to view results

### Option 3: Manual Processing

```bash
cd HARTRON_analysis
python3 -c "from hartron_watcher import process_csv; process_csv('path/to/statement.csv')"
python3 generate_dashboard.py  # Update standalone HTML
```

---

## VPS Deployment with Nginx

### 1. Set Up the Server

```bash
# Copy files to your VPS
scp -r HARTRON_analysis/ user@your-vps:/var/www/hartron/

# SSH into VPS
ssh user@your-vps
cd /var/www/hartron
```

### 2. Create Systemd Service

Create `/etc/systemd/system/hartron.service`:

```ini
[Unit]
Description=Hartron Payment Dashboard Server
After=network.target

[Service]
Type=simple
User=www-data
WorkingDirectory=/var/www/hartron
ExecStart=/usr/bin/python3 /var/www/hartron/server.py 8080
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Enable and start:

```bash
sudo systemctl daemon-reload
sudo systemctl enable hartron
sudo systemctl start hartron
```

### 3. Configure Nginx

Add to your nginx config:

```nginx
server {
    listen 80;
    server_name hartron.yourdomain.com;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;

        # For file uploads
        client_max_body_size 10M;
    }
}
```

Reload nginx:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

---

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/hartron_dashboard.html` | GET | Main dashboard |
| `/api/data` | GET | Returns JSON data |
| `/api/upload` | POST | Upload CSV file (multipart/form-data) |
| `/api/status` | GET | Server status and stats |

### Upload Example (curl)

```bash
curl -X POST -F "file=@statement.csv" http://localhost:8080/api/upload
```

---

## CSV Format

The system expects Punjab National Bank statement CSVs with:

- Transaction rows with Date, Description, and Credit Amount columns
- Payments from "HARYANA STATE ELEC" in the description
- NEFT transaction references (for unique identification)

The parser automatically:
- Uses individual transaction dates (not statement period) for grouping
- Extracts NEFT transaction IDs from descriptions
- Parses credit amounts in Indian number format (e.g., `5,544.00`)
- Handles multi-month statements automatically

---

## Duplicate Handling

The system uses **transaction-level fingerprinting** for robust duplicate detection:

### How It Works

Each transaction gets a unique fingerprint: `date|amount|transaction_id`

```
Example:
Date: 28-01-2026
Amount: ₹4,250.00
Transaction ID: 33HDFCH00762336801 (from NEFT reference)

Fingerprint: "28-01-2026|4250.00|33HDFCH00762336801"
Hash: a3f2b9c1d4e5... (MD5)
```

### Benefits

✅ **Multi-month statements** - Process statements covering Jan-Feb-Mar without errors
✅ **Overlapping periods** - Upload Nov 15-Dec 15 and Dec 1-31 statements safely
✅ **Corrected statements** - Re-upload with fixes, only new transactions are added
✅ **Fast lookups** - O(1) hash checking, even with thousands of transactions
✅ **Smart detection** - Different amounts on same day are correctly kept as separate transactions

### Examples

**Scenario 1: Re-uploading the same statement**
```
Result: All transactions skipped (already processed)
```

**Scenario 2: Uploading corrected statement with one new transaction**
```
Original: 3 transactions, ₹50,000 total
Corrected: 4 transactions, ₹51,000 total

Result:
- 3 existing transactions skipped
- 1 new transaction added
- Total updated to ₹51,000
```

**Scenario 3: Overlapping multi-month statements**
```
Statement A: Nov 15 - Dec 15 (15 transactions)
Statement B: Dec 1 - Dec 31 (20 transactions)

Result:
- Nov 15-30 transactions → added
- Dec 1-15 transactions → skipped (duplicates from Statement A)
- Dec 16-31 transactions → added
- No duplicates, complete data for both months
```

### Similar Transaction Warnings

When transactions differ by <1% on the same date:
```
⚠️  Similar transactions detected (both will be added):
   Existing: 15-01-2026 | Rs. 5,544.00
   New:      15-01-2026 | Rs. 5,545.00
```

Both are added, but you're warned to check if one might be a correction.

---

## Data Structure

The `hartron_data.json` file uses this structure:

```json
{
  "months": {
    "01-2026": {
      "total": 38413.00,
      "count": 3,
      "period": "01-01-2026 to 31-01-2026",
      "source_file": "statement_jan2026.csv",
      "processed_at": "2026-01-15 10:30:00",
      "payments": [
        {
          "date": "28-01-2026",
          "amount": 4250.00,
          "desc": "NEFT_IN:33HDFCH00762336801.../HARYANA STATE ELEC",
          "hash": "a3f2b9c1d4e5"
        }
      ]
    }
  },
  "transaction_hashes": {
    "a3f2b9c1d4e5": true,
    "f6e7d8c9b0a1": true
  },
  "grand_total": 38413.00
}
```

**Key components:**
- `months` - Grouped transactions by MM-YYYY
- `transaction_hashes` - Fast lookup index for duplicate detection
- `grand_total` - Sum of all payments across all months

---

## Logs

Check `hartron_watcher.log` for processing history:

```bash
tail -f hartron_watcher.log
```

---

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "Could not parse date for transaction" | Transaction date is not in DD-MM-YYYY format |
| "All transactions already processed" | Every transaction in the CSV has already been uploaded |
| "No Hartron payments found" | CSV doesn't contain any transactions with "HARYANA STATE ELEC" in description |
| Dashboard shows error | Make sure `server.py` is running |
| Upload fails | Check file is `.csv` and under size limit |
| Similar transaction warning | Two transactions on same date differ by <1%, review manually to check if one is a correction |

---

## Maintenance

### Backup Data

```bash
cp hartron_data.json hartron_data.backup.json
```

### Reset All Data

```bash
rm hartron_data.json "Hartron payments.md"
# Re-run server or watcher
```

### View Service Logs (VPS)

```bash
sudo journalctl -u hartron -f
```
