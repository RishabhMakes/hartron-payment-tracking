# Hartron Payments Tracker

A system to automatically track and analyze payments received from **Haryana State Electricity (Hartron)** from bank statement CSVs.

## Features

- **Automatic CSV Processing** - Drop bank statement CSVs and payments are extracted automatically
- **Duplicate Prevention** - Tracks by month/year to prevent reprocessing the same period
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
| `hartron_data.json` | JSON database storing all processed months and payment details. |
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

- Statement period in header rows (format: `DD-MM-YYYY`)
- Transaction rows with columns including Description and Credit Amount
- Payments from "HARYANA STATE ELEC" in the description

The parser automatically detects:
- Statement month/year from the period
- NEFT_IN transactions containing "HARYANA STATE ELEC"
- Credit amounts in Indian number format (e.g., `5,544.00`)

---

## Duplicate Handling

The system tracks processed months by `MM-YYYY` key:

- If January 2026 is already processed, uploading another January 2026 statement will be rejected
- This prevents double-counting even if the CSV filename is different
- To reprocess a month, manually delete it from `hartron_data.json`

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
| "Could not determine month/year" | CSV doesn't have valid statement period in header |
| "Already processed" | That month exists in `hartron_data.json` |
| Dashboard shows error | Make sure `server.py` is running |
| Upload fails | Check file is `.csv` and under size limit |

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
