import html
import re
import urllib.parse
from difflib import SequenceMatcher

import config


def bersihkan_nama(user_obj: dict) -> str:
    raw = f"{user_obj.get('first_name') or ''} {user_obj.get('last_name') or ''}".strip()
    if not raw and user_obj.get("username"):
        raw = user_obj["username"]
    clean = re.sub(r"[*_`\[\]]", "", raw).strip()
    return clean if clean else "Kakak"


def format_username_display_html(user_id: int, tg_username: str) -> str:
    if tg_username:
        return f"@{html.escape(tg_username)}"
    return f'<a href="tg://user?id={user_id}">Tanpa Username — Buka Profil</a>'


def get_admin_chat_user_keyboard(tg_username: str):
    """Membuat tombol chat pribadi ke user jika user memiliki username Telegram."""
    if tg_username:
        return {
            "inline_keyboard": [
                [{"text": "💬 Chat Pribadi User", "url": f"https://t.me/{tg_username}"}]
            ]
        }
    return None


def get_keyboard_post_payment() -> dict:
    return {
        "inline_keyboard": [
            [{"text": "🎁 KLAIM KATEGORI SAYA", "callback_data": "klaim_akun"}],
            [{"text": "💬 Chat Konfirmasi Admin", "url": config.URL_CHAT_ADMIN}],
        ]
    }


def get_category_keyboard(selected_cats: list) -> dict:
    buttons = []
    cats = config.KATEGORI_LIST
    for i in range(0, len(cats), 2):
        row = []
        for cat in cats[i : i + 2]:
            mark = "✅ " if cat in selected_cats else ""
            row.append({"text": f"{mark}{cat}", "callback_data": f"cat_{cat}"})
        buttons.append(row)
    return {"inline_keyboard": buttons}


# ==============================================================================
# --- SISTEM FOLLOW-UP CALON ORDERAN (ADMIN PANEL) ---
# ==============================================================================
def build_followup_scripts(nama_user: str, limit: int, metode: str, nominal_str: str, selected: list) -> dict:
    kat_singkat = ", ".join(selected[:2]) if selected else "pilihan kakak"
    return {
        "f1": (
            f"Halo kak {nama_user}, admin Zona Nyaman di sini 👋 Tadi sistem mencatat kakak sudah pilih paket "
            f"{limit} Kategori via {metode}, tapi bukti transfernya belum masuk. Ada kendala pas scan QRIS atau "
            f"salin nomor rekeningnya kak? Info aja ya kalau butuh dibantu."
        ),
        "f2": (
            f"Halo kak {nama_user}, izin follow up pesanan paket {limit} Kategori ({kat_singkat}) kemarin ya. "
            f"Kebetulan antrean verifikasi member batch hari ini mau ditutup biar proses masuk grup VIP-nya tetap cepat. "
            f"Masih mau dilanjut proses hari ini kak?"
        ),
        "f3": (
            f"Tenang kak {nama_user}, di Zona Nyaman semua paket sudah termasuk Grup Garansi permanen & langsung "
            f"diproses masuk 7 Grup VIP + akses Web Premium begitu bukti transfer masuk. Kalau ada yang masih ragu "
            f"tanyain aja ya kak 🙌"
        ),
        "f4": (
            f"Kalau saldo sekarang belum cukup buat paket {nominal_str}, ambil paket hemat 4 Kategori (20rb) dulu aja kak "
            f"buat malam ini—tetap langsung dapat akses penuh ke 7 Grup VIP + Grup Garansi kok. Nanti kalau sudah ada "
            f"rezeki lebih tinggal tambah kategorinya. Mau aku ubahin ke yang 20rb dulu biar malam ini langsung masuk?"
        ),
        "f5": (
            f"Siap kak aman banget, nggak masalah! Biar besok kakak nggak perlu ngulang pilih kategori dari awal dan tetap "
            f"kebagian bonus 7 grup VIP, data orderannya aku kunciin dulu ya untuk besok. Kira-kira besok bisanya transfer "
            f"pagi atau sore kak?"
        ),
        "f6": (
            f"Halo kak {nama_user}, sesuai obrolan kemarin aku bantu ingetin ya untuk aktivasi paket {limit} Kategorinya "
            f"hari ini biar langsung aku masukin ke 7 grup VIP sebelum antrean malam penuh 🙌"
        ),
    }


def get_admin_followup_keyboard(user_id: int, tg_username: str, nama_user: str, limit: int, metode: str, nominal_str: str, selected: list) -> dict:
    scripts = build_followup_scripts(nama_user, limit, metode, nominal_str, selected)
    labels = [
        ("f1", "1️⃣ FU 1: Kendala Bayar"),
        ("f2", "2️⃣ FU 2: Antrean & Kat"),
        ("f3", "3️⃣ FU 3: Garansi Aman"),
        ("f4", "4️⃣ FU 4: Paket 20rb"),
        ("f5", "5️⃣ FU 5: Kunci Besok"),
        ("f6", "6️⃣ FU 6: Tagih Besok"),
    ]

    buttons = []
    for i in range(0, len(labels), 2):
        row = []
        for code, label in labels[i : i + 2]:
            if tg_username:
                encoded = urllib.parse.quote(scripts[code])
                row.append({"text": label, "url": f"https://t.me/{tg_username}?text={encoded}"})
            else:
                row.append({"text": label, "callback_data": f"fu_{code}_{user_id}"})
        buttons.append(row)

    buttons.append([{"text": "✅ Sudah Bayar", "callback_data": f"done_pay_{user_id}"}])
    return {"inline_keyboard": buttons}


# ==============================================================================
# --- TEKS VIP & INFO WEB 2 TAHAP ---
# ==============================================================================
def get_teks_vip_7_grup() -> str:
    return (
        "Makasih banyak ya Sayang udah transfer! 🥰\n\n"
        "Paket VIP kamu SUDAH DIPROSES. Silakan langsung bergabung ke <b>7 GRUP VIP</b> di bawah ini:\n\n"
        "🔗 Link garansi\nhttps://t.me/+4qhPh0ikY8diMjI9\n\n"
        "🔗 Link VIP\nhttps://t.me/+wY1ePbPhQ_Y3ZGU1\n\n"
        "🔗 Link video Lokal\nhttps://t.me/+2MB-BDzvzeI5NTI1\n\n"
        "🔗 Link VGK\nhttps://t.me/+bwCEUwARN4I5MDFl\n\n"
        "🔗 Link video update\nhttps://t.me/+RhZiSIEIUMs1MGRl\n\n"
        "🔗 Link VIP STRAIGHT\nhttps://t.me/+Zsd6uwfZXdkyZmY1\n\n"
        "🔗 Link video campuran\nhttps://t.me/+6AN22K5bMh9jY2I1\n\n"
        "⏳ <b>Catatan Antrian:</b> Jika sudah klik gabung tapi belum masuk grup, mohon tunggu sebentar ya karena sedang dalam antrian konfirmasi admin satu per satu.\n\n"
        "⚠️ <b>PENTING / WARNING</b> ⚠️\n"
        "Wajib gabung ke <b>Grup Garansi</b> di atas untuk cadangan jika sewaktu-waktu link terblokir.\n\n"
        "Untuk klaim akses kategori di website, silakan klik tombol <b>🎁 KLAIM KATEGORI SAYA</b> di bawah 👇"
    )


def get_teks_step1_web(selected_cats=None) -> str:
    daftar = html.escape(", ".join(selected_cats)) if selected_cats else "-"
    return (
        f"📦 <b>Kategori pilihan kakak:</b> {daftar}\n\n"
        "Kategori yang kakak pilih tadi bisa diakses melalui website premium di bawah ini 👇\n\n"
        "✍️ <i>Jika sudah punya akun di web, langsung ketik <b>USERNAME</b> web kakak di chat ini. Jika belum daftar, klik tombol di bawah:</i>"
    )


def get_keyboard_step1_web() -> dict:
    return {
        "inline_keyboard": [
            [{"text": "🌐 Buka Website Premium", "url": "https://zonanyaman.web.id/filmku/index.php?category=premium"}],
            [{"text": "📝 Saya Belum Daftar di Web", "callback_data": "belum_daftar_web"}],
        ]
    }


def get_teks_step2_register() -> str:
    return (
        "Jika belum silahkan daftar dlu ya agar kami proses akun premium nya di website, "
        "soalnya kategori yg kakak pesan tadi bisa diakses hanya melalui website ini saja:\n"
        "👉 https://zonanyaman.web.id/filmku/register.php\n\n"
        "Note: perlu diingat kategori tadi sudah ada diantara 7 grup yg dibagikan jadi baca deskripsi masing masing grup ya kak. tidak ada grup tambahan lagi. Makasih 🙏\n\n"
        "✍️ <b>Jika sudah daftar, balik lagi kesini, dan ketik USERNAME yang sudah kamu daftarkan di web tadi di bawah ini :</b>"
    )


def get_keyboard_step2_register() -> dict:
    return {
        "inline_keyboard": [
            [{"text": "💬 Chat Konfirmasi Admin", "url": config.URL_CHAT_ADMIN}],
            [{"text": "🎁 KLAIM KATEGORI SAYA", "callback_data": "klaim_akun"}],
        ]
    }


# ==============================================================================
# --- KAMUS SINGKATAN GAUL & TEMPLATE JAWABAN PINTAR (KHUSUS SETELAH BAYAR) ---
# ==============================================================================
KAMUS_SINONIM = {
    "blm": "belum", "blom": "belum", "lom": "belum",
    "msuk": "masuk", "msk": "masuk", "masok": "masuk",
    "udah": "sudah", "udh": "sudah", "sdh": "sudah", "dah": "sudah",
    "tf": "transfer", "trf": "transfer", "byr": "bayar",
    "gmna": "gimana", "gmn": "gimana", "bgmn": "gimana", "bagaimana": "gimana",
    "acc": "konfirmasi", "diacc": "dikonfirmasi", "konfirm": "konfirmasi",
    "linknya": "link", "lng": "link", "tautan": "link",
    "grupnya": "grup", "group": "grup", "gc": "grup", "grub": "grup",
    "webnya": "web", "website": "web", "situs": "web",
    "usn": "username", "uname": "username", "user": "username",
    "pw": "password", "pass": "password", "sandi": "password", "pasword": "password",
    "kpn": "kapan", "kok": "", "sih": "", "min": "", "bg": "", "bang": "", "kak": "", "ka": "", "ya": "", "dong": "", "nih": "",
    "gbs": "tidak bisa", "gabisa": "tidak bisa", "gk": "tidak", "ga": "tidak", "gak": "tidak", "nggak": "tidak",
    "eror": "rusak", "error": "rusak", "expired": "rusak", "kadaluarsa": "rusak",
    "keblokir": "diblokir", "blokir": "diblokir", "banned": "diblokir",
    "aktifin": "aktifkan", "aktivasi": "aktifkan", "bikin": "buat", "dftr": "daftar",
}


def normalisasi_teks(teks: str) -> str:
    teks = (teks or "").lower()
    teks = re.sub(r"[^a-z0-9\s]", " ", teks)
    kata_list = teks.split()
    hasil = []
    for kata in kata_list:
        pengganti = KAMUS_SINONIM.get(kata, kata)
        if pengganti:
            hasil.append(pengganti)
    return " ".join(hasil)


def cari_intent_post_payment(teks_asli: str):
    """Mendeteksi maksud pertanyaan user SETELAH kirim bukti pembayaran."""
    teks_bersih = normalisasi_teks(teks_asli)
    if not teks_bersih:
        return None

    intents = [
        {
            "nama": "TANYA_WEB_AKUN",
            "keywords": [
                "email sama password", "email dan password", "password apa", "email apa",
                "akun web", "login web", "masuk web", "cara vip web", "cara akses web",
                "belum daftar", "cara daftar", "kategori web", "mana kategori", "klaim kategori",
                "centang ungu", "web premium",
            ],
        },
        {
            "nama": "BELUM_MASUK",
            "keywords": [
                "belum masuk", "belum dikonfirmasi", "kapan masuk", "belum aktif",
                "kok lama", "masih pending", "belum diterima", "belum di acc",
                "antrian", "tunggu berapa lama",
            ],
        },
        {
            "nama": "AKUN_WEB_PROSES",
            "keywords": [
                "sudah daftar", "sudah buat akun", "username belum aktif", "belum centang ungu",
                "kapan web aktif", "sudah kirim username",
            ],
        },
        {
            "nama": "LINK_RUSAK",
            "keywords": [
                "link rusak", "link tidak bisa", "link diblokir", "grup hilang",
                "garansi", "link cadangan", "tidak bisa dibuka",
            ],
        },
    ]

    kata_user = teks_bersih.split()
    best_intent = None
    best_score = 0.0

    for item in intents:
        for kw in item["keywords"]:
            if kw in teks_bersih:
                return item["nama"]

            score_full = SequenceMatcher(None, teks_bersih, kw).ratio()
            if score_full > best_score:
                best_score = score_full
                best_intent = item["nama"]

            panjang_kw = len(kw.split())
            if len(kata_user) >= panjang_kw:
                for i in range(len(kata_user) - panjang_kw + 1):
                    potongan = " ".join(kata_user[i : i + panjang_kw])
                    score_win = SequenceMatcher(None, potongan, kw).ratio()
                    if score_win > best_score:
                        best_score = score_win
                        best_intent = item["nama"]

    if best_score >= 0.75:
        return best_intent
    return None
