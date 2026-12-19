import os
import secrets
import time
import urllib.parse

# =====================================================================
# KONFIGURASI BOT CS & KASIR ZONANYAMAN (TANPA MONGODB)
# Mekanisme, teks, nominal, rekening, QRIS, dan 7 grup VIP dipertahankan
# persis sama seperti bot (2).py — pure Bot API + SQLite (opsional MySQL API).
# =====================================================================
BOT_VERSION = "v2-cs-nomongo-sqlite"
SESSION_ID = secrets.token_hex(2)
START_TIME_TS = time.time()

# Wajib isi di tab Environment Render (JANGAN tulis token asli di GitHub!)
BOT_TOKEN = (os.environ.get("BOT_TOKEN") or "").strip()
BOT_ID = BOT_TOKEN.split(":", 1)[0].strip() if ":" in BOT_TOKEN else "unconfigured"

# Penyimpanan utama tanpa MongoDB: SQLite lokal bawaan Python
STATE_DB_PATH = (os.environ.get("STATE_DB_PATH") or f"cs_state_{BOT_ID}.db").strip()

# Opsional (SANGAT DISARANKAN di Render Free Tier): sinkron permanen ke MySQL web_bridge/cs_api.php
REMOTE_API_URL = (os.environ.get("REMOTE_API_URL") or "").strip()
REMOTE_API_KEY = (os.environ.get("REMOTE_API_KEY") or "").strip()

# Konfigurasi Admin (default sama persis dengan bot (2).py)
ADMIN_USERNAME = (os.environ.get("ADMIN_USERNAME") or "zonanyamanvip").strip().lstrip("@")
ADMIN_ID = int((os.environ.get("ADMIN_ID") or "8658916296").strip())
ADMIN_UTAMA_USERNAME = (os.environ.get("ADMIN_UTAMA_USERNAME") or "diputraja").strip().lstrip("@")
ADMIN_UTAMA_ID = int((os.environ.get("ADMIN_UTAMA_ID") or "8518268069").strip())

# Banner & QRIS Indonesia (persis bot (2).py)
FOTO_SAMBUTAN = "https://blogger.googleusercontent.com/img/b/R29vZ2xl/AVvXsEjvjg4o-QmoqiopYehTlH6PvCM1NaghstUZFltSJv_jizBvqdjqKsTSI9G1VvzxMoEdjEqZ7gxsj936hdb-YSW3Gmksw0IRKjMRM1Km72OlTypXfEjUt-CBTKnDC8-ehnqRoeW3vEt83lIW68eozE8ak4YkQV2Mz2bY4UvS3XxvimPPJlMezWDYv4jRg5UJ/s1280/1001207885.jpg"
FOTO_QRIS_20K = "https://ibb.co.com/5XTgGbkW"
FOTO_QRIS_49K = "https://ibb.co.com/RkQ2wkFz"
FOTO_QRIS_79K = "https://ibb.co.com/N6T5xJnm"

# QRIS Malaysia Terbaru (persis bot (2).py)
QRIS_MALAY_17RM = "https://blogger.googleusercontent.com/img/b/R29vZ2xl/AVvXsEhuhiK7P2FZNt1HJ3Zj7vQfjVIq8dneTBDYnhCHBeor13wCVLZ8SlR1Ephb_4ycYoqp2cJLFf8yjwqWEcKKmmlK7_mw_dBHHdtqJUT5p_iuFuvzX3nBtagkIVaRR93aAuBqtot1X8nRdkuRu5-9XASpGknWVgdDo6OI67fpun9wykfqiyKeDrgMOMxieqg/s1280/photo_2026-12-14_13-05-47.jpg"
QRIS_MALAY_24RM = "https://blogger.googleusercontent.com/img/b/R29vZ2xl/AVvXsEijEL6icfTC5KJNHvKZ-tiaxYxuIGXWerQ2AJloy30IKW8J4dVzR5F4DlwxNLR0bIVNQxZXriFs3bPrNKCrQNMpFMZMzECMOF1I2BBwp14xX1AgNzB0nOaZ8JWQ1Azs4MxDhmjX223Drec_ra7ne9JrsR2iCaNaA9pkXZ9rEoDMJPf9Xz_bU3_fP05pTL4/s1280/photo_2026-12-14_13-05-49.jpg"
QRIS_MALAY_49RM = "https://blogger.googleusercontent.com/img/b/R29vZ2xl/AVvXsEhaxpCesmitsoaOcpDabZiojv5quOsBUcBfDZwIlH-GAeTFtj1sMhCh9rEil0ZEEKm2Yh6MeZrDVF6DhXagP9HZPzimrKjXtJ11KEMdlWG_H4n3K3mMXg2lcfVB6JjErVj-rBfjIPO5Bwm51zWRDvzso9Z738US375siVwrRvweM6W4JCgzQ5evwCztDrE/s1280/photo_2026-12-14_13-05-46.jpg"

# Daftar 11 kategori (persis bot (2).py)
KATEGORI_LIST = [
    "VGK", "AGAY VS AGUSMAN", "WARIA VS BERONDONG GANTENG", "STRAIGHT COWOK CEWEK & PIJAT",
    "MUSCLE BEROTOT", "LOKAL OM OM & KULI SIXPACK", "MALAY & INDO", "PRANK COLI VCS",
    "BERONDONG VIRAL & SELEBGRAM", "LOKAL INDONESIA", "BOKEP CAMPURAN",
]

# Status user yang diizinkan melakukan interaksi chat setelah membayar
PAID_STEPS = {"done_transfer", "bikin_username", "selesai", "vip_aktif"}

# Teks wajib untuk tombol Chat Konfirmasi Admin
PESAN_WAJIB_ADMIN = "Hai admin, saya belum dikonfirmasi masuk grup nih."
URL_CHAT_ADMIN = f"https://t.me/{ADMIN_USERNAME}?text={urllib.parse.quote(PESAN_WAJIB_ADMIN)}"

# Cooldown anti-spam fallback (detik)
FALLBACK_COOLDOWN_SECONDS = 20

# HTTP & Webhook settings
PORT = int(os.environ.get("PORT", "10000"))
USE_WEBHOOK = (os.environ.get("USE_WEBHOOK") or "0").strip().lower() in ("1", "true", "yes")
WEBHOOK_URL = (os.environ.get("WEBHOOK_URL") or "").strip()
WEBHOOK_SECRET = (os.environ.get("WEBHOOK_SECRET") or "").strip()
RENDER_EXTERNAL_URL = (os.environ.get("RENDER_EXTERNAL_URL") or "").strip()

API_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"


def is_configured() -> bool:
    return ":" in BOT_TOKEN and "ISI_BOT_TOKEN" not in BOT_TOKEN.upper()
