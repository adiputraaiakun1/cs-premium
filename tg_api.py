import hashlib
import hmac
import html
import re
import secrets
import threading
import time

import requests
from requests.adapters import HTTPAdapter

import config


class TelegramAPIError(Exception):
    def __init__(self, code: int, description: str):
        super().__init__(f"[{code}] {description}")
        self.code = code
        self.description = description


shutdown_event = threading.Event()
_thread_local = threading.local()


def get_http_session() -> requests.Session:
    sess = getattr(_thread_local, "session", None)
    if sess is None:
        sess = requests.Session()
        adapter = HTTPAdapter(pool_connections=10, pool_maxsize=10)
        sess.mount("https://", adapter)
        sess.mount("http://", adapter)
        _thread_local.session = sess
    return sess


def tg_api(method, payload=None, retries=3, connect_timeout=10, read_timeout=35):
    url = f"{config.API_BASE}/{method}"
    sess = get_http_session()

    for attempt in range(retries):
        try:
            resp = sess.post(
                url,
                json=payload or {},
                timeout=(connect_timeout, read_timeout),
            )
            try:
                body = resp.json()
            except Exception:
                body = {}

            if resp.status_code == 200 and body.get("ok"):
                return body.get("result")

            code = body.get("error_code", resp.status_code)
            desc = body.get("description", resp.text[:300] or f"HTTP {resp.status_code}")

            if code == 429:
                retry_after = int(body.get("parameters", {}).get("retry_after", 5)) + 1
                print(f"[FLOODWAIT] {method} tunggu {retry_after}s")
                if attempt == retries - 1:
                    raise TelegramAPIError(429, f"Rate limited (retry_after={retry_after}s)")
                if shutdown_event.wait(min(retry_after, 120)):
                    raise TelegramAPIError(499, "Bot shutting down")
                continue

            if code == 400 and "message is not modified" in desc.lower():
                return None

            if code in (400, 401, 403, 404, 409):
                raise TelegramAPIError(code, desc)

            if attempt == retries - 1:
                raise TelegramAPIError(code, desc)
            time.sleep(1.5 * (attempt + 1))

        except TelegramAPIError:
            raise
        except requests.RequestException as err:
            if attempt == retries - 1:
                raise
            print(f"[RETRY {attempt + 1}] {method}: {type(err).__name__}: {err}")
            time.sleep(1.5 * (attempt + 1))
    return None


def tg_send_file(chat_id, filename, file_bytes, caption="", mime_type="application/json", retries=3):
    url = f"{config.API_BASE}/sendDocument"
    sess = get_http_session()
    for attempt in range(retries):
        data = {"chat_id": str(chat_id)}
        if caption:
            data["caption"] = caption
            data["parse_mode"] = "HTML"
        files = {"document": (filename, file_bytes, mime_type)}
        try:
            resp = sess.post(url, data=data, files=files, timeout=(10, 45))
            try:
                body = resp.json()
            except Exception:
                body = {}
            if resp.status_code == 200 and body.get("ok"):
                return body.get("result")
            code = body.get("error_code", resp.status_code)
            desc = body.get("description", resp.text[:300] or f"HTTP {resp.status_code}")
            if code == 429:
                retry_after = int(body.get("parameters", {}).get("retry_after", 5)) + 1
                if attempt == retries - 1:
                    raise TelegramAPIError(429, f"Rate limited (retry_after={retry_after}s)")
                time.sleep(min(retry_after, 120))
                continue
            if attempt == retries - 1:
                raise TelegramAPIError(code, desc)
            time.sleep(1.5 * (attempt + 1))
        except TelegramAPIError:
            raise
        except requests.RequestException:
            if attempt == retries - 1:
                raise
            time.sleep(1.5 * (attempt + 1))
    return None


def tg_download_file(file_id: str) -> bytes:
    info = tg_api("getFile", {"file_id": file_id})
    file_path = info.get("file_path")
    if not file_path:
        raise RuntimeError("file_path tidak ditemukan dari Telegram")
    file_base = f"https://api.telegram.org/file/bot{config.BOT_TOKEN}"
    resp = get_http_session().get(f"{file_base}/{file_path}", timeout=(10, 40))
    resp.raise_for_status()
    return resp.content


def _strip_html_tags(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text or ""))


def send_msg(chat_id, text, reply_markup=None, disable_preview=False, reply_to=None, parse_mode="HTML"):
    payload = {
        "chat_id": chat_id,
        "text": text,
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode
    if disable_preview:
        payload["disable_web_page_preview"] = True
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    if reply_to is not None:
        payload["reply_to_message_id"] = reply_to
    try:
        return tg_api("sendMessage", payload)
    except TelegramAPIError as err:
        if err.code == 400 and "can't parse entities" in err.description.lower() and parse_mode:
            payload.pop("parse_mode", None)
            payload["text"] = _strip_html_tags(text)
            return tg_api("sendMessage", payload)
        raise


def send_photo(chat_id, photo, caption="", reply_markup=None, parse_mode="HTML"):
    payload = {
        "chat_id": chat_id,
        "photo": photo,
        "caption": caption,
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    try:
        return tg_api("sendPhoto", payload)
    except TelegramAPIError as err:
        if err.code == 400 and "can't parse entities" in err.description.lower() and parse_mode:
            payload.pop("parse_mode", None)
            payload["caption"] = _strip_html_tags(caption)
            return tg_api("sendPhoto", payload)
        raise


def edit_msg(chat_id, message_id, text, reply_markup=None, disable_preview=False, parse_mode="HTML"):
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode
    if disable_preview:
        payload["disable_web_page_preview"] = True
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    try:
        return tg_api("editMessageText", payload)
    except TelegramAPIError as err:
        if err.code == 400 and "can't parse entities" in err.description.lower() and parse_mode:
            payload.pop("parse_mode", None)
            payload["text"] = _strip_html_tags(text)
            return tg_api("editMessageText", payload)
        raise


def edit_caption(chat_id, message_id, caption, reply_markup=None, parse_mode="HTML"):
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "caption": caption,
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    try:
        return tg_api("editMessageCaption", payload)
    except TelegramAPIError as err:
        if err.code == 400 and "can't parse entities" in err.description.lower() and parse_mode:
            payload.pop("parse_mode", None)
            payload["caption"] = _strip_html_tags(caption)
            return tg_api("editMessageCaption", payload)
        raise


def edit_reply_markup(chat_id, message_id, reply_markup=None):
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
    }
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    return tg_api("editMessageReplyMarkup", payload)


def delete_msg(chat_id, message_id):
    return tg_api("deleteMessage", {"chat_id": chat_id, "message_id": message_id}, retries=2)


def forward_msg(to_chat_id, from_chat_id, message_id):
    return tg_api(
        "forwardMessage",
        {
            "chat_id": to_chat_id,
            "from_chat_id": from_chat_id,
            "message_id": message_id,
        },
    )


def answer_cb(cb_id, text="", show_alert=False):
    payload = {"callback_query_id": cb_id}
    if text:
        payload["text"] = text
    if show_alert:
        payload["show_alert"] = True
    try:
        tg_api("answerCallbackQuery", payload, retries=1, connect_timeout=5, read_timeout=10)
    except Exception:
        pass


def pyrogram_md_to_html(raw: str) -> str:
    text = html.escape(raw or "")
    placeholders = []

    def _stash(val: str) -> str:
        idx = len(placeholders)
        placeholders.append(val)
        return f"\x00PH{idx}\x00"

    text = re.sub(
        r"`([^`\n]+)`",
        lambda m: _stash(f"<code>{m.group(1)}</code>"),
        text,
    )
    text = re.sub(
        r"\[([^\]\n]+)\]\(((?:https?|tg)://[^)\s]+)\)",
        lambda m: _stash(f'<a href="{m.group(2)}">{m.group(1)}</a>'),
        text,
    )
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text, flags=re.DOTALL)
    text = re.sub(
        r"(?<!\w)_([^_\n][^\n]*?[^_\n]|[^_\n])_(?!\w)",
        r"<i>\1</i>",
        text,
    )
    for i, val in enumerate(placeholders):
        text = text.replace(f"\x00PH{i}\x00", val)
    return text


def make_webhook_path() -> str:
    key = (config.BOT_TOKEN or f"cs-{secrets.token_hex(4)}").encode("utf-8")
    return hmac.new(key, b"zn-cs-webhook-path", hashlib.sha256).hexdigest()[:24]


def get_webhook_secret_token() -> str:
    if config.WEBHOOK_SECRET:
        return config.WEBHOOK_SECRET
    key = (config.BOT_TOKEN or f"cs-{secrets.token_hex(4)}").encode("utf-8")
    return hmac.new(key, b"zn-cs-webhook-header", hashlib.sha256).hexdigest()[:32]
