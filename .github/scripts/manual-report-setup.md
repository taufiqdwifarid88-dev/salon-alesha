# Manual WhatsApp report delivery

The dashboard is a static site, so Fonnte credentials and the group destination must remain in the spreadsheet-bound Apps Script backend. The endpoint implementation is in `manual-report.gs`.

## Deployment

1. Open the Google Apps Script project bound to the salon transaction spreadsheet and add `manual-report.gs` (or paste its contents into the project).
2. In **Project Settings → Script Properties**, set `FONNTE_TOKEN`, `TARGET_WA`, and a long random `REPORT_SEND_SECRET`. Optionally set `REPORT_SHEET_NAME`; otherwise the first spreadsheet tab is used. The data tab must have exact headers `Tanggal` and `Total Akhir`.
3. Deploy a new Web App version. The script must execute as the spreadsheet owner. Restrict access to salon staff Google accounts where the Apps Script deployment options permit it.
4. Set `REPORT_SEND_ENDPOINT` and `REPORT_SEND_SECRET` in `index.html`, commit, and deploy the static site.
5. Confirm the dashboard reports the date/month and totals expected from the sheet. Only then authorize one real delivery and verify receipt in the configured WhatsApp group.

The shared request secret is necessarily present in a static page and can be read by anyone who can load that page. It is not a Fonnte token or group destination, but it is not strong user authentication. Keep the Web App access restricted to staff if possible, rotate the secret if exposed, and use an authenticated server-side proxy before making this public to untrusted users. Never put `FONNTE_TOKEN` or `TARGET_WA` in the page or repository.

The endpoint accepts only a valid date or `YYYY-MM` month and computes totals directly from the bound sheet. It uses a script lock and a ten-minute dedupe window. A network timeout is reported as unknown and remains deduped to avoid accidental duplicate delivery. Provider refusal clears the dedupe entry so the operator can retry.

No real message is sent by repository checks. End-to-end usability remains unverified until the Apps Script deployment, properties, endpoint constants, and an explicitly authorized real delivery are completed.
