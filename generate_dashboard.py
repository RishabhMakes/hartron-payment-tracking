#!/usr/bin/env python3
"""
Generate a standalone HTML dashboard from hartron_data.json.
Run this after processing new CSVs to update the dashboard.
"""

import os
import json

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(SCRIPT_DIR, "hartron_data.json")
OUTPUT_FILE = os.path.join(SCRIPT_DIR, "hartron_dashboard_standalone.html")

HTML_TEMPLATE = '''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Hartron Payments Dashboard</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
            background: #f5f7fa;
            min-height: 100vh;
            color: #1a1a1a;
            padding: 20px;
        }}
        .container {{ max-width: 1000px; margin: 0 auto; }}
        header {{ text-align: center; margin-bottom: 30px; }}
        h1 {{ font-size: 2rem; color: #0055a5; margin-bottom: 8px; }}
        .subtitle {{ color: #555; font-size: 0.95rem; }}
        .grand-total-card {{
            background: linear-gradient(135deg, #0055a5 0%, #003d7a 100%);
            border-radius: 12px;
            padding: 24px;
            text-align: center;
            margin-bottom: 24px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.1);
        }}
        .grand-total-label {{ font-size: 0.9rem; color: rgba(255,255,255,0.85); text-transform: uppercase; letter-spacing: 1px; }}
        .grand-total-amount {{ font-size: 2.5rem; font-weight: 700; color: #fff; margin-top: 8px; }}
        .controls {{ display: flex; gap: 16px; margin-bottom: 24px; flex-wrap: wrap; }}
        .control-group {{ flex: 1; min-width: 200px; }}
        .control-group label {{ display: block; font-size: 0.85rem; color: #555; margin-bottom: 6px; font-weight: 500; }}
        select {{
            width: 100%; padding: 12px 16px; font-size: 1rem;
            border: 1px solid #ccc; border-radius: 8px;
            background: #fff; color: #1a1a1a; cursor: pointer;
            appearance: none;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' fill='%23555' viewBox='0 0 16 16'%3E%3Cpath d='M8 11L3 6h10l-5 5z'/%3E%3C/svg%3E");
            background-repeat: no-repeat;
            background-position: right 12px center;
        }}
        select:focus {{ outline: none; border-color: #0066cc; box-shadow: 0 0 0 3px rgba(0,102,204,0.15); }}
        .summary-table {{ background: #fff; border: 1px solid #ddd; border-radius: 12px; overflow: hidden; margin-bottom: 24px; box-shadow: 0 1px 4px rgba(0,0,0,0.05); }}
        .summary-table h2 {{ padding: 16px 20px; background: #0055a5; font-size: 1.1rem; color: #fff; }}
        table {{ width: 100%; border-collapse: collapse; }}
        th, td {{ padding: 14px 20px; text-align: left; border-bottom: 1px solid #e5e5e5; }}
        th {{ background: #f8f9fa; color: #555; font-weight: 600; font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.5px; }}
        td {{ font-size: 0.95rem; color: #1a1a1a; }}
        tr:last-child td {{ border-bottom: none; }}
        tr:hover td {{ background: #f5f7fa; }}
        .amount {{ font-family: 'SF Mono', Consolas, monospace; color: #0a7c42; text-align: right; font-weight: 600; }}
        .count {{ text-align: center; color: #555; }}
        .detail-card {{ background: #fff; border: 1px solid #ddd; border-radius: 12px; overflow: hidden; margin-bottom: 24px; box-shadow: 0 1px 4px rgba(0,0,0,0.05); }}
        .detail-card h2 {{ padding: 16px 20px; background: #0055a5; font-size: 1.1rem; color: #fff; }}
        .detail-meta {{ padding: 16px 20px; background: #f8f9fa; display: flex; gap: 24px; flex-wrap: wrap; font-size: 0.9rem; border-bottom: 1px solid #e5e5e5; }}
        .detail-meta span {{ color: #666; }}
        .detail-meta strong {{ color: #1a1a1a; }}
        .month-total {{ padding: 16px 20px; background: #f0f7ff; text-align: right; font-size: 1.1rem; }}
        .month-total span {{ color: #555; }}
        .month-total strong {{ color: #0a7c42; font-family: 'SF Mono', Consolas, monospace; }}
        .ref-cell {{ max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #666; font-size: 0.85rem; }}
        .no-data {{ padding: 40px; text-align: center; color: #666; }}
        .generated-note {{ text-align: center; padding: 12px; background: #fff; border: 1px solid #ddd; border-radius: 8px; margin-bottom: 20px; font-size: 0.85rem; color: #666; }}
        @media (max-width: 600px) {{
            .controls {{ flex-direction: column; }}
            .detail-meta {{ flex-direction: column; gap: 8px; }}
            th, td {{ padding: 10px 12px; }}
        }}
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>Hartron Payments Dashboard</h1>
            <p class="subtitle">Haryana State Electricity Payment Tracker</p>
        </header>
        <div class="generated-note">Last updated: {generated_at}</div>
        <div id="app"></div>
    </div>
    <script>
        const DATA = {json_data};
        const MONTH_NAMES = {{
            '01': 'January', '02': 'February', '03': 'March', '04': 'April',
            '05': 'May', '06': 'June', '07': 'July', '08': 'August',
            '09': 'September', '10': 'October', '11': 'November', '12': 'December'
        }};
        function formatAmount(amount) {{
            return new Intl.NumberFormat('en-IN', {{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}).format(amount);
        }}
        function parseMonthKey(key) {{
            const [month, year] = key.split('-');
            return {{ month, year, monthName: MONTH_NAMES[month] }};
        }}
        function renderDashboard(data) {{
            const app = document.getElementById('app');
            if (!data || !data.months || Object.keys(data.months).length === 0) {{
                app.innerHTML = '<div class="no-data">No payment data available.</div>';
                return;
            }}
            const sortedKeys = Object.keys(data.months).sort((a, b) => {{
                const [mA, yA] = a.split('-').map(Number);
                const [mB, yB] = b.split('-').map(Number);
                return (yA * 12 + mA) - (yB * 12 + mB);
            }});
            const years = [...new Set(sortedKeys.map(k => k.split('-')[1]))].sort();
            let html = `
                <div class="grand-total-card">
                    <div class="grand-total-label">Grand Total</div>
                    <div class="grand-total-amount">Rs. ${{formatAmount(data.grand_total)}}</div>
                </div>
                <div class="controls">
                    <div class="control-group">
                        <label for="yearSelect">Filter by Year</label>
                        <select id="yearSelect">
                            <option value="all">All Years</option>
                            ${{years.map(y => `<option value="${{y}}">${{y}}</option>`).join('')}}
                        </select>
                    </div>
                    <div class="control-group">
                        <label for="monthSelect">Filter by Month</label>
                        <select id="monthSelect">
                            <option value="all">All Months</option>
                            ${{sortedKeys.map(k => {{
                                const {{ monthName, year }} = parseMonthKey(k);
                                return `<option value="${{k}}">${{monthName}} ${{year}}</option>`;
                            }}).join('')}}
                        </select>
                    </div>
                </div>
                <div class="summary-table">
                    <h2>Monthly Summary</h2>
                    <table>
                        <thead><tr><th>Month</th><th>Year</th><th style="text-align:right">Amount (Rs.)</th><th style="text-align:center">Transactions</th></tr></thead>
                        <tbody id="summaryBody">
                            ${{sortedKeys.map(key => {{
                                const {{ monthName, year }} = parseMonthKey(key);
                                const m = data.months[key];
                                return `<tr data-month="${{key}}" data-year="${{year}}"><td>${{monthName}}</td><td>${{year}}</td><td class="amount">${{formatAmount(m.total)}}</td><td class="count">${{m.count}}</td></tr>`;
                            }}).join('')}}
                        </tbody>
                    </table>
                </div>
                <div id="detailSection">
                    ${{sortedKeys.map(key => {{
                        const {{ monthName, year }} = parseMonthKey(key);
                        const m = data.months[key];
                        return `
                            <div class="detail-card" data-month="${{key}}" data-year="${{year}}">
                                <h2>${{monthName}} ${{year}}</h2>
                                <div class="detail-meta">
                                    <div><span>Source:</span> <strong>${{m.source_file}}</strong></div>
                                    <div><span>Period:</span> <strong>${{m.period}}</strong></div>
                                    <div><span>Processed:</span> <strong>${{m.processed_at}}</strong></div>
                                </div>
                                <table>
                                    <thead><tr><th>Date</th><th style="text-align:right">Amount (Rs.)</th><th>Reference</th></tr></thead>
                                    <tbody>
                                        ${{m.payments.map(p => `<tr><td>${{p.date}}</td><td class="amount">${{formatAmount(p.amount)}}</td><td class="ref-cell" title="${{p.desc}}">${{p.desc}}</td></tr>`).join('')}}
                                    </tbody>
                                </table>
                                <div class="month-total"><span>Month Total:</span> <strong>Rs. ${{formatAmount(m.total)}}</strong></div>
                            </div>`;
                    }}).join('')}}
                </div>`;
            app.innerHTML = html;
            document.getElementById('yearSelect').addEventListener('change', applyFilters);
            document.getElementById('monthSelect').addEventListener('change', applyFilters);
        }}
        function applyFilters() {{
            const yearFilter = document.getElementById('yearSelect').value;
            const monthFilter = document.getElementById('monthSelect').value;
            document.querySelectorAll('#summaryBody tr').forEach(row => {{
                let show = true;
                if (yearFilter !== 'all' && row.dataset.year !== yearFilter) show = false;
                if (monthFilter !== 'all' && row.dataset.month !== monthFilter) show = false;
                row.style.display = show ? '' : 'none';
            }});
            document.querySelectorAll('#detailSection .detail-card').forEach(card => {{
                let show = true;
                if (yearFilter !== 'all' && card.dataset.year !== yearFilter) show = false;
                if (monthFilter !== 'all' && card.dataset.month !== monthFilter) show = false;
                card.style.display = show ? '' : 'none';
            }});
        }}
        renderDashboard(DATA);
    </script>
</body>
</html>'''


def generate():
    from datetime import datetime

    # Load data
    if not os.path.exists(DATA_FILE):
        print(f"Error: {DATA_FILE} not found")
        return False

    with open(DATA_FILE, 'r') as f:
        data = json.load(f)

    # Generate HTML
    html = HTML_TEMPLATE.format(
        json_data=json.dumps(data),
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )

    with open(OUTPUT_FILE, 'w') as f:
        f.write(html)

    print(f"Dashboard generated: {OUTPUT_FILE}")
    print(f"Months: {len(data.get('months', {}))}")
    print(f"Grand Total: Rs. {data.get('grand_total', 0):,.2f}")
    return True


if __name__ == "__main__":
    generate()
