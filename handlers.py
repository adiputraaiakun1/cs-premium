import html
import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import config
import db
import texts
import tg_api

# Cooldown anti-spam untuk fallback pesan unik
last_fallback_time = {}
_fallback_lock = threading.Lock()
_WIB = timezone(timedelta(hours=7))


def is_admin_user(user_obj: dict) -> bool:
    if not user_obj:
        return False
    uid = user_obj.get("id")
    uname = user_obj.get("username") or ""
    return (
        uid == config.ADMIN_ID
        or uid == config.ADMIN_UTAMA_ID
        or (uname and uname in [config.ADMIN_USERNAME, config.ADMIN_UTAMA_USERNAME])
    )


def kirim_menu_pembayaran(user_id: int, nama: str, negara: str, limit: int, selected: list):
    nama_safe = html.escape(nama)
    list_teks = "\n".join([f"- {html.escape(c)}" for c in selected])
    teks_bayar = (
        f"Baik kak {nama_safe}, pilihan kategori kamu sudah pas ({limit} kategori):\n"
        f"{list_teks}\n\n"
        f"Silahkan pilih metode pembayaran dibawah ini:"
    )
    if negara == "Malaysia":
        keyboard_bayar = {
            "inline_keyboard": [
                [
                    {"text": "💳 Bank Transfer (BRI)", "callback_data": "bayar_BRI"},
                    {"text": "🟩 QRIS Malaysia", "callback_data": "bayar_QRIS"},
                ]
            ]
        }
    else:
        keyboard_bayar = {
            "inline_keyboard": [
                [
                    {"text": "💳 Bank BRI", "callback_data": "bayar_BRI"},
                    {"text": "🟦 DANA", "callback_data": "bayar_DANA"},
                ],
                [
                    {"text": "🟩 QRIS", "callback_data": "bayar_QRIS"},
                    {"text": "🟧 ShopeePay", "callback_data": "bayar_SHOPEE"},
                ],
            ]
        }
    tg_api.send_msg(user_id, teks_bayar, reply_markup=keyboard_bayar)


def _format_stored_notif_for_html(item: dict) -> str:
    raw = item.get("text", "")
    if item.get("format") == "html":
        return raw
    return tg_api.pyrogram_md_to_html(raw)


def _parse_followup_fallback(msg_text: str) -> dict:
    """Cadangan jika SQLite lokal sempat reset: tarik info order dari teks notif admin."""
    t = msg_text or ""
    m_nama = re.search(r"Nama:\s*(.+)", t)
    m_paket = re.search(r"Paket:\s*(\d+)", t)
    m_metode = re.search(r"Metode Bayar:\s*([^(\n]+?)\s*\(([^)\n]+)\)", t)
    return {
        "nama": m_nama.group(1).strip() if m_nama else "Kakak",
        "limit": int(m_paket.group(1)) if m_paket else 4,
        "metode": m_metode.group(1).strip() if m_metode else "Transfer/QRIS",
        "nominal_str": m_metode.group(2).strip() if m_metode else "20.000 IDR",
        "selected": [],
    }


def _parse_web_username_fallback(msg_text: str) -> str:
    m = re.search(r"Username Web:\s*`?([^\s`]+)`?", msg_text or "")
    return m.group(1).strip() if m else "-"


# ==============================================================================
# /start
# ==============================================================================
def start_cs(msg: dict):
    user = msg["from"]
    user_id = user["id"]
    msg_id = msg["message_id"]
    user_data = db.find_user(user_id) or {}
    if user_data.get("step") not in config.PAID_STEPS:
        db.update_user(
            user_id,
            {
                "step": "start",
                "selected": [],
                "limit": 0,
                "nama": texts.bersihkan_nama(user),
                "tg_username": user.get("username") or "",
            },
            upsert=True,
        )

    teks = (
        "Untuk mengetahui detail upgrade Member VIP/Premium, silahkan pilih negara tempat tinggalmu "
        "untuk menyesuaikan server dan mata uang pembayarannya.\n\n"
        "⚠️ <b>Mohon pilih dengan jujur sesuai negara asalmu.</b>"
    )
    keyboard = {
        "inline_keyboard": [
            [
                {"text": "🇮🇩 Indonesia", "callback_data": "negara_Indonesia"},
                {"text": "🇲🇾 Malaysia", "callback_data": "negara_Malaysia"},
            ]
        ]
    }

    try:
        tg_api.send_photo(user_id, config.FOTO_SAMBUTAN, caption=teks, reply_markup=keyboard)
    except Exception as e:
        print(f"Gagal mengirim banner: {e}")
        tg_api.send_msg(user_id, teks, reply_markup=keyboard, disable_preview=True, reply_to=msg_id)


# ==============================================================================
# PILIH NEGARA
# ==============================================================================
def pilih_negara_handler(cb: dict):
    user = cb["from"]
    user_id = user["id"]
    nama = texts.bersihkan_nama(user)
    nama_safe = html.escape(nama)
    negara = cb["data"].split("_", 1)[1]
    cb_msg = cb.get("message") or {}
    chat_id = (cb_msg.get("chat") or {}).get("id") or user_id
    msg_id = cb_msg.get("message_id")

    tg_api.answer_cb(cb["id"])

    db.update_user(
        user_id,
        {
            "negara": negara,
            "step": "start",
            "selected": [],
            "limit": 0,
            "nama": nama,
            "tg_username": user.get("username") or "",
        },
        upsert=True,
    )

    if negara == "Malaysia":
        harga_teks = (
            "💎 4 kategori video + 7 GRUP VIP + 6 GRUP WA (Sekitar 17 RM)\n"
            "💎 7 kategori video + 7 GRUP VIP + 6 GRUP WA (Sekitar 24 RM)\n"
            "💎 11 kategori video + 7 GRUP VIP + 6 GRUP WA (Sekitar 49 RM)\n\n"
        )
        keyboard = {
            "inline_keyboard": [
                [{"text": "📦 4 Kategori (Sekitar 17 RM)", "callback_data": "paket_4"}],
                [{"text": "📦 7 Kategori (Sekitar 24 RM)", "callback_data": "paket_7"}],
                [{"text": "📦 11 Kategori (Sekitar 49 RM)", "callback_data": "paket_11"}],
            ]
        }
    else:
        harga_teks = (
            "💎 4 kategori video + 7 GRUP VIP + 6 GRUP WA (20k)\n"
            "💎 7 kategori video + 7 GRUP VIP + 6 GRUP WA (49k)\n"
            "💎 11 kategori video + 7 GRUP VIP + 6 GRUP WA (79k)\n\n"
        )
        keyboard = {
            "inline_keyboard": [
                [{"text": "📦 4 Kategori (20rb)", "callback_data": "paket_4"}],
                [{"text": "📦 7 Kategori (49rb)", "callback_data": "paket_7"}],
                [{"text": "📦 11 Kategori (79rb)", "callback_data": "paket_11"}],
            ]
        }

    teks = (
        f"Halo {nama_safe}, Sistem server diatur untuk wilayah: <b>{html.escape(negara)}</b> 📍\n\n"
        "Kamu klik bot ini artinya mau tau soal penawaran vip di Zona Nyaman Video ya. "
        "Jadi kami sistemnya pake sistem kategori/katalog, layanan kami ada 3 paket langganan vip:\n\n"
        f"{harga_teks}"
        "Kamu bisa pilih kategori apapun yg kamu mau dari 11 kategori yg tersedia untuk mengakses video di https://zonanyaman.web.id/filmku.\n\n"
        "Keunggulan Member VIP/PREMIUM:\n"
        "✅ Dapat 7 GRUP VIP berisi ribuan film Full durasi.\n"
        "✅ Video bebas di download ke galeri atau di forward.\n"
        "✅ Dapat Garansi (Admin sudah menyiapkan link cadangan jika diblokir).\n"
        "✅ Akun website centang ungu (member premium).\n"
        "✅ Nonton tanpa iklan dan bebas sesuai kategori.\n"
        "✅ Aman dan terpercaya dijamin langsung masuk grup vip.\n\n"
        "Silahkan pilih paket langganan kamu dibawah ini:"
    )

    try:
        tg_api.edit_caption(chat_id, msg_id, teks, reply_markup=keyboard)
    except Exception:
        tg_api.edit_msg(chat_id, msg_id, teks, reply_markup=keyboard, disable_preview=True)


# ==============================================================================
# PILIH PAKET & KATEGORI
# ==============================================================================
def paket_kategori_handler(cb: dict):
    user = cb["from"]
    user_id = user["id"]
    nama = texts.bersihkan_nama(user)
    data = cb["data"]
    cb_msg = cb.get("message") or {}
    chat_id = (cb_msg.get("chat") or {}).get("id") or user_id
    msg_id = cb_msg.get("message_id")

    user_data = db.find_user(user_id) or {"selected": [], "limit": 0, "negara": "Indonesia", "step": "start"}
    selected = list(user_data.get("selected", []))
    limit = user_data.get("limit", 0)
    negara = user_data.get("negara", "Indonesia")
    step = user_data.get("step", "start")

    if data.startswith("paket_"):
        tg_api.answer_cb(cb["id"])
        limit = int(data.split("_", 1)[1])

        if limit == 11:
            db.update_user(
                user_id,
                {"limit": 11, "selected": list(config.KATEGORI_LIST), "step": "payment"},
                upsert=True,
            )
            try:
                tg_api.delete_msg(chat_id, msg_id)
            except Exception:
                pass
            kirim_menu_pembayaran(user_id, nama, negara, 11, config.KATEGORI_LIST)
            return

        db.update_user(
            user_id,
            {"limit": limit, "selected": [], "step": "choosing"},
            upsert=True,
        )
        teks = (
            f"Silahkan pilih <b>{limit} kategori</b> dibawah ini (Terpilih: <b>0/{limit}</b>).\n"
            f"<i>Begitu pas {limit} kategori dipilih, otomatis lanjut ke pembayaran.</i>"
        )
        try:
            tg_api.delete_msg(chat_id, msg_id)
        except Exception:
            pass
        tg_api.send_msg(user_id, teks, reply_markup=texts.get_category_keyboard([]))

    elif data.startswith("cat_"):
        if step != "choosing" or limit <= 0:
            tg_api.answer_cb(cb["id"], "Silakan pilih paket terlebih dahulu.", show_alert=True)
            return

        cat_name = data[4:]
        if cat_name in selected:
            selected.remove(cat_name)
        else:
            if len(selected) >= limit:
                tg_api.answer_cb(cb["id"], f"❌ Maksimal {limit} kategori!", show_alert=True)
                return
            selected.append(cat_name)

        tg_api.answer_cb(cb["id"])

        if len(selected) == limit:
            db.update_user(user_id, {"selected": selected, "step": "payment"})
            try:
                tg_api.delete_msg(chat_id, msg_id)
            except Exception:
                pass
            kirim_menu_pembayaran(user_id, nama, negara, limit, selected)
            return

        db.update_user(user_id, {"selected": selected})
        teks_progress = (
            f"Silahkan pilih <b>{limit} kategori</b> dibawah ini (Terpilih: <b>{len(selected)}/{limit}</b>).\n"
            f"<i>Begitu pas {limit} kategori dipilih, otomatis lanjut ke pembayaran.</i>"
        )
        try:
            tg_api.edit_msg(chat_id, msg_id, teks_progress, reply_markup=texts.get_category_keyboard(selected))
        except Exception:
            tg_api.edit_reply_markup(chat_id, msg_id, reply_markup=texts.get_category_keyboard(selected))


# ==============================================================================
# PILIH METODE PEMBAYARAN + NOTIF CALON ORDERAN KE ADMIN
# ==============================================================================
def bayar_handler(cb: dict):
    user = cb["from"]
    user_id = user["id"]
    nama_user = texts.bersihkan_nama(user)
    nama_safe = html.escape(nama_user)
    tg_username = user.get("username") or ""
    username_display = texts.format_username_display_html(user_id, tg_username)
    metode = cb["data"].split("_", 1)[1]
    cb_msg = cb.get("message") or {}
    chat_id = (cb_msg.get("chat") or {}).get("id") or user_id
    msg_id = cb_msg.get("message_id")

    tg_api.answer_cb(cb["id"])

    user_data = db.find_user(user_id) or {}
    limit = user_data.get("limit", 4)
    negara = user_data.get("negara", "Indonesia")
    selected = user_data.get("selected", [])
    list_teks = "\n".join([f"- {html.escape(c)}" for c in selected]) if selected else "-"

    if negara == "Malaysia":
        nominal_str = "17 RM" if limit == 4 else ("24 RM" if limit == 7 else "49 RM")
    else:
        nominal_str = "20.000 IDR" if limit == 4 else ("49.000 IDR" if limit == 7 else "79.000 IDR")

    mode_fu_info = (
        "🟢 <i>Klik tombol 1–6 untuk langsung chat &amp; isi teks follow-up ke user:</i>"
        if tg_username
        else "🟡 <i>User tanpa @username: klik tombol 1–6 agar bot kirim follow-up langsung ke DM user:</i>"
    )

    notif_calon_order = (
        f"🛒 <b>CALON ORDERAN MASUK (TAHAP PEMBAYARAN)!</b>\n"
        f"User sudah memilih metode bayar dan bersiap transfer.\n\n"
        f"• <b>Nama:</b> {nama_safe}\n"
        f"• <b>Username:</b> {username_display}\n"
        f"• <b>User ID:</b> <code>{user_id}</code>\n"
        f"• <b>Negara:</b> {html.escape(negara)}\n"
        f"• <b>Metode Bayar:</b> {html.escape(metode)} ({html.escape(nominal_str)})\n"
        f"• <b>Paket:</b> {limit} Kategori\n"
        f"• <b>Pilihan Kategori:</b>\n{list_teks}\n\n"
        f"{mode_fu_info}"
    )
    kb_followup = texts.get_admin_followup_keyboard(
        user_id=user_id,
        tg_username=tg_username,
        nama_user=nama_user,
        limit=limit,
        metode=metode,
        nominal_str=nominal_str,
        selected=selected,
    )

    notif_msgs = []
    try:
        sent_admin = tg_api.send_msg(config.ADMIN_ID, notif_calon_order, reply_markup=kb_followup)
        if sent_admin:
            notif_msgs.append({
                "chat_id": config.ADMIN_ID,
                "message_id": sent_admin["message_id"],
                "text": notif_calon_order,
                "format": "html",
            })
    except Exception as e:
        print(f"Gagal kirim notif calon order ke ADMIN_ID: {e}")

    try:
        if config.ADMIN_UTAMA_ID and config.ADMIN_UTAMA_ID != config.ADMIN_ID:
            sent_utama = tg_api.send_msg(config.ADMIN_UTAMA_ID, notif_calon_order, reply_markup=kb_followup)
            if sent_utama:
                notif_msgs.append({
                    "chat_id": config.ADMIN_UTAMA_ID,
                    "message_id": sent_utama["message_id"],
                    "text": notif_calon_order,
                    "format": "html",
                })
    except Exception as e:
        print(f"Gagal kirim notif calon order ke ADMIN_UTAMA_ID: {e}")

    db.update_user(
        user_id,
        {
            "step": "nunggu_transfer",
            "metode": metode,
            "nominal_str": nominal_str,
            "nama": nama_user,
            "tg_username": tg_username,
            "followup_done": False,
            "notif_msgs": notif_msgs,
        },
        upsert=True,
    )

    if metode == "BRI":
        teks_rek = (
            "💳 <b>Bank Rakyat Indonesia (BRI)</b>\n"
            "Name bank : Bank Rakyat Indonesia (BRI)\n"
            "Account Number : <code>575801004503509</code>\n"
            "atas nama : Adi Putra\n\n"
            f"Silahkan transfer senilai <b>{nominal_str}</b> ke rekening di atas.\n"
            "<i>(Ketuk angka rekening untuk menyalin)</i>"
        )
        pesan = (
            f"Horee, tinggal selangkah lagi kamu akan jadi member vip kami.\n\n"
            f"Silahkan transfer senilai <b>{nominal_str}</b> ke:\n\n"
            f"{teks_rek}\n\n"
            "📸 <b>Silakan kirimkan FOTO bukti pembayaran valid ke chat ini sekarang.</b>"
        )
        tg_api.edit_msg(chat_id, msg_id, pesan)

    elif metode == "DANA":
        teks_rek = "🟦 <b>DANA</b>\nAtas Nama: <b>ADI PUTRA</b>\nNo. Handphone: <code>085273339163</code>"
        tg_api.edit_msg(
            chat_id,
            msg_id,
            f"Horee, tinggal selangkah lagi kamu akan jadi member vip.\n"
            f"Silahkan transfer senilai <b>{nominal_str}</b> ke:\n\n"
            f"{teks_rek}\n\n"
            "📸 <b>Kirimkan FOTO bukti pembayaran valid ke chat ini.</b>",
        )

    elif metode == "SHOPEE":
        teks_rek = "🟧 <b>ShopeePay</b>\nAtas Nama: <b>SARTINI</b>\nNo. Handphone: <code>089681515908</code>"
        tg_api.edit_msg(
            chat_id,
            msg_id,
            f"Horee, tinggal selangkah lagi kamu akan jadi member vip.\n"
            f"Silahkan transfer senilai <b>{nominal_str}</b> ke:\n\n"
            f"{teks_rek}\n\n"
            "📸 <b>Kirimkan FOTO bukti pembayaran valid ke chat ini.</b>",
        )

    elif metode == "QRIS":
        if negara == "Malaysia":
            qris_terpilih = (
                config.QRIS_MALAY_17RM if limit == 4 else (config.QRIS_MALAY_24RM if limit == 7 else config.QRIS_MALAY_49RM)
            )
        else:
            qris_terpilih = (
                config.FOTO_QRIS_20K if limit == 4 else (config.FOTO_QRIS_49K if limit == 7 else config.FOTO_QRIS_79K)
            )

        caption_teks = (
            f"🟩 <b>Silahkan scan Barcode QRIS di atas untuk membayar {nominal_str}.</b>\n\n"
            "📸 <b>Setelah itu, kirimkan FOTO bukti pembayaran ke chat ini.</b>"
        )
        try:
            tg_api.delete_msg(chat_id, msg_id)
        except Exception:
            pass
        try:
            tg_api.send_photo(user_id, qris_terpilih, caption=caption_teks)
        except Exception:
            tg_api.send_msg(
                user_id,
                f"🟩 <b>Link QRIS ({nominal_str}):</b>\n{qris_terpilih}\n\n"
                "📸 <b>Kirimkan FOTO bukti pembayaran ke chat ini.</b>",
            )


# ==============================================================================
# TOMBOL ADMIN: FOLLOW-UP (USER TANPA @USERNAME)
# ==============================================================================
def admin_followup_send_handler(cb: dict, code: str, target_id: int):
    if not is_admin_user(cb["from"]):
        tg_api.answer_cb(cb["id"], "⚠️ Khusus Admin!", show_alert=True)
        return

    target_data = db.find_user(target_id)
    if target_data and target_data.get("followup_done"):
        tg_api.answer_cb(cb["id"], "ℹ️ User ini sudah ditandai Sudah Bayar.", show_alert=True)
        return

    if target_data:
        nama_user = target_data.get("nama", "Kakak")
        limit = target_data.get("limit", 4)
        metode = target_data.get("metode", "Transfer/QRIS")
        nominal_str = target_data.get("nominal_str", "20.000 IDR")
        selected = target_data.get("selected", [])
    else:
        fb = _parse_followup_fallback((cb.get("message") or {}).get("text", ""))
        nama_user = fb["nama"]
        limit = fb["limit"]
        metode = fb["metode"]
        nominal_str = fb["nominal_str"]
        selected = fb["selected"]

    scripts = texts.build_followup_scripts(nama_user, limit, metode, nominal_str, selected)
    pesan_fu = scripts.get(code)
    if not pesan_fu:
        tg_api.answer_cb(cb["id"])
        return

    try:
        tg_api.send_msg(target_id, pesan_fu, parse_mode=None)
        tg_api.answer_cb(cb["id"], f"✅ Follow-up ({code.upper()}) berhasil dikirim bot ke DM {nama_user}!", show_alert=True)
    except Exception as e:
        tg_api.answer_cb(cb["id"], f"❌ Gagal mengirim ke user: {e}", show_alert=True)


# ==============================================================================
# TOMBOL ADMIN: SUDAH BAYAR MANUAL
# ==============================================================================
def admin_sudah_bayar_handler(cb: dict, target_id: int):
    if not is_admin_user(cb["from"]):
        tg_api.answer_cb(cb["id"], "⚠️ Khusus Admin!", show_alert=True)
        return

    target_data = db.find_user(target_id) or {}
    tg_username = target_data.get("tg_username", "")
    db.update_user(target_id, {"followup_done": True}, upsert=True)

    cb_msg = cb.get("message") or {}
    teks_lama = cb_msg.get("text") or ""
    if "✅ STATUS: SUDAH BAYAR" not in teks_lama:
        teks_baru = f"{html.escape(teks_lama)}\n\n✅ <b>STATUS: SUDAH BAYAR (Follow-up selesai untuk user ini)</b>"
        try:
            tg_api.edit_msg(
                (cb_msg.get("chat") or {}).get("id"),
                cb_msg.get("message_id"),
                teks_baru,
                reply_markup=texts.get_admin_chat_user_keyboard(tg_username),
            )
        except Exception:
            pass

    tg_api.answer_cb(cb["id"], "✅ Ditandai Sudah Bayar! Follow-up untuk user ini selesai.", show_alert=True)


# ==============================================================================
# FOTO BUKTI TRANSFER: FORWARD KE ADMIN + AUTO-SELESAI FOLLOW-UP + 7 GRUP VIP
# ==============================================================================
def terima_bukti(msg: dict):
    user = msg["from"]
    user_id = user["id"]
    msg_id = msg["message_id"]
    chat_id = msg["chat"]["id"]
    nama_user = texts.bersihkan_nama(user)
    nama_safe = html.escape(nama_user)
    tg_username = user.get("username") or ""
    username_display = texts.format_username_display_html(user_id, tg_username)

    user_data = db.find_user(user_id)
    if not user_data or user_data.get("step") != "nunggu_transfer":
        return

    limit = user_data.get("limit")
    selected = user_data.get("selected", [])
    metode = user_data.get("metode", "Unknown")
    negara = user_data.get("negara", "Indonesia")
    nominal_str = user_data.get("nominal_str", "-")
    list_teks = "\n".join([f"- {html.escape(c)}" for c in selected]) if selected else "-"

    # 1. Otomatis update pesan calon orderan sebelumnya di chat admin menjadi SUDAH BAYAR
    notif_msgs = user_data.get("notif_msgs", [])
    kb_chat_user = texts.get_admin_chat_user_keyboard(tg_username)
    for item in notif_msgs:
        try:
            teks_asal = _format_stored_notif_for_html(item)
            teks_selesai = f"{teks_asal}\n\n✅ <b>STATUS: SUDAH BAYAR (Otomatis terdeteksi dari bukti transfer)</b>"
            tg_api.edit_msg(
                item["chat_id"],
                item["message_id"],
                teks_selesai,
                reply_markup=kb_chat_user,
            )
        except Exception as e:
            print(f"Gagal auto-update pesan calon orderan: {e}")

    # 2. Forward foto bukti transfer langsung ke admin + detail pesanan
    info_bukti_admin = (
        "🔔 <b>BUKTI TRANSFER DITERUSKAN (OTOMATIS SELESAI)!</b>\n"
        f"• <b>Dari User ID:</b> <code>{user_id}</code>\n"
        f"• <b>Username:</b> {username_display}\n"
        f"• <b>Nama:</b> {nama_safe}\n"
        f"• <b>Metode:</b> {html.escape(metode)} ({html.escape(nominal_str)})\n"
        f"• <b>Negara:</b> {html.escape(negara)}\n"
        f"• <b>Paket:</b> {limit} Kategori\n"
        f"• <b>Pilihan Kategori:</b>\n{list_teks}"
    )

    try:
        fwd_admin = tg_api.forward_msg(config.ADMIN_ID, chat_id, msg_id)
        tg_api.send_msg(
            config.ADMIN_ID,
            info_bukti_admin,
            reply_to=fwd_admin["message_id"] if fwd_admin else None,
            reply_markup=kb_chat_user,
        )
    except Exception as e:
        print(f"Gagal teruskan bukti ke ADMIN_ID: {e}")

    try:
        if config.ADMIN_UTAMA_ID and config.ADMIN_UTAMA_ID != config.ADMIN_ID:
            fwd_utama = tg_api.forward_msg(config.ADMIN_UTAMA_ID, chat_id, msg_id)
            tg_api.send_msg(
                config.ADMIN_UTAMA_ID,
                info_bukti_admin,
                reply_to=fwd_utama["message_id"] if fwd_utama else None,
                reply_markup=kb_chat_user,
            )
        elif not config.ADMIN_UTAMA_ID and config.ADMIN_UTAMA_USERNAME:
            target_un = f"@{config.ADMIN_UTAMA_USERNAME}"
            fwd_utama = tg_api.forward_msg(target_un, chat_id, msg_id)
            tg_api.send_msg(
                target_un,
                info_bukti_admin,
                reply_to=fwd_utama["message_id"] if fwd_utama else None,
                reply_markup=kb_chat_user,
            )
    except Exception as e:
        print(f"Gagal teruskan bukti ke admin utama: {e}")

    # 3. Tandai status user sudah bayar di database
    db.update_user(
        user_id,
        {
            "step": "done_transfer",
            "followup_done": True,
            "nama": nama_user,
            "tg_username": tg_username,
        },
    )

    # 4. Kirim 7 link grup VIP ke user
    tg_api.send_msg(
        user_id,
        texts.get_teks_vip_7_grup(),
        reply_markup=texts.get_keyboard_post_payment(),
        disable_preview=True,
        reply_to=msg_id,
    )


# ==============================================================================
# TAHAP 1 & 2 KLAIM KATEGORI WEB
# ==============================================================================
def klaim_akun_handler(cb: dict):
    user_id = cb["from"]["id"]
    user_data = db.find_user(user_id) or {}
    if user_data.get("step") not in config.PAID_STEPS:
        tg_api.answer_cb(cb["id"], "⚠️ Silakan selesaikan pembayaran terlebih dahulu.", show_alert=True)
        return

    tg_api.answer_cb(cb["id"])
    selected = user_data.get("selected", [])
    db.update_user(user_id, {"step": "bikin_username"})
    tg_api.send_msg(
        user_id,
        texts.get_teks_step1_web(selected),
        reply_markup=texts.get_keyboard_step1_web(),
        disable_preview=True,
    )


def belum_daftar_web_handler(cb: dict):
    user_id = cb["from"]["id"]
    user_data = db.find_user(user_id) or {}
    if user_data.get("step") not in config.PAID_STEPS:
        tg_api.answer_cb(cb["id"], "⚠️ Silakan selesaikan pembayaran terlebih dahulu.", show_alert=True)
        return

    tg_api.answer_cb(cb["id"])
    db.update_user(user_id, {"step": "bikin_username"})
    tg_api.send_msg(
        user_id,
        texts.get_teks_step2_register(),
        reply_markup=texts.get_keyboard_step2_register(),
        disable_preview=True,
    )


# ==============================================================================
# TOMBOL ADMIN: KONFIRMASI AKTIVASI WEB (KHUSUS 1 USER TERKAIT)
# ==============================================================================
def konfirmasi_web_admin_handler(cb: dict, target_id: int):
    if not is_admin_user(cb["from"]):
        tg_api.answer_cb(cb["id"], "⚠️ Khusus Admin!", show_alert=True)
        return

    cb_msg = cb.get("message") or {}
    teks_lama = cb_msg.get("text") or ""
    target_data = db.find_user(target_id) or {}
    raw_web_un = target_data.get("temp_username") or _parse_web_username_fallback(teks_lama)
    web_username = html.escape(str(raw_web_un))
    tg_username = target_data.get("tg_username", "")

    pesan_vip_aktif_user = (
        "🎉 <b>SELAMAT! AKTIVASI WEB VIP ZONA NYAMAN KAMU SUDAH BERHASIL!</b> 🎉\n\n"
        f"Halo kak! Akun website kamu (<b><code>{web_username}</code></b>) sudah dikonfirmasi oleh admin dan resmi berstatus <b>Member VIP/Premium</b> ✨\n\n"
        "🔎 <b>Cara Cek &amp; Mulai Menonton di Website:</b>\n"
        "1️⃣ Klik tombol <b>👑 Buka Halaman Profil VIP</b> di bawah ini (atau refresh halaman website jika sudah terbuka).\n"
        "2️⃣ Pastikan di profil kamu sudah muncul tanda <b>Centang Ungu</b> sebagai ciri akun VIP sudah aktif.\n"
        "3️⃣ Gulir ke bagian <b>Kategori VIP</b> di bawah halaman profil—semua kategori pilihan kamu sudah terbuka dan tinggal klik <b>Tonton Video</b> untuk menonton sepuasnya tanpa iklan!\n\n"
        "👉 <b>Link Profil VIP:</b> https://zonanyaman.web.id/filmku/profile.php\n\n"
        "Selamat menikmati tontonan VIP kamu ya kak! 🥰"
    )
    kb_user_profile = {
        "inline_keyboard": [
            [{"text": "👑 Buka Halaman Profil VIP", "url": "https://zonanyaman.web.id/filmku/profile.php"}]
        ]
    }

    try:
        tg_api.send_msg(target_id, pesan_vip_aktif_user, reply_markup=kb_user_profile, disable_preview=True)
    except Exception as e:
        tg_api.answer_cb(cb["id"], f"❌ Gagal mengirim pesan ke user {target_id}: {e}", show_alert=True)
        return

    db.update_user(target_id, {"step": "vip_aktif", "web_verified": True, "temp_username": raw_web_un}, upsert=True)

    if "✅ STATUS: SUDAH DIKONFIRMASI" not in teks_lama:
        teks_baru_admin = f"{html.escape(teks_lama)}\n\n✅ <b>STATUS: SUDAH DIKONFIRMASI &amp; INFO VIP TERKIRIM KE USER</b>"
        try:
            tg_api.edit_msg(
                (cb_msg.get("chat") or {}).get("id"),
                cb_msg.get("message_id"),
                teks_baru_admin,
                reply_markup=texts.get_admin_chat_user_keyboard(tg_username),
            )
        except Exception:
            pass

    tg_api.answer_cb(cb["id"], "✅ Berhasil! Ucapan selamat & link Profil VIP sudah dikirim ke user tersebut.", show_alert=True)


# ==============================================================================
# COMMAND ADMIN TAMBAHAN (TIDAK MENGGANGGU ALUR PELANGGAN SAMA SEKALI)
# ==============================================================================
def admin_status_handler(msg: dict):
    chat_id = msg["chat"]["id"]
    stats = db.get_stats()
    uptime_min = int((time.time() - config.START_TIME_TS) // 60)
    db_info = (
        "SQLite lokal + Sinkron MySQL (aman restart)"
        if db.remote_enabled()
        else "SQLite lokal saja (wajib /backup sebelum redeploy Render!)"
    )
    tg_api.send_msg(
        chat_id,
        "🩺 <b>Status Bot CS &amp; Kasir ZonaNyaman</b>\n\n"
        f"⚙️ Versi: <code>{config.BOT_VERSION}</code> | Bot ID: <code>{config.BOT_ID}</code> | <code>#{config.SESSION_ID}</code>\n"
        f"⏱️ Uptime: <code>{uptime_min}m</code>\n"
        f"💾 Database: <code>{db_info}</code>\n"
        f"👥 Total User: <code>{stats['total']}</code>\n"
        f"⏳ Menunggu Transfer: <code>{stats['waiting']}</code>\n"
        f"💰 Sudah Bayar / VIP: <code>{stats['paid']}</code> (Web Aktif: <code>{stats['vip_aktif']}</code>)\n\n"
        "Command admin: <code>/status</code>, <code>/backup</code>, <code>/restore</code> (balas file .json).",
        reply_to=msg["message_id"],
    )


def admin_backup_handler(msg: dict):
    chat_id = msg["chat"]["id"]
    users = db.export_all()
    payload = {
        "service": "bot-cs-kasir-zonanyaman",
        "bot_id": config.BOT_ID,
        "exported_at": datetime.now(_WIB).strftime("%Y-%m-%d %H:%M:%S WIB"),
        "users": users,
    }
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    ts = datetime.now(_WIB).strftime("%Y%m%d_%H%M%S")
    caption = (
        "💾 <b>Backup Data Bot CS &amp; Kasir</b>\n"
        f"👥 Total user tersimpan: <code>{len(users)}</code>\n"
        "Setelah redeploy Render, balas (reply) file ini dengan <code>/restore</code>."
    )
    tg_api.tg_send_file(chat_id, f"backup_cs_{config.BOT_ID}_{ts}.json", raw, caption=caption)


def admin_restore_handler(msg: dict):
    chat_id = msg["chat"]["id"]
    msg_id = msg["message_id"]
    target = msg.get("reply_to_message") or msg
    doc = target.get("document")
    if not doc or not (doc.get("file_name") or "").lower().endswith(".json"):
        tg_api.send_msg(
            chat_id,
            "Balas (reply) file <code>.json</code> dari <code>/backup</code> dengan perintah <code>/restore</code>.",
            reply_to=msg_id,
        )
        return
    try:
        raw = tg_api.tg_download_file(doc["file_id"])
        data = json.loads(raw.decode("utf-8"))
        users = data.get("users") if isinstance(data, dict) else (data if isinstance(data, list) else None)
        if not isinstance(users, list):
            raise ValueError("Format JSON backup tidak dikenali")
        imported = db.import_all(users)
        tg_api.send_msg(
            chat_id,
            f"✅ <b>Restore berhasil!</b> <code>{imported}</code> data user berhasil dipulihkan.",
            reply_to=msg_id,
        )
    except Exception as err:
        tg_api.send_msg(
            chat_id,
            f"❌ Gagal restore backup: <code>{html.escape(str(err))}</code>",
            reply_to=msg_id,
        )


# ==============================================================================
# TEXT HANDLER (ADMIN REPLY & MEMBER VIP SETELAH BAYAR)
# ==============================================================================
def text_handler(msg: dict):
    user = msg["from"]
    user_id = user["id"]
    msg_id = msg["message_id"]
    teks_msg = (msg.get("text") or "").strip()
    if not teks_msg:
        return

    if is_admin_user(user):
        replied = msg.get("reply_to_message")
        if replied:
            replied_text = replied.get("text") or replied.get("caption") or ""
            match_id = re.search(r"ID:\s*`?(\d+)`?", replied_text)
            if match_id:
                try:
                    target_id = int(match_id.group(1))
                    tg_api.send_msg(
                        target_id,
                        f"👨‍💻 <b>Pesan dari Admin:</b>\n\n{html.escape(teks_msg)}",
                    )
                    tg_api.send_msg(user_id, "✅ Pesan berhasil diteruskan ke user tersebut.", reply_to=msg_id)
                    return
                except Exception as e:
                    tg_api.send_msg(user_id, f"❌ Gagal meneruskan pesan: {html.escape(str(e))}", reply_to=msg_id)
                    return
            else:
                tg_api.send_msg(
                    user_id,
                    "⚠️ Pesan yang kamu reply bukan format pertanyaan dari bot. (Tidak ada ID User).",
                    reply_to=msg_id,
                )
                return
        else:
            tg_api.send_msg(
                user_id,
                "⚠ <b>INFO ADMIN:</b>\n"
                "Untuk membalas pesan user, Anda <b>HARUS</b> me-reply pesan dari user tersebut terlebih dahulu. "
                "Pesan biasa dari akun admin tidak akan diproses oleh bot.",
                reply_to=msg_id,
            )
            return

    user_data = db.find_user(user_id) or {}
    step = user_data.get("step", "start")
    negara = user_data.get("negara", "Indonesia")
    selected = user_data.get("selected", [])
    limit = user_data.get("limit", 0)
    nama_user = texts.bersihkan_nama(user)
    nama_safe = html.escape(nama_user)
    tg_username = user.get("username") or ""
    username_display = texts.format_username_display_html(user_id, tg_username)

    # PROTEKSI MUTLAK: JIKA BELUM KIRIM FOTO BUKTI PEMBAYARAN -> DIAM (ANTI-SPAM)
    if step not in config.PAID_STEPS:
        return

    intent = texts.cari_intent_post_payment(teks_msg)

    if intent == "TANYA_WEB_AKUN":
        db.update_user(user_id, {"step": "bikin_username"})
        tg_api.send_msg(
            user_id,
            texts.get_teks_step1_web(selected),
            reply_markup=texts.get_keyboard_step1_web(),
            disable_preview=True,
            reply_to=msg_id,
        )
        return

    if step == "bikin_username":
        if intent == "BELUM_MASUK":
            tg_api.send_msg(
                user_id,
                "⏳ Jika kakak sudah klik link 7 grup di atas tapi belum masuk, mohon tunggu sebentar ya karena sedang dalam <b>antrian konfirmasi admin</b>.\n\n"
                "Untuk klaim akses website, silakan ketik <b>USERNAME</b> yang sudah kakak daftarkan di web di bawah ini 👇",
                reply_markup=texts.get_keyboard_post_payment(),
                disable_preview=True,
                reply_to=msg_id,
            )
            return

        if not teks_msg.isalnum():
            tg_api.send_msg(
                user_id,
                "❌ Username hanya boleh <b>huruf dan angka tanpa spasi</b> ya kak.\n"
                "Jika belum daftar di web, silakan klik tombol <b>📝 Saya Belum Daftar di Web</b> di atas atau ketik ulang <b>USERNAME</b> kakak:",
                disable_preview=True,
                reply_to=msg_id,
            )
            return

        username_user = teks_msg
        list_teks = html.escape(", ".join(selected)) if selected else "-"
        pesan_admin_web = (
            "🔐 <b>PENGAJUAN AKTIVASI AKUN WEB!</b>\n"
            f"• <b>Dari ID:</b> <code>{user_id}</code>\n"
            f"• <b>Nama:</b> {nama_safe}\n"
            f"• <b>Username TG:</b> {username_display}\n"
            f"• <b>Negara:</b> {html.escape(negara)}\n"
            f"• <b>Paket:</b> {limit} Kategori\n"
            f"• <b>Kategori:</b> {list_teks}\n"
            f"• <b>Username Web:</b> <code>{html.escape(username_user)}</code>"
        )

        admin_buttons = [
            [{"text": "✅ Konfirmasi Aktivasi Web", "callback_data": f"acc_web_{user_id}"}]
        ]
        if tg_username:
            admin_buttons.append(
                [{"text": "💬 Chat Pribadi User", "url": f"https://t.me/{tg_username}"}]
            )
        kb_admin_web = {"inline_keyboard": admin_buttons}

        try:
            tg_api.send_msg(config.ADMIN_ID, pesan_admin_web, reply_markup=kb_admin_web)
        except Exception as e:
            print(f"Gagal kirim username web ke ADMIN_ID: {e}")

        try:
            if config.ADMIN_UTAMA_ID and config.ADMIN_UTAMA_ID != config.ADMIN_ID:
                tg_api.send_msg(config.ADMIN_UTAMA_ID, pesan_admin_web, reply_markup=kb_admin_web)
        except Exception as e:
            print(f"Gagal kirim username web ke ADMIN_UTAMA_ID: {e}")

        db.update_user(
            user_id,
            {
                "step": "selesai",
                "temp_username": username_user,
                "nama": nama_user,
                "tg_username": tg_username,
            },
        )

        tg_api.send_msg(
            user_id,
            f"✅ Username <b><code>{html.escape(username_user)}</code></b> sudah kami terima dan diteruskan ke admin!\n\n"
            "⏳ Mohon ditunggu ya kak untuk dikonfirmasi &amp; diaktifkan kategori premiumnya di website dalam waktu maksimal <b>1x24 jam</b> 🙏",
            reply_markup=texts.get_keyboard_post_payment(),
            reply_to=msg_id,
        )
        return

    if intent == "BELUM_MASUK":
        tg_api.send_msg(
            user_id,
            "⏳ <b>Mohon tunggu sebentar ya kak!</b>\n\n"
            "Permintaan masuk grup VIP kakak sudah masuk dalam <b>antrian konfirmasi admin</b> dan sedang diproses satu per satu. Pastikan kakak sudah mengklik link 7 grup VIP yang dikirimkan di atas ya 🙏",
            reply_markup=texts.get_keyboard_post_payment(),
            reply_to=msg_id,
        )
        return

    if intent == "AKUN_WEB_PROSES":
        tg_api.send_msg(
            user_id,
            "🔐 <b>Status Aktivasi Akun Website:</b>\n\n"
            "Username web kakak sudah diteruskan ke admin dan sedang dalam proses konfirmasi (maksimal <b>1x24 jam</b>). Silakan cek &amp; <b>Refresh</b> berkala di halaman profil:\n"
            "👉 https://zonanyaman.web.id/filmku/profile.php",
            reply_markup=texts.get_keyboard_post_payment(),
            disable_preview=True,
            reply_to=msg_id,
        )
        return

    if intent == "LINK_RUSAK":
        tg_api.send_msg(
            user_id,
            "🛡️ Silakan gabung ke <b>Grup Garansi</b> (<code>https://t.me/+4qhPh0ikY8diMjI9</code>) yang ada di daftar 7 grup VIP di atas, atau klik tombol di bawah jika butuh bantuan admin 👇",
            reply_markup=texts.get_keyboard_post_payment(),
            disable_preview=True,
            reply_to=msg_id,
        )
        return

    try:
        pesan_ke_admin = (
            "💬 <b>PERTANYAAN MEMBER VIP</b>\n"
            f"ID: <code>{user_id}</code>\n"
            f"Nama: {nama_safe}\n"
            f"Username TG: {username_display}\n"
            f"Negara: {html.escape(negara)}\n"
            f"Step: {html.escape(step)}\n\n"
            f"{html.escape(teks_msg)}"
        )
        kb_chat_user = texts.get_admin_chat_user_keyboard(tg_username)

        if config.ADMIN_UTAMA_ID and config.ADMIN_UTAMA_ID != config.ADMIN_ID:
            tg_api.send_msg(config.ADMIN_UTAMA_ID, pesan_ke_admin, reply_markup=kb_chat_user)
        elif not config.ADMIN_UTAMA_ID and config.ADMIN_UTAMA_USERNAME:
            tg_api.send_msg(f"@{config.ADMIN_UTAMA_USERNAME}", pesan_ke_admin, reply_markup=kb_chat_user)

        tg_api.send_msg(config.ADMIN_ID, pesan_ke_admin, reply_markup=kb_chat_user)

        now = time.time()
        should_reply = False
        with _fallback_lock:
            if now - last_fallback_time.get(user_id, 0.0) > config.FALLBACK_COOLDOWN_SECONDS:
                last_fallback_time[user_id] = now
                should_reply = True
        if should_reply:
            tg_api.send_msg(
                user_id,
                "⏳ Pesan kakak sudah diteruskan ke Admin. Mohon tunggu sebentar ya karena sedang dalam antrian proses 🙏",
                reply_markup=texts.get_keyboard_post_payment(),
                reply_to=msg_id,
            )
    except Exception as e:
        print(f"Gagal mem-forward pesan user ke admin: {e}")


# ==============================================================================
# DISPATCHER
# ==============================================================================
def safe_exec(fn, *args):
    try:
        fn(*args)
    except Exception as err:
        print(f"[ERR] {fn.__name__}: {type(err).__name__}: {err}")


def handle_callback(cb: dict):
    data = cb.get("data") or ""
    if data.startswith("negara_"):
        pilih_negara_handler(cb)
    elif data.startswith(("paket_", "cat_")):
        paket_kategori_handler(cb)
    elif data.startswith("bayar_"):
        bayar_handler(cb)
    elif data == "klaim_akun":
        klaim_akun_handler(cb)
    elif data == "belum_daftar_web":
        belum_daftar_web_handler(cb)
    else:
        m_fu = re.match(r"^fu_(f[1-6])_(\d+)$", data)
        if m_fu:
            admin_followup_send_handler(cb, m_fu.group(1), int(m_fu.group(2)))
            return
        m_done = re.match(r"^done_pay_(\d+)$", data)
        if m_done:
            admin_sudah_bayar_handler(cb, int(m_done.group(1)))
            return
        m_acc = re.match(r"^acc_web_(\d+)$", data)
        if m_acc:
            konfirmasi_web_admin_handler(cb, int(m_acc.group(1)))
            return
        tg_api.answer_cb(cb["id"])


def dispatch_message(msg: dict, executor):
    chat = msg.get("chat") or {}
    if chat.get("type") != "private":
        return
    user_obj = msg.get("from")
    if not user_obj or user_obj.get("is_bot"):
        return

    raw_text = (msg.get("text") or msg.get("caption") or "").strip()
    if raw_text.startswith("/"):
        first = raw_text.split(None, 1)[0][1:].split("@", 1)[0].lower()
        if first == "start":
            executor.submit(safe_exec, start_cs, msg)
            return
        if is_admin_user(user_obj):
            if first in ("status", "statusbot"):
                executor.submit(safe_exec, admin_status_handler, msg)
                return
            if first == "backup":
                executor.submit(safe_exec, admin_backup_handler, msg)
                return
            if first == "restore":
                executor.submit(safe_exec, admin_restore_handler, msg)
                return

    if msg.get("photo"):
        executor.submit(safe_exec, terima_bukti, msg)
        return

    if msg.get("text"):
        executor.submit(safe_exec, text_handler, msg)
