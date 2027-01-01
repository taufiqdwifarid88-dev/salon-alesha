# Manual WhatsApp report delivery

The cashier is a static site. Never put the Fonnte API token or WhatsApp group target in `index.html`, GitHub Actions variables exposed to the page, or a public URL.

## Required Apps Script setup

The existing `SHEETS_URL` is a public read-only JSON endpoint. It cannot securely send WhatsApp messages. Add a protected server-side action to the Google Apps Script project that owns the salon transaction sheet, then deploy a new Web App version and point `REPORT_SEND_ENDPOINT` in `index.html` at that deployment.

Store these values in **Apps Script → Project Settings → Script Properties**:

- `FONNTE_TOKEN`: the Fonnte device token.
- `TARGET_WA`: the configured WhatsApp group ID/target.
- `REPORT_SEND_SECRET`: a random high-entropy secret used only by the page/backend action. This is a shared bearer secret and should be rotated if exposed; a per-user authenticated backend is preferable if the app later gains sign-in.

The server action must:

1. Accept only POST JSON with `action: "sendDailyReport"` and a strict valid date or month period; reject arbitrary recipients and arbitrary message text.
2. Check `REPORT_SEND_SECRET` before reading/sending. Keep CORS/allowed origins limited to the deployed salon site where practical. Do not print the secret, target, Fonnte response body, or report content in logs.
3. Read transactions from the bound spreadsheet directly, calculate the requested report server-side, and send only to `TARGET_WA` using the Fonnte token in Script Properties.
4. Use `LockService` plus a short dedupe window keyed by report date/period to prevent concurrent duplicate sends. Return `{ "ok": true }` only when Fonnte accepts the request; return a generic `{ "ok": false, "error": "..." }` otherwise.
5. Treat a timeout after submitting to Fonnte as an unknown result; do not automatically retry because that could duplicate a real WhatsApp message.

Until that action is deployed and `REPORT_SEND_ENDPOINT` is set, the reports-page button intentionally fails closed with setup guidance. The frontend never contains Fonnte credentials and does not send test messages.
