import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, time as daytime, timedelta, timezone

WIB = timezone(timedelta(hours=7))

HARI_ID = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
BULAN_ID = [
    "", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]


def format_rp(num: float | int) -> str:
    return f"{int(round(num or 0)):,}".replace(",", ".")


def format_tanggal_id(d: date) -> str:
    return f"{HARI_ID[d.weekday()]}, {d.day} {BULAN_ID[d.month]} {d.year}"


def clean_nominal(val) -> int:
    if isinstance(val, bool) or val is None:
        return 0
    if isinstance(val, (int, float)):
        return int(round(val))
    digits = re.sub(r"[^0-9]", "", str(val))
    return int(digits) if digits else 0


def samarkan_sensitif(teks: str, rahasia: list[str]) -> str:
    hasil = str(teks or "")
    for item in rahasia:
        if item:
            hasil = hasil.replace(item, "[REDACTED]")
    return re.sub(r"\b\d{9,15}\b", "[NOMOR]", hasil)


def parse_tanggal_wib(raw) -> date | None:
    if not raw:
        return None
    s = str(raw).strip()
    if not s:
        return None

    # ISO timestamp (misal: 2026-06-03T17:00:00.000Z -> konversi ke WIB)
    if "T" in s:
        try:
            s_iso = s[:-1] + "+00:00" if s.endswith("Z") else s
            dt = datetime.fromisoformat(s_iso)
            if dt.tzinfo is not None:
                return dt.astimezone(WIB).date()
            return dt.date()
        except ValueError:
            pass

    ymd = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if ymd:
        try:
            return date(int(ymd.group(1)), int(ymd.group(2)), int(ymd.group(3)))
        except ValueError:
            return None

    dmy = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if dmy:
        try:
            return date(int(dmy.group(3)), int(dmy.group(2)), int(dmy.group(1)))
        except ValueError:
            return None

    return None


def parse_jam_menit(record: dict) -> tuple[int, int] | None:
    # Mengikuti format dashboard.html (ISO "1899-12-30T09:03:48.000Z" atau "09:03")
    raw = ""
    for key in ("Jam", "jam", "Timestamp", "timestamp", "Waktu", "waktu"):
        val = record.get(key)
        if val not in (None, ""):
            raw = str(val).strip()
            break

    if not raw:
        return None

    for pattern in (r"T(\d{1,2}):(\d{2})", r"(\d{1,2}):(\d{2})"):
        match = re.search(pattern, raw)
        if match:
            h, m = int(match.group(1)), int(match.group(2))
            if 0 <= h <= 23 and 0 <= m <= 59:
                return h, m

    return None


def fetch_transaksi(sheets_url: str) -> list[dict]:
    sep = "&" if "?" in sheets_url else "?"
    url = f"{sheets_url}{sep}cacheBust={int(time.time() * 1000)}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw_body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        raise RuntimeError(
            f"Gagal ambil data Sheets (HTTP {e.code}). Cek SHEETS_URL dan akses deployment Apps Script."
        ) from e
    except urllib.error.URLError as e:
        raise RuntimeError("Gagal terhubung ke Apps Script. Periksa nilai secret SHEETS_URL.") from e

    try:
        data = json.loads(raw_body)
    except json.JSONDecodeError as e:
        raise RuntimeError(
            "Respon Apps Script bukan JSON valid. Pastikan URL berakhiran /exec dan akses Web App diset ke Anyone."
        ) from e

    if not isinstance(data, list):
        raise RuntimeError("Format data dari Apps Script bukan array JSON.")
    return data


def ambil_transaksi_hari_ini(data: list[dict], target_date: date) -> list[dict]:
    hasil = []
    for d in data:
        if not isinstance(d, dict):
            continue
        tgl = parse_tanggal_wib(d.get("Tanggal") or d.get("tanggal"))
        if tgl != target_date:
            continue

        pelanggan = str(d.get("Pelanggan") or d.get("pelanggan") or "").strip()
        layanan = str(d.get("Treatment") or d.get("layanan") or d.get("treatment") or "").strip()

        raw_total = d.get("Total Akhir")
        if raw_total in (None, ""):
            raw_total = d.get("totalAkhir")
        nominal = clean_nominal(raw_total)

        if not pelanggan and not layanan and nominal == 0:
            continue

        jm = parse_jam_menit(d)
        jam_str = f"{jm[0]:02d}:{jm[1]:02d}" if jm else ""
        menit = jm[0] * 60 + jm[1] if jm else None

        hasil.append({
            "nama": pelanggan or "Guest",
            "nama_asli": pelanggan,
            "layanan": layanan or "Lainnya",
            "nominal": nominal,
            "jam": jam_str,
            "menit": menit,
        })

    hasil.sort(key=lambda r: (r["menit"] is None, r["menit"] or 0))
    return hasil


def susun_pesan(rows: list[dict], target_date: date, nama_salon: str) -> str:
    tgl_label = format_tanggal_id(target_date)

    if not rows:
        return "\n".join([
            "*REKAP PENJUALAN HARIAN*",
            nama_salon,
            f"Tanggal: {tgl_label}",
            "--------------------------------",
            "Belum ada transaksi yang tercatat hari ini.",
            "",
            "_Dikirim otomatis dari GitHub Actions._",
        ])

    total_omzet = sum(r["nominal"] for r in rows)
    total_tx = len(rows)

    cust_set = set()
    unnamed = 0
    layanan_map: dict[str, dict] = {}

    for r in rows:
        if r["nama_asli"] and r["nama_asli"] != "-":
            cust_set.add(r["nama_asli"].lower())
        else:
            unnamed += 1

        k = r["layanan"].lower()
        if k not in layanan_map:
            layanan_map[k] = {"nama": r["layanan"], "jumlah": 0}
        layanan_map[k]["jumlah"] += 1

    total_cust = len(cust_set) + unnamed
    rata_rata = round(total_omzet / total_tx)

    layanan_sorted = sorted(layanan_map.values(), key=lambda x: x["jumlah"], reverse=True)
    teks_layanan = "\n".join(f"- {item['nama']}: {item['jumlah']}x" for item in layanan_sorted)

    batas_detail = 35
    baris_detail = []
    for idx, r in enumerate(rows[:batas_detail], start=1):
        info_jam = f" ({r['jam']})" if r["jam"] else ""
        baris_detail.append(f"{idx}. {r['nama']}{info_jam} - {r['layanan']} - Rp {format_rp(r['nominal'])}")
    if len(rows) > batas_detail:
        baris_detail.append(f"... dan {len(rows) - batas_detail} transaksi lainnya.")
    teks_detail = "\n".join(baris_detail)

    return "\n".join([
        "*REKAP PENJUALAN HARIAN*",
        nama_salon,
        f"Tanggal: {tgl_label}",
        "--------------------------------",
        f"Total Omzet: *Rp {format_rp(total_omzet)}*",
        f"Total Transaksi: *{total_tx} transaksi*",
        f"Total Customer: *{total_cust} customer*",
        f"Rata-rata / Tx: Rp {format_rp(rata_rata)}",
        "",
        "*Rekap Layanan Hari Ini:*",
        teks_layanan,
        "",
        "*Detail Customer & Layanan:*",
        teks_detail,
        "",
        "_Dikirim otomatis dari GitHub Actions._",
    ])


def kirim_fonnte(token: str, target: str, pesan: str, rahasia: list[str]) -> None:
    target_clean = ",".join(part.strip() for part in target.split(",") if part.strip())
    if not target_clean:
        raise RuntimeError("TARGET_WA tidak berisi nomor atau ID grup WhatsApp.")
    payload = urllib.parse.urlencode({
        "target": target_clean,
        "message": pesan,
        "countryCode": "62",
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.fonnte.com/send",
        data=payload,
        headers={"Authorization": token},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            status_code = resp.getcode()
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        raise RuntimeError(
            f"Gagal kirim Fonnte (HTTP {e.code}). Cek FONNTE_TOKEN atau status device Fonnte."
        ) from e
    except urllib.error.URLError as e:
        raise RuntimeError("Gagal terhubung ke server Fonnte.") from e

    # Log publik tidak mencetak respons mentah, nomor WA, atau isi pesan
    try:
        parsed = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise RuntimeError("Fonnte memberi respons yang bukan JSON valid; status pengiriman tidak dapat dipastikan.") from e

    if not isinstance(parsed, dict):
        raise RuntimeError("Fonnte memberi format respons yang tidak dikenal; status pengiriman tidak dapat dipastikan.")
    if parsed.get("status") is not True:
        reason = samarkan_sensitif(parsed.get("reason", "pengiriman ditolak"), rahasia)
        raise RuntimeError(f"Fonnte menolak pengiriman: {reason}")

    print(f"Rekap WA diterima Fonnte untuk antrean (HTTP {status_code}); status terkirim ke WhatsApp belum dikonfirmasi.")


def main() -> None:
    sheets_url = os.environ.get("SHEETS_URL", "").strip()
    fonnte_token = os.environ.get("FONNTE_TOKEN", "").strip()
    target_wa = os.environ.get("TARGET_WA", "").strip()
    nama_salon = os.environ.get("NAMA_SALON", "Alesha Salon").strip()
    kirim_kosong = os.environ.get("KIRIM_JIKA_KOSONG", "true").strip().lower() == "true"

    if not sheets_url or not fonnte_token or not target_wa:
        raise SystemExit("ERROR: Secrets SHEETS_URL, FONNTE_TOKEN, dan TARGET_WA wajib diisi.")
    if not nama_salon:
        nama_salon = "Alesha Salon"

    rahasia = [sheets_url, fonnte_token, target_wa] + [
        part.strip() for part in target_wa.split(",") if part.strip()
    ]

    now_wib = datetime.now(WIB)
    today_wib = now_wib.date()
    # GitHub scheduled workflows can start late. Keep a delayed run aligned
    # with the most recent 21:00 WIB reporting boundary instead of tomorrow.
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and now_wib.time() < daytime(21, 0):
        today_wib -= timedelta(days=1)
    data = fetch_transaksi(sheets_url)
    print("Data transaksi berhasil diambil.")

    rows = ambil_transaksi_hari_ini(data, today_wib)
    if not rows and not kirim_kosong:
        print("Tidak ada transaksi hari ini; pengiriman WA dilewati.")
        return

    pesan = susun_pesan(rows, today_wib, nama_salon)
    kirim_fonnte(fonnte_token, target_wa, pesan, rahasia)


if __name__ == "__main__":
    main()
