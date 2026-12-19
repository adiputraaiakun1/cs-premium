import json
import os
import tempfile
import unittest
from unittest import mock

import config
import db
import handlers
import texts
import tg_api


class TestCSBotNoMongo(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._orig_path = config.STATE_DB_PATH
        self._orig_url = config.REMOTE_API_URL
        self._orig_key = config.REMOTE_API_KEY
        config.STATE_DB_PATH = os.path.join(self._tmpdir.name, "test_cs.db")
        config.REMOTE_API_URL = ""
        config.REMOTE_API_KEY = ""
        db.close_db()
        db.init_db()
        handlers.last_fallback_time.clear()

    def tearDown(self):
        db.close_db()
        config.STATE_DB_PATH = self._orig_path
        config.REMOTE_API_URL = self._orig_url
        config.REMOTE_API_KEY = self._orig_key
        self._tmpdir.cleanup()

    def test_exact_payment_and_group_links(self):
        self.assertEqual(config.FOTO_QRIS_20K, "https://ibb.co.com/5XTgGbkW")
        self.assertEqual(config.FOTO_QRIS_49K, "https://ibb.co.com/RkQ2wkFz")
        self.assertEqual(config.FOTO_QRIS_79K, "https://ibb.co.com/N6T5xJnm")
        self.assertEqual(len(config.KATEGORI_LIST), 11)
        vip = texts.get_teks_vip_7_grup()
        for url in [
            "https://t.me/+4qhPh0ikY8diMjI9",
            "https://t.me/+wY1ePbPhQ_Y3ZGU1",
            "https://t.me/+2MB-BDzvzeI5NTI1",
            "https://t.me/+bwCEUwARN4I5MDFl",
            "https://t.me/+RhZiSIEIUMs1MGRl",
            "https://t.me/+Zsd6uwfZXdkyZmY1",
            "https://t.me/+6AN22K5bMh9jY2I1",
        ]:
            self.assertIn(url, vip)

    def test_sqlite_persistence_across_reopen(self):
        db.update_user(12345, {"step": "done_transfer", "selected": ["VGK"], "nama": "Test"}, upsert=True)
        db.close_db()
        db.init_db()
        loaded = db.find_user(12345)
        self.assertEqual(loaded["step"], "done_transfer")
        self.assertEqual(loaded["selected"], ["VGK"])

    def test_backup_and_restore(self):
        db.update_user(111, {"step": "nunggu_transfer", "nama": "Satu", "limit": 4}, upsert=True)
        db.update_user(222, {"step": "vip_aktif", "nama": "Dua", "temp_username": "dua99"}, upsert=True)

        sent_files = []
        sent_msgs = []
        with mock.patch("tg_api.tg_send_file", side_effect=lambda cid, fn, raw, **kw: sent_files.append((fn, raw))), \
             mock.patch("tg_api.tg_download_file", side_effect=lambda fid: sent_files[0][1]), \
             mock.patch("tg_api.send_msg", side_effect=lambda cid, txt, **kw: sent_msgs.append((cid, txt))):
            handlers.admin_backup_handler({"chat": {"id": config.ADMIN_ID}, "from": {"id": config.ADMIN_ID}, "message_id": 1})
            self.assertEqual(len(sent_files), 1)
            payload = json.loads(sent_files[0][1].decode("utf-8"))
            self.assertEqual(len(payload["users"]), 2)

            # Simulasi Render restart (file SQLite kosong baru)
            db.close_db()
            config.STATE_DB_PATH = os.path.join(self._tmpdir.name, "fresh.db")
            db.init_db()
            self.assertIsNone(db.find_user(222))

            handlers.admin_restore_handler({
                "chat": {"id": config.ADMIN_ID},
                "from": {"id": config.ADMIN_ID},
                "message_id": 2,
                "reply_to_message": {"document": {"file_id": "f1", "file_name": sent_files[0][0]}},
            })
            self.assertEqual(db.find_user(222)["temp_username"], "dua99")
            self.assertEqual(db.find_user(111)["step"], "nunggu_transfer")

    def test_intent_matching(self):
        self.assertEqual(texts.cari_intent_post_payment("min blm msuk nih kpn diacc"), "BELUM_MASUK")
        self.assertEqual(texts.cari_intent_post_payment("pw sama email login web apa"), "TANYA_WEB_AKUN")
        self.assertEqual(texts.cari_intent_post_payment("udh dftr min, kpn web aktif"), "AKUN_WEB_PROSES")
        self.assertEqual(texts.cari_intent_post_payment("linknya eror keblokir"), "LINK_RUSAK")

    def test_pyrogram_md_to_html_preserves_usernames(self):
        raw = "• **Username:** @adi_putra\n• **User ID:** `12345`\n[Tanpa Username — Buka Profil](tg://user?id=12345)\n_Catatan penting_"
        out = tg_api.pyrogram_md_to_html(raw)
        self.assertIn("<b>Username:</b> @adi_putra", out)
        self.assertIn("<code>12345</code>", out)
        self.assertIn('<a href="tg://user?id=12345">Tanpa Username — Buka Profil</a>', out)
        self.assertIn("<i>Catatan penting</i>", out)

    def test_full_checkout_proof_and_web_activation_flow(self):
        sent = []
        edited = []
        forwarded = []
        answers = []

        def fake_send(cid, text, **kw):
            sent.append((cid, text, kw))
            return {"message_id": 100 + len(sent)}

        with mock.patch("tg_api.send_msg", side_effect=fake_send), \
             mock.patch("tg_api.send_photo", side_effect=lambda *a, **kw: {"message_id": 10}), \
             mock.patch("tg_api.edit_msg", side_effect=lambda cid, mid, text, **kw: edited.append((cid, mid, text, kw))), \
             mock.patch("tg_api.edit_caption", side_effect=lambda cid, mid, cap, **kw: edited.append((cid, mid, cap, kw))), \
             mock.patch("tg_api.delete_msg", return_value=True), \
             mock.patch("tg_api.forward_msg", side_effect=lambda to, frm, mid: forwarded.append((to, frm, mid)) or {"message_id": 200}), \
             mock.patch("tg_api.answer_cb", side_effect=lambda cid, text="", show_alert=False: answers.append((cid, text, show_alert))):

            user = {"id": 555001, "first_name": "Budi", "username": ""}
            handlers.start_cs({"from": user, "message_id": 1})
            self.assertEqual(db.find_user(555001)["step"], "start")

            # Silent before payment
            sent.clear()
            handlers.text_handler({"from": user, "message_id": 2, "text": "halo min"})
            self.assertEqual(sent, [])

            handlers.pilih_negara_handler({"id": "c1", "from": user, "data": "negara_Indonesia", "message": {"chat": {"id": 555001}, "message_id": 10}})
            handlers.paket_kategori_handler({"id": "c2", "from": user, "data": "paket_4", "message": {"chat": {"id": 555001}, "message_id": 10}})
            for cat in ["VGK", "MUSCLE BEROTOT", "LOKAL INDONESIA", "BOKEP CAMPURAN"]:
                handlers.paket_kategori_handler({"id": f"c_{cat}", "from": user, "data": f"cat_{cat}", "message": {"chat": {"id": 555001}, "message_id": 11}})
            self.assertEqual(db.find_user(555001)["step"], "payment")

            sent.clear()
            edited.clear()
            handlers.bayar_handler({"id": "c3", "from": user, "data": "bayar_BRI", "message": {"chat": {"id": 555001}, "message_id": 12}})
            self.assertEqual(db.find_user(555001)["step"], "nunggu_transfer")
            self.assertEqual(len(db.find_user(555001)["notif_msgs"]), 2)
            self.assertIn("575801004503509", edited[0][2])

            sent.clear()
            handlers.handle_callback({"id": "c_fu", "from": {"id": config.ADMIN_ID}, "data": "fu_f1_555001", "message": {"chat": {"id": config.ADMIN_ID}, "message_id": 99}})
            self.assertEqual(sent[0][0], 555001)

            sent.clear()
            edited.clear()
            handlers.terima_bukti({"from": user, "chat": {"id": 555001}, "message_id": 20, "photo": [{"file_id": "abc"}]})
            self.assertEqual(db.find_user(555001)["step"], "done_transfer")
            self.assertTrue(db.find_user(555001)["followup_done"])
            self.assertEqual(len(forwarded), 2)
            self.assertTrue(any("STATUS: SUDAH BAYAR" in e[2] for e in edited))
            self.assertTrue(any("7 GRUP VIP" in s[1] for s in sent if s[0] == 555001))

            # /start after payment does NOT reset step
            handlers.start_cs({"from": user, "message_id": 21})
            self.assertEqual(db.find_user(555001)["step"], "done_transfer")

            handlers.handle_callback({"id": "c_kl", "from": user, "data": "klaim_akun", "message": {"chat": {"id": 555001}, "message_id": 22}})
            sent.clear()
            handlers.text_handler({"from": user, "message_id": 23, "text": "budi spasi"})
            self.assertIn("tanpa spasi", sent[0][1])

            sent.clear()
            handlers.text_handler({"from": user, "message_id": 24, "text": "budi123"})
            self.assertEqual(db.find_user(555001)["step"], "selesai")
            self.assertEqual(db.find_user(555001)["temp_username"], "budi123")

            sent.clear()
            handlers.handle_callback({"id": "c_acc", "from": {"id": config.ADMIN_ID}, "data": "acc_web_555001", "message": {"chat": {"id": config.ADMIN_ID}, "message_id": 101, "text": "• Username Web: budi123"}})
            self.assertEqual(db.find_user(555001)["step"], "vip_aktif")
            self.assertTrue(db.find_user(555001)["web_verified"])

            sent.clear()
            handlers.text_handler({
                "from": {"id": config.ADMIN_ID},
                "message_id": 300,
                "text": "Sudah masuk kak",
                "reply_to_message": {"text": "PERTANYAAN MEMBER VIP\nID: 555001\nHalo"},
            })
            self.assertEqual(sent[0][0], 555001)

    def test_admin_buttons_fallback_when_db_empty(self):
        # Simulasi kalau SQLite reset di Render sebelum admin klik tombol follow-up / acc_web
        sent = []
        with mock.patch("tg_api.send_msg", side_effect=lambda cid, txt, **kw: sent.append((cid, txt, kw))), \
             mock.patch("tg_api.edit_msg", return_value=True), \
             mock.patch("tg_api.answer_cb", return_value=True):
            handlers.handle_callback({
                "id": "fu_fb",
                "from": {"id": config.ADMIN_ID},
                "data": "fu_f2_777001",
                "message": {
                    "chat": {"id": config.ADMIN_ID},
                    "message_id": 50,
                    "text": "• Nama: Andi\n• Metode Bayar: DANA (49.000 IDR)\n• Paket: 7 Kategori",
                },
            })
            self.assertEqual(sent[0][0], 777001)
            self.assertIn("Andi", sent[0][1])
            self.assertIn("7 Kategori", sent[0][1])

            sent.clear()
            handlers.handle_callback({
                "id": "acc_fb",
                "from": {"id": config.ADMIN_ID},
                "data": "acc_web_777001",
                "message": {
                    "chat": {"id": config.ADMIN_ID},
                    "message_id": 51,
                    "text": "PENGAJUAN\n• Username Web: andi888",
                },
            })
            self.assertEqual(sent[0][0], 777001)
            self.assertIn("andi888", sent[0][1])


if __name__ == "__main__":
    unittest.main()
