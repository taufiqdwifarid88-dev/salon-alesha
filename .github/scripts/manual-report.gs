/**
 * Deploy in the spreadsheet-bound Apps Script project as a Web App.
 * Script Properties: FONNTE_TOKEN, TARGET_WA, REPORT_SEND_SECRET,
 * REPORT_SHEET_NAME (optional; defaults to the first sheet).
 * The caller must send the shared secret in the JSON body. Restrict the
 * Web App to salon staff Google accounts when that deployment option exists.
 */
function doPost(e) {
  try {
    var body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    var props = PropertiesService.getScriptProperties();
    var secret = props.getProperty('REPORT_SEND_SECRET');
    if (!secret || !constantTimeEqual_(String(body.secret || ''), secret)) {
      return json_({ok:false, error:'Unauthorized'});
    }
    if (body.action !== 'sendDailyReport') return json_({ok:false, error:'Invalid request'});
    var period = validatePeriod_(body);
    if (!period) return json_({ok:false, error:'Invalid report period'});
    var token = props.getProperty('FONNTE_TOKEN');
    var target = props.getProperty('TARGET_WA');
    if (!token || !target) return json_({ok:false, error:'Server delivery is not configured'});

    var lock = LockService.getScriptLock();
    if (!lock.tryLock(5000)) return json_({ok:false, error:'Another report is being processed'});
    try {
      var cache = CacheService.getScriptCache();
      var key = 'manual-report:' + period.key;
      if (cache.get(key)) return json_({ok:false, error:'This report was recently submitted'});
      var report = buildReport_(period);
      if (!report.count) return json_({ok:false, error:'No transactions found for this period'});
      // Mark before network submission. On timeout the result is ambiguous, so
      // suppress retries for 10 minutes to avoid sending a duplicate message.
      cache.put(key, 'pending', 600);
      var response;
      try {
        response = UrlFetchApp.fetch('https://api.fonnte.com/send', {
          method:'post', headers:{Authorization:token},
          payload:{target:target, message:report.message}, muteHttpExceptions:true
        });
      } catch (networkError) {
        return json_({ok:false, error:'Delivery result unknown; wait before retrying'});
      }
      var status = response.getResponseCode();
      var parsed;
      try { parsed = JSON.parse(response.getContentText()); } catch (ignored) { parsed = null; }
      if (status < 200 || status >= 300 || !parsed || parsed.status !== true) {
        cache.remove(key);
        return json_({ok:false, error:'WhatsApp provider rejected the request'});
      }
      cache.put(key, 'accepted', 600);
      return json_({ok:true, accepted:true});
    } finally { lock.releaseLock(); }
  } catch (err) {
    return json_({ok:false, error:'Unable to process report'});
  }
}

function validatePeriod_(body) {
  if (body.month !== undefined && /^\d{4}-(0[1-9]|1[0-2])$/.test(String(body.month))) {
    return {type:'month', value:String(body.month), key:'month:' + body.month};
  }
  if (body.date !== undefined && /^\d{4}-\d{2}-\d{2}$/.test(String(body.date))) {
    var p = String(body.date).split('-').map(Number);
    var d = new Date(Date.UTC(p[0], p[1]-1, p[2]));
    if (d.getUTCFullYear() === p[0] && d.getUTCMonth() === p[1]-1 && d.getUTCDate() === p[2])
      return {type:'date', value:String(body.date), key:'date:' + body.date};
  }
  return null;
}

function buildReport_(period) {
  var props = PropertiesService.getScriptProperties();
  var name = props.getProperty('REPORT_SHEET_NAME');
  var sheet = name ? SpreadsheetApp.getActiveSpreadsheet().getSheetByName(name) : SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
  if (!sheet) throw new Error('Missing report sheet');
  var values = sheet.getDataRange().getValues();
  if (values.length < 2) return {count:0};
  var headers = values[0].map(function(v){ return String(v).trim(); });
  var dateCol = headers.indexOf('Tanggal');
  var totalCol = headers.indexOf('Total Akhir');
  if (dateCol < 0 || totalCol < 0) throw new Error('Required columns missing');
  var count = 0, total = 0;
  values.slice(1).forEach(function(row) {
    var date = normalizeSheetDate_(row[dateCol]);
    if (date && (period.type === 'date' ? date === period.value : date.indexOf(period.value) === 0)) {
      count++;
      total += Number(String(row[totalCol]).replace(/[^0-9.-]/g, '')) || 0;
    }
  });
  var label = period.type === 'date' ? period.value : period.value;
  return {count:count, message:'*Laporan Salon Alesha*\nPeriode: ' + label + '\nTransaksi: ' + count + '\nOmset: Rp ' + Math.round(total).toLocaleString('id-ID')};
}

function normalizeSheetDate_(value) {
  if (value instanceof Date && !isNaN(value.getTime())) return Utilities.formatDate(value, 'Asia/Jakarta', 'yyyy-MM-dd');
  var text = String(value || '').trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return text;
  var m = text.match(/^(\d{1,2})[\/-](\d{1,2})[\/-](\d{4})/);
  return m ? m[3] + '-' + ('0'+m[2]).slice(-2) + '-' + ('0'+m[1]).slice(-2) : '';
}

function constantTimeEqual_(a, b) {
  var diff = a.length ^ b.length;
  for (var i = 0; i < Math.max(a.length, b.length); i++) diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return diff === 0;
}

function json_(value) {
  return ContentService.createTextOutput(JSON.stringify(value)).setMimeType(ContentService.MimeType.JSON);
}
