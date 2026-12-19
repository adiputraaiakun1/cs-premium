# Bot CS & Kasir ZonaNyaman (v2 — Tanpa MongoDB)

Repo mandiri untuk **Bot Pelayanan & Kasir VIP ZonaNyaman** — **tanpa MongoDB dan tanpa Pyrogram**. Seluruh alur transaksi, harga, rekening, QRIS Indonesia & Malaysia, 7 grup VIP, tombol follow-up `f1–f6`, klaim web 2 tahap, dan anti-spam dipertahankan **100% sama** seperti `bot (2).py`.

## Sistem Penyimpanan (Pengganti MongoDB)
- **Utama (langsung jalan tanpa setting DB):** **SQLite** bawaan Python (`cs_state_<BOT_ID>.db`, WAL mode). Cukup isi `BOT_TOKEN` di Render.
- **Opsional & Sangat Disarankan untuk Render Free Tier:** Folder `web_bridge/` berisi API PHP + tabel MySQL (`tgbot_cs_users`) agar data orderan & status pembayaran **tidak hilang** saat Render redeploy atau spin down.
- **Cadangan manual di Telegram (khusus Admin):** `/status`, `/backup` (kirim `.json`), dan `/restore` (balas file `.json`).

## Langkah Deploy (GitHub -> Render)
1. Upload isi ZIP ini ke **1 repo GitHub baru** (wajib **Private**).
2. Di Render: **New → Web Service** (atau Blueprint `render.yaml`).
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `python bot.py`
   - Health Check Path: `/health`
3. Isi **Environment Variables** di Render:
   - `BOT_TOKEN` = token bot CS dari `@BotFather`
   - *(Opsional, sudah default)* `ADMIN_ID`, `ADMIN_USERNAME`, `ADMIN_UTAMA_ID`, `ADMIN_UTAMA_USERNAME`
   - *(Opsional, sangat disarankan)* `REMOTE_API_URL` & `REMOTE_API_KEY` (dari `web_bridge/cs_api.php` di hosting `zonanyaman.web.id`)
   - *(Opsional)* `USE_WEBHOOK=1` setelah deploy pertama Live (mengurangi `409 Conflict` saat redeploy)
4. Matikan/hapus service Render lama yang masih memakai token bot CS ini agar tidak bentrok `409`.
