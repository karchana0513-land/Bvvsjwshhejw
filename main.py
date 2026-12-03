# -*- coding: utf-8 -*-
"""
ADITYA VOTING BOT - Telegram Voting Giveaway Bot
Owner : @Aditya_dark0

FILES    : main.py + requirements.txt (bas itna hi)
SETUP    : neeche CONFIG me BOT_TOKEN aur ADMIN_IDS bharo. Koi ENV variable nahi chahiye.
DEPLOY   : GitHub (private repo) -> Railway -> "Deploy from GitHub repo"
DATABASE : data/votebot.db. Railway me Volume banao aur /app/data par mount karo,
           to redeploy ke baad bhi data bacha rahega.

INDEX    : 1 CONFIG | 2 ICONS | 3 TELEGRAM API | 4 DATABASE | 5 BOT LOGIC | 6 START
"""
import csv
import glob
import html
import io
import json
import logging
import os
import random
import re
import shutil
import sqlite3
import string
import sys
import tempfile
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("votebot")

# =====================================================================
# CONFIG  (yahi 2 cheez tumhe bharni hai: BOT_TOKEN aur ADMIN_IDS)
# =====================================================================
class C:
    # ---- zaroori (yahi 2 cheez bharni hain) ----
    BOT_TOKEN = "9021576071:AAG6JhhV1bhhMQGl3ebmkqE16UB9aX4ZZJE"   # Bot: @Adityavotingbot
    ADMIN_IDS = [8610100310]                  # Owner/Admin ka Telegram ID. Kai admin chahiye to: [8610100310, 111]

    # ---- branding ----
    BRAND = "ADITYA VOTING BOT"               # welcome me "WELCOME TO ..." ke baad ye naam aata hai
    OWNER_USERNAME = "Aditya_dark0"           # CONTACT button aur reject message me ye username jata hai
    WELCOME_IMAGE = ""                        # optional: welcome photo (file_id / link). Admin panel se bhi set hota hai

    # ---- time ----
    TZ_OFFSET_MIN = 330                       # 330 = India (IST)
    TZ_NAME = "IST"

    # ---- database / system ----
    DB_PATH = "data/votebot.db"
    BACKUP_HOURS = 6                          # har 6 ghante me admin ko DB backup DM me aata hai (0 = band)
    WORKERS = 16


# =====================================================================
# ICONS
# =====================================================================
THEME = {
    "ok":         "✓",
    "no":         "\u2718",
    "warn":       "\u26A0",
    "arrow":      "\u2192",
    "bullet":     "\u2022",
    "tri":        "\u25B8",
    "diamond":    "\u25C6",
    "star":       "\u2605",
    "spark":      "\u2726",
    "back":       "↲",
    "fwd":        "\u25B6",
    "plus":       "\u2295",
    "minus":      "\u2296",
    "rec":        "\u25C9",
    "rec_off":    "\u25CB",

    # dividers / borders
    "div":        "\u2501" * 16,
    "div_eq":     "\u2550" * 16,
    "div_dash":   "\u2508" * 16,
    "block_on":   "\u25A0",
    "block_off":  "\u25A1",
    "border_top": "\u2550" * 16,
    "border_mid": "\u2501" * 16,
    "border_bot": "\u2550" * 16,

    # process state
    "play":        "‣",
    "stop":        "\u25A0",
    "pause":       "\u2759\u2759",
    "refresh":     "\u21BB",
    "running":     "\u25B6",
    "stopped":     "■",
    "restarting":  "\u21BB",
    "stop_bot":    "■",

    # security / access
    "lock":     "\u25A3",
    "unlock":   "\u25A2",
    "secure":   "\u25C8",
    "key":      "\u2756",
    "shield":   "\u25C7",
    "ban":      "\u2694",
    "trash":    "\u2716",
    "eye":      "\u25C9",

    # people
    "user":   "\u25C8",
    "users":  "\u25CE",
    "crown":  "\u2654",

    # money / commerce
    "wallet":   "\u25C6",
    "premium":  "⌬",
    "lifetime": "\u2736",
    "gift":     "\u2726",
    "ticket":   "\u273F",
    "trophy":   "\u2605",

    # data / analytics
    "graph":    "\u25AA",
    "stats":    "\u25AA",
    "chart_up": "\u25B2",
    "plan":     "\u25A4",

    # comms
    "broadcast": "⚑",
    "chat":      "\u25AB",

    # storage / files
    "folder":   "\u25B8",
    "upload":   "\u25B4",
    "download": "\u25BE",
    "cloud":    "\u2601",

    # tools / time / energy
    "settings": "⚙",
    "cog":      "\u2699",
    "bolt":     "\u26A1",
    "clock":    "\u23F1",
}

# jo cheezein THEME me nahi thi (same style ke symbols)
EXTRA = {
    "gold": "\u2776", "silver": "\u2777", "bronze": "\u2778",   # ❶ ❷ ❸
    "yellow": "\u25D0", "home": "\u2302", "help": "?", "link": "\u2301",
}

# bot ka naam -> THEME key
ALIAS = {
    "check": "ok", "cross": "no", "heart": "spark", "party": "spark", "id": "key",
    "megaphone": "broadcast", "gear": "settings", "chart": "chart_up", "bell": "rec",
    "vote": "diamond", "fire": "bolt", "pin": "tri", "file": "folder", "send": "upload",
    "people": "users", "green": "rec", "red": "rec_off", "loading": "bolt", "smile": "user",
    "point": "fwd", "admin": "crown", "backup": "cloud", "mail": "chat", "connect": "key",
    "create": "spark", "manage": "cog", "contact": "chat", "link": "fwd",
}

# purane/aur user ke custom overrides yahan daal sakte ho (optional)
USER_ICONS = {}


def ic(key):
    if USER_ICONS.get(key):
        return USER_ICONS[key]
    if key in THEME:
        return THEME[key]
    if key in ALIAS and ALIAS[key] in THEME:
        return THEME[ALIAS[key]]
    return EXTRA.get(key, "")

# =====================================================================
# TELEGRAM API
# =====================================================================


class TgError(Exception):
    def __init__(self, code, desc, params=None):
        super().__init__(f"[{code}] {desc}")
        self.code = code
        self.desc = desc or ""
        self.params = params or {}


def B(text, data=None, url=None, style=None):
    """Inline button. style = primary (blue) | success (green) | danger (red)"""
    b = {"text": text}
    if url:
        b["url"] = url
    else:
        b["callback_data"] = (data or "noop")[:64]
    if style:
        b["style"] = style
    return b


class Tg:
    def __init__(self, token):
        self.token = token
        self.base = f"https://api.telegram.org/bot{token}/"
        self.file_base = f"https://api.telegram.org/file/bot{token}/"
        self.s = requests.Session()

    # ---------- core ----------
    def call(self, method, params=None, files=None, timeout=30, retries=2):
        params = dict(params or {})
        for k, v in list(params.items()):
            if v is None:
                del params[k]
            elif isinstance(v, (dict, list)):
                params[k] = json.dumps(v, ensure_ascii=False)
            elif isinstance(v, bool):
                params[k] = "true" if v else "false"
        attempt = 0
        stripped = False
        while True:
            try:
                r = self.s.post(self.base + method, data=params, files=files, timeout=timeout)
                data = r.json()
            except (requests.RequestException, ValueError) as e:
                attempt += 1
                if attempt > retries:
                    raise TgError(0, f"network: {e}")
                time.sleep(1.5 * attempt)
                continue
            if data.get("ok"):
                return data["result"]
            code = data.get("error_code", 0)
            desc = data.get("description", "")
            ra = (data.get("parameters") or {}).get("retry_after")
            if code == 429 and attempt < retries:
                attempt += 1
                time.sleep(min(int(ra or 2) + 1, 15))
                continue
            low = desc.lower()
            if (code == 400 and not stripped and "reply_markup" in params
                    and '"style"' in params["reply_markup"]
                    and ("style" in low or "button" in low or "unknown" in low or "field" in low)):
                # purani Bot API version: colored button support nahi -> style hata ke dobara try
                stripped = True
                params["reply_markup"] = params["reply_markup"].replace('"style": "primary", ', '') \
                    .replace('"style": "success", ', '').replace('"style": "danger", ', '') \
                    .replace(', "style": "primary"', '').replace(', "style": "success"', '') \
                    .replace(', "style": "danger"', '')
                continue
            raise TgError(code, desc, data.get("parameters"))

    # ---------- helpers ----------
    def send(self, chat_id, text, kb=None, **extra):
        p = {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
             "link_preview_options": {"is_disabled": True}}
        if kb is not None:
            p["reply_markup"] = {"inline_keyboard": kb}
        p.update(extra)
        return self.call("sendMessage", p)

    def edit(self, chat_id, mid, text, kb=None):
        p = {"chat_id": chat_id, "message_id": mid, "text": text, "parse_mode": "HTML",
             "link_preview_options": {"is_disabled": True}}
        if kb is not None:
            p["reply_markup"] = {"inline_keyboard": kb}
        try:
            return self.call("editMessageText", p)
        except TgError as e:
            if "not modified" in e.desc.lower():
                return None
            raise

    def edit_markup(self, chat_id, mid, kb):
        p = {"chat_id": chat_id, "message_id": mid, "reply_markup": {"inline_keyboard": kb}}
        try:
            return self.call("editMessageReplyMarkup", p)
        except TgError as e:
            if "not modified" in e.desc.lower():
                return None
            raise

    def answer(self, cq_id, text=None, alert=False):
        try:
            self.call("answerCallbackQuery", {"callback_query_id": cq_id, "text": text,
                                              "show_alert": alert if text else None}, retries=0)
        except TgError:
            pass

    def send_photo(self, chat_id, photo, caption, kb=None):
        p = {"chat_id": chat_id, "photo": photo, "caption": caption, "parse_mode": "HTML"}
        if kb is not None:
            p["reply_markup"] = {"inline_keyboard": kb}
        return self.call("sendPhoto", p)

    def send_doc(self, chat_id, filename, data, caption=None):
        p = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}
        return self.call("sendDocument", p, files={"document": (filename, data)}, timeout=120)

    def get_member(self, chat_id, user_id):
        try:
            return self.call("getChatMember", {"chat_id": chat_id, "user_id": user_id}, retries=1)
        except TgError:
            return None

    def is_member(self, chat_id, user_id):
        """True / False / None (None = verify nahi ho paya, bot admin nahi ya API error)"""
        m = self.get_member(chat_id, user_id)
        if not m:
            return None
        st = m.get("status")
        if st in ("creator", "administrator", "member"):
            return True
        if st == "restricted":
            return bool(m.get("is_member"))
        return False

    def download(self, file_id, max_bytes=20 * 1024 * 1024):
        info = self.call("getFile", {"file_id": file_id})
        path = info.get("file_path")
        if not path:
            raise TgError(0, "file path missing")
        r = self.s.get(self.file_base + path, timeout=60)
        if r.status_code != 200 or len(r.content) > max_bytes:
            raise TgError(r.status_code, "download failed")
        return r.content

# =====================================================================
# DATABASE
# =====================================================================
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, first_name TEXT, username TEXT,
    joined_at INTEGER, last_seen INTEGER, banned INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS states(user_id INTEGER PRIMARY KEY, state TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS channels(
    chat_id INTEGER PRIMARY KEY, title TEXT, username TEXT, added_by INTEGER, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS giveaways(
    id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, owner_id INTEGER,
    chat_id INTEGER, chat_title TEXT, chat_username TEXT, invite_link TEXT,
    title TEXT, status TEXT DEFAULT 'active', created_at INTEGER, ends_at INTEGER,
    ended_at INTEGER, announce_msg_id INTEGER, votes_per_user INTEGER DEFAULT 1,
    allow_self_vote INTEGER DEFAULT 0, require_join INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS participants(
    giveaway_id INTEGER, user_id INTEGER, name TEXT, username TEXT, msg_id INTEGER DEFAULT 0,
    votes INTEGER DEFAULT 0, disq INTEGER DEFAULT 0, joined_at INTEGER,
    PRIMARY KEY(giveaway_id, user_id));
CREATE TABLE IF NOT EXISTS votes(
    giveaway_id INTEGER, voter_id INTEGER, candidate_id INTEGER, created_at INTEGER,
    PRIMARY KEY(giveaway_id, voter_id, candidate_id));
CREATE TABLE IF NOT EXISTS orders(
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, giveaway_id INTEGER, votes INTEGER, amount INTEGER,
    status TEXT DEFAULT 'created', utr TEXT, proof TEXT, created_at INTEGER, done_at INTEGER);
CREATE INDEX IF NOT EXISTS idx_part_votes ON participants(giveaway_id, votes DESC);
CREATE INDEX IF NOT EXISTS idx_gv_owner ON giveaways(owner_id);
"""

REQUIRED_TABLES = {"users", "giveaways", "participants", "votes", "settings"}
ALL_TABLES = ("users", "settings", "states", "channels", "giveaways", "participants", "votes", "orders")


class DB:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self._open()

    def _open(self):
        d = os.path.dirname(self.path)
        if d:
            os.makedirs(d, exist_ok=True)
        self.c = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=30)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA synchronous=NORMAL")
        self.c.executescript(SCHEMA)

    # ---------- low level ----------
    def q(self, sql, args=()):
        with self.lock:
            return self.c.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        with self.lock:
            return self.c.execute(sql, args).fetchone()

    def ex(self, sql, args=()):
        with self.lock:
            cur = self.c.execute(sql, args)
            return cur.rowcount if cur.lastrowid in (None, 0) else cur.lastrowid

    def rc(self, sql, args=()):
        """execute and return rowcount"""
        with self.lock:
            return self.c.execute(sql, args).rowcount

    # ---------- users ----------
    def upsert_user(self, u):
        now = int(time.time())
        self.ex("""INSERT INTO users(id, first_name, username, joined_at, last_seen) VALUES(?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET first_name=excluded.first_name,
                   username=excluded.username, last_seen=excluded.last_seen""",
                (u["id"], u.get("first_name", ""), u.get("username"), now, now))

    def is_banned(self, uid):
        r = self.one("SELECT banned FROM users WHERE id=?", (uid,))
        return bool(r and r["banned"])

    def set_ban(self, uid, val):
        self.ex("INSERT OR IGNORE INTO users(id, first_name, joined_at, last_seen) VALUES(?,?,?,?)",
                (uid, "", int(time.time()), int(time.time())))
        return self.rc("UPDATE users SET banned=? WHERE id=?", (1 if val else 0, uid))

    def all_user_ids(self):
        return [r["id"] for r in self.q("SELECT id FROM users WHERE banned=0")]

    # ---------- settings / state ----------
    def get_setting(self, key, default=None):
        r = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return r["value"] if r else default

    def set_setting(self, key, value):
        if value is None:
            self.ex("DELETE FROM settings WHERE key=?", (key,))
        else:
            self.ex("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, str(value)))

    def set_state(self, uid, state, data=None):
        self.ex("INSERT INTO states(user_id,state,data) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET state=excluded.state, data=excluded.data",
                (uid, state, json.dumps(data or {})))

    def get_state(self, uid):
        r = self.one("SELECT state,data FROM states WHERE user_id=?", (uid,))
        if not r:
            return None, {}
        try:
            return r["state"], json.loads(r["data"] or "{}")
        except ValueError:
            return r["state"], {}

    def clear_state(self, uid):
        self.ex("DELETE FROM states WHERE user_id=?", (uid,))

    # ---------- channels ----------
    def upsert_channel(self, chat_id, title, username, added_by):
        self.ex("""INSERT INTO channels(chat_id,title,username,added_by,active) VALUES(?,?,?,?,1)
                   ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title, username=excluded.username,
                   added_by=excluded.added_by, active=1""", (chat_id, title, username, added_by))

    def deactivate_channel(self, chat_id):
        self.ex("UPDATE channels SET active=0 WHERE chat_id=?", (chat_id,))

    def list_channels(self, uid):
        return self.q("SELECT * FROM channels WHERE added_by=? AND active=1 ORDER BY rowid DESC LIMIT 8", (uid,))

    # ---------- giveaways ----------
    def create_giveaway(self, **k):
        cols = ["code", "owner_id", "chat_id", "chat_title", "chat_username", "invite_link", "title", "created_at", "ends_at"]
        vals = [k.get(c) for c in cols]
        with self.lock:
            cur = self.c.execute(f"INSERT INTO giveaways({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals)
            return cur.lastrowid

    def delete_giveaway(self, gid):
        with self.lock:
            self.c.execute("DELETE FROM participants WHERE giveaway_id=?", (gid,))
            self.c.execute("DELETE FROM votes WHERE giveaway_id=?", (gid,))
            self.c.execute("DELETE FROM giveaways WHERE id=?", (gid,))

    def giveaway(self, gid):
        return self.one("SELECT * FROM giveaways WHERE id=?", (gid,))

    def giveaway_by_code(self, code):
        return self.one("SELECT * FROM giveaways WHERE code=?", (code,))

    def giveaways_of(self, owner, limit=10):
        return self.q("SELECT * FROM giveaways WHERE owner_id=? ORDER BY id DESC LIMIT ?", (owner, limit))

    def all_giveaways(self, limit=15):
        return self.q("SELECT * FROM giveaways ORDER BY id DESC LIMIT ?", (limit,))

    def expired_giveaways(self, now):
        return self.q("SELECT id FROM giveaways WHERE status IN ('active','paused') AND ends_at IS NOT NULL AND ends_at<=?", (now,))

    def set_announce(self, gid, mid):
        self.ex("UPDATE giveaways SET announce_msg_id=? WHERE id=?", (mid, gid))

    def set_gstatus(self, gid, status):
        return self.rc("UPDATE giveaways SET status=? WHERE id=? AND status!='ended'", (status, gid))

    def end_giveaway(self, gid):
        return self.rc("UPDATE giveaways SET status='ended', ended_at=? WHERE id=? AND status!='ended'",
                       (int(time.time()), gid))

    def set_gopt(self, gid, col, val):
        if col not in ("votes_per_user", "allow_self_vote", "require_join"):
            return
        self.ex(f"UPDATE giveaways SET {col}=? WHERE id=?", (val, gid))

    def gstats(self, gid):
        r = self.one("SELECT COUNT(*) n, COALESCE(SUM(votes),0) v FROM participants WHERE giveaway_id=? AND disq=0", (gid,))
        return r["n"], r["v"]

    # ---------- participants / votes ----------
    def add_participant(self, gid, user_id, name, username):
        """True agar naya add hua, False agar pehle se hai"""
        return self.rc("INSERT OR IGNORE INTO participants(giveaway_id,user_id,name,username,joined_at) VALUES(?,?,?,?,?)",
                       (gid, user_id, name, username, int(time.time()))) == 1

    def remove_participant_row(self, gid, user_id):
        self.ex("DELETE FROM participants WHERE giveaway_id=? AND user_id=?", (gid, user_id))

    def set_part_msg(self, gid, user_id, mid):
        self.ex("UPDATE participants SET msg_id=? WHERE giveaway_id=? AND user_id=?", (mid, gid, user_id))

    def participant(self, gid, uid):
        return self.one("SELECT * FROM participants WHERE giveaway_id=? AND user_id=?", (gid, uid))

    def leaderboard(self, gid, limit=10):
        return self.q("""SELECT * FROM participants WHERE giveaway_id=? AND disq=0
                         ORDER BY votes DESC, joined_at ASC LIMIT ?""", (gid, limit))

    def all_participants(self, gid):
        return self.q("SELECT * FROM participants WHERE giveaway_id=? ORDER BY votes DESC, joined_at ASC", (gid,))

    def adjust_votes(self, gid, uid, delta):
        """admin add/remove. new total ya None"""
        with self.lock:
            p = self.participant(gid, uid)
            if not p or p["disq"]:
                return None
            new = max(0, p["votes"] + delta)
            self.c.execute("UPDATE participants SET votes=? WHERE giveaway_id=? AND user_id=?", (new, gid, uid))
            return new

    def disqualify(self, gid, uid):
        p = self.participant(gid, uid)
        if not p:
            return None
        self.ex("UPDATE participants SET disq=1 WHERE giveaway_id=? AND user_id=?", (gid, uid))
        return p

    def cast_vote(self, gid, voter, cand, limit):
        """('ok', total) | ('nocand',0) | ('dup',0) | ('limit',0)"""
        with self.lock:
            self.c.execute("BEGIN IMMEDIATE")
            try:
                p = self.c.execute("SELECT votes FROM participants WHERE giveaway_id=? AND user_id=? AND disq=0",
                                   (gid, cand)).fetchone()
                if not p:
                    self.c.execute("ROLLBACK")
                    return "nocand", 0
                if self.c.execute("SELECT 1 FROM votes WHERE giveaway_id=? AND voter_id=? AND candidate_id=?",
                                  (gid, voter, cand)).fetchone():
                    self.c.execute("ROLLBACK")
                    return "dup", 0
                used = self.c.execute("SELECT COUNT(*) c FROM votes WHERE giveaway_id=? AND voter_id=?",
                                      (gid, voter)).fetchone()["c"]
                if used >= limit:
                    self.c.execute("ROLLBACK")
                    return "limit", 0
                self.c.execute("INSERT INTO votes VALUES(?,?,?,?)", (gid, voter, cand, int(time.time())))
                self.c.execute("UPDATE participants SET votes=votes+1 WHERE giveaway_id=? AND user_id=?", (gid, cand))
                total = p["votes"] + 1
                self.c.execute("COMMIT")
                return "ok", total
            except Exception:
                try:
                    self.c.execute("ROLLBACK")
                except Exception:
                    pass
                raise

    # ---------- voting selling orders ----------
    def create_order(self, uid, gid, votes, amount):
        with self.lock:
            cur = self.c.execute("INSERT INTO orders(user_id,giveaway_id,votes,amount,created_at) VALUES(?,?,?,?,?)",
                                 (uid, gid, votes, amount, int(time.time())))
            return cur.lastrowid

    def order(self, oid):
        return self.one("SELECT * FROM orders WHERE id=?", (oid,))

    def set_order(self, oid, from_status, to_status):
        return self.rc("UPDATE orders SET status=?, done_at=? WHERE id=? AND status=?",
                       (to_status, int(time.time()), oid, from_status))

    def attach_proof(self, oid, proof, utr):
        return self.rc("UPDATE orders SET status='pending', proof=?, utr=? WHERE id=? AND status='created'",
                       (proof, utr, oid))

    def utr_used(self, utr):
        return bool(self.one("SELECT 1 FROM orders WHERE utr=? AND status IN ('pending','approved')", (utr,)))

    def pending_orders(self, limit=10):
        return self.q("SELECT * FROM orders WHERE status='pending' ORDER BY id LIMIT ?", (limit,))

    def user_pending_count(self, uid):
        return self.one("SELECT COUNT(*) FROM orders WHERE user_id=? AND status IN ('created','pending')", (uid,))[0]

    def user_participations(self, uid):
        return self.q("""SELECT g.* FROM participants p JOIN giveaways g ON g.id=p.giveaway_id
                         WHERE p.user_id=? AND p.disq=0 AND g.status='active' ORDER BY g.id DESC LIMIT 8""", (uid,))

    # ---------- admin stats ----------
    def stats(self):
        one = lambda s: self.one(s)[0]
        return {
            "users": one("SELECT COUNT(*) FROM users"),
            "banned": one("SELECT COUNT(*) FROM users WHERE banned=1"),
            "giveaways": one("SELECT COUNT(*) FROM giveaways"),
            "active": one("SELECT COUNT(*) FROM giveaways WHERE status='active'"),
            "participants": one("SELECT COUNT(*) FROM participants WHERE disq=0"),
            "votes": one("SELECT COALESCE(SUM(votes),0) FROM participants WHERE disq=0"),
            "channels": one("SELECT COUNT(*) FROM channels WHERE active=1"),
            "sales": one("SELECT COUNT(*) FROM orders WHERE status='approved'"),
            "revenue": one("SELECT COALESCE(SUM(amount),0) FROM orders WHERE status='approved'"),
            "pending": one("SELECT COUNT(*) FROM orders WHERE status='pending'"),
        }

    # ---------- backup / restore ----------
    def backup_to(self, dest_path):
        dest = sqlite3.connect(dest_path)
        try:
            with self.lock:
                self.c.backup(dest)
        finally:
            dest.close()

    @staticmethod
    def validate_file(path):
        try:
            con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            con.close()
            return REQUIRED_TABLES.issubset(names)
        except sqlite3.Error:
            return False


    # ---------- database info ----------
    @staticmethod
    def _inspect_con(con):
        """kisi bhi sqlite connection ke tables, row counts, integrity aur data summary"""
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        tables = {}
        for n in names:
            try:
                tables[n] = con.execute('SELECT COUNT(*) FROM "%s"' % n.replace('"', '""')).fetchone()[0]
            except sqlite3.Error:
                tables[n] = None
        try:
            integ = con.execute("PRAGMA integrity_check").fetchone()[0]
        except sqlite3.Error as e:
            integ = "error: %s" % e

        def cnt(sql):
            try:
                return con.execute(sql).fetchone()[0] or 0
            except sqlite3.Error:
                return 0

        summary = {
            "users": cnt("SELECT COUNT(*) FROM users"),
            "banned": cnt("SELECT COUNT(*) FROM users WHERE banned=1"),
            "giveaways": cnt("SELECT COUNT(*) FROM giveaways"),
            "active": cnt("SELECT COUNT(*) FROM giveaways WHERE status='active'"),
            "participants": cnt("SELECT COUNT(*) FROM participants WHERE disq=0"),
            "votes": cnt("SELECT COALESCE(SUM(votes),0) FROM participants WHERE disq=0"),
            "channels": cnt("SELECT COUNT(*) FROM channels WHERE active=1"),
            "orders": cnt("SELECT COUNT(*) FROM orders"),
            "revenue": cnt("SELECT COALESCE(SUM(amount),0) FROM orders WHERE status='approved'"),
        }
        missing = [t for t in ALL_TABLES if t not in tables]
        extra = [t for t in tables if t not in ALL_TABLES]
        return {"tables": tables, "missing": missing, "extra": extra, "integrity": integ,
                "ok": integ == "ok" and not (REQUIRED_TABLES & set(missing)), "summary": summary}

    def info(self):
        """chalte hue database ki poori info"""
        with self.lock:
            r = self._inspect_con(self.c)
        try:
            st = os.stat(self.path)
            r["size"], r["mtime"] = st.st_size, int(st.st_mtime)
        except OSError:
            r["size"], r["mtime"] = 0, 0
        return r

    @staticmethod
    def inspect_file(path):
        """upload kiye hue file ko read-only kholke check karo -> (info, error)"""
        try:
            con = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        except sqlite3.Error as e:
            return None, str(e)
        try:
            info = DB._inspect_con(con)
        except sqlite3.Error as e:
            return None, str(e)
        finally:
            con.close()
        info["size"] = os.path.getsize(path)
        return info, None

    def restore(self, src_path):
        if not self.validate_file(src_path):
            return False
        with self.lock:
            self.c.close()
            shutil.copyfile(src_path, self.path)
            for ext in ("-wal", "-shm", "-journal"):
                try:
                    os.remove(self.path + ext)
                except OSError:
                    pass
            self._open()
        return True

# =====================================================================
# BOT LOGIC
# =====================================================================


def esc(s):
    return html.escape(str("" if s is None else s), quote=False)


def fmt_ts(ts):
    tz = timezone(timedelta(minutes=C.TZ_OFFSET_MIN))
    return datetime.fromtimestamp(ts, tz=tz).strftime("%d %b %Y, %I:%M %p") + f" {C.TZ_NAME}"


def fmt_size(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return ("%d %s" % (n, u)) if u == "B" else ("%.1f %s" % (n, u))
        n /= 1024


def full_name(u):
    n = (u.get("first_name") or "").strip()
    l = (u.get("last_name") or "").strip()
    n = f"{n} {l}".strip()
    return (n or u.get("username") or f"User {u.get('id')}")[:60]


CODE_RE = re.compile(r"^[A-Za-z0-9_-]{4,32}$")


class Bot:
    def __init__(self, token=None, tg=None, db=None):
        self.tg = tg or Tg(token or C.BOT_TOKEN)
        self.db = db or DB(C.DB_PATH)
        self.pool = ThreadPoolExecutor(max_workers=C.WORKERS)
        self._locks = defaultdict(threading.Lock)
        self._guard = threading.Lock()
        self.stop = False
        self.bot_id = 0
        self.bot_username = ""

    # =====================================================================
    # startup / polling
    # =====================================================================
    def init_me(self):
        me = self.tg.call("getMe")
        self.bot_id = me["id"]
        self.bot_username = me.get("username", "")
        return me

    def run(self):
        try:
            self.tg.call("deleteWebhook", {"drop_pending_updates": False})
        except TgError as e:
            log.warning("deleteWebhook: %s", e)
        offset = None
        fails = 0
        while not self.stop:
            try:
                ups = self.tg.call("getUpdates", {
                    "offset": offset, "timeout": 50,
                    "allowed_updates": ["message", "callback_query", "my_chat_member"]},
                    timeout=65, retries=0)
                fails = 0
            except TgError as e:
                fails += 1
                if e.code == 409:
                    log.warning("409 conflict (dusra instance chal raha hoga) - 5s wait")
                    time.sleep(5)
                else:
                    log.warning("getUpdates error: %s", e)
                    time.sleep(min(3 * fails, 30))
                continue
            for u in ups:
                offset = u["update_id"] + 1
                self.pool.submit(self.safe_handle, u)

    def _uid_of(self, u):
        for k in ("message", "callback_query", "my_chat_member"):
            if k in u:
                f = u[k].get("from")
                if f:
                    return f.get("id")
        return None

    def safe_handle(self, u):
        uid = self._uid_of(u)
        with self._guard:
            lock = self._locks[uid]
        try:
            with lock:
                self.handle_update(u)
        except Exception:
            log.exception("update handle error")
            try:
                if "callback_query" in u:
                    self.tg.answer(u["callback_query"]["id"], f"{ic('warn')} Error, try again", True)
                elif "message" in u and u["message"]["chat"]["type"] == "private":
                    self.tg.send(u["message"]["chat"]["id"], f"{ic('warn')} Something went wrong. Please try again or use /start")
            except Exception:
                pass

    def handle_update(self, u):
        if "message" in u:
            self.on_message(u["message"])
        elif "callback_query" in u:
            self.on_callback(u["callback_query"])
        elif "my_chat_member" in u:
            self.on_my_chat_member(u["my_chat_member"])

    # =====================================================================
    # small helpers
    # =====================================================================
    def is_admin(self, uid):
        return uid in C.ADMIN_IDS

    def deep_link(self, code):
        return f"https://t.me/{self.bot_username}?start={code}"

    def post_link(self, g, mid):
        if g["chat_username"]:
            return f"https://t.me/{g['chat_username']}/{mid}"
        cid = str(g["chat_id"])
        return f"https://t.me/c/{cid[4:] if cid.startswith('-100') else cid.lstrip('-')}/{mid}"

    def new_code(self):
        for _ in range(20):
            c = "".join(random.choices(string.ascii_letters + string.digits, k=8))
            if not self.db.giveaway_by_code(c):
                return c
        return "".join(random.choices(string.ascii_letters + string.digits, k=12))

    def chan_name(self, g):
        return f"@{g['chat_username']}" if g["chat_username"] else (g["chat_title"] or str(g["chat_id"]))

    def show(self, chat_id, mid, text, kb):
        """message edit karo, na ho paye to naya bhejo"""
        try:
            self.tg.edit(chat_id, mid, text, kb)
        except TgError:
            self.tg.send(chat_id, text, kb)

    def card_kb(self, gid, uid, votes):
        return [[B(f"{ic('heart')} Voting - {votes}", f"v:{gid}:{uid}", style="success")]]

    def refresh_card(self, g, uid, mid, votes):
        if not mid:
            return
        try:
            self.tg.edit_markup(g["chat_id"], mid, self.card_kb(g["id"], uid, votes))
        except TgError as e:
            log.info("card refresh fail: %s", e)

    # =====================================================================
    # keyboards / screens
    # =====================================================================
    def main_kb(self, uid):
        add_url = (f"https://t.me/{self.bot_username}?startchannel=true&admin="
                   "post_messages+edit_messages+delete_messages+invite_users+pin_messages")
        rows = [
            [B(f"{ic('connect')} CONNECT", url=add_url, style="success")],
            [B(f"{ic('create')} CREATE", "create", style="primary"),
             B(f"{ic('manage')} MANAGE", "manage", style="primary")],
            [B(f"{ic('help')} HELP", "help"),
             B(f"{ic('contact')} CONTACT", url=f"https://t.me/{C.OWNER_USERNAME}")],
        ]
        if self.sell_on():
            rows.insert(2, [B(f"{ic('diamond')} BUY VOTING", "buy", style="success")])
        if self.is_admin(uid):
            rows.append([B(f"{ic('admin')} ADMIN PANEL", "ad", style="danger")])
        return rows

    def welcome_text(self):
        custom = self.db.get_setting("welcome_text")
        if custom:
            return custom
        return (f"{ic('bolt')} <b>WELCOME TO {esc(C.BRAND)}</b>\n{ic('div')}\n\n"
                f"<i>{ic('heart')} Create Powerful Voting Giveaways\n"
                f"{ic('heart')} Real Time Voting System\n"
                f"{ic('gear')} Advanced Management Tools\n"
                f"{ic('chart')} Leaderboard &amp; Analytics</i>\n\n"
                f"{ic('check')} <b>START CREATING NOW!</b>")

    def send_welcome(self, uid):
        text = self.welcome_text()
        kb = self.main_kb(uid)
        photo = self.db.get_setting("welcome_photo") or C.WELCOME_IMAGE
        if photo and len(text) <= 1000:
            try:
                self.tg.send_photo(uid, photo, text, kb)
                return
            except TgError as e:
                log.warning("welcome photo fail: %s", e)
        try:
            self.tg.send(uid, text, kb)
        except TgError:
            # custom welcome text me galat HTML ho to default bhej do
            self.db.set_setting("welcome_text", None)
            self.tg.send(uid, self.welcome_text(), kb)

    def help_text(self):
        return (f"{ic('help')} <b>HELP - HOW IT WORKS</b>\n{ic('div')}\n\n"
                f"<b>1.</b> {ic('connect')} CONNECT - bot ko apne channel me admin banao\n"
                f"<b>2.</b> {ic('create')} CREATE - channel verify karo, title/prize aur time set karo\n"
                f"<b>3.</b> Bot channel me giveaway post karega + join link dega\n"
                f"<b>4.</b> Participants link se register karte hain, unka card channel me aata hai\n"
                f"<b>5.</b> Log Voting button dabake voting karte hain (1 voting per user, settings se change)\n"
                f"<b>6.</b> {ic('manage')} MANAGE - voting add/remove, leaderboard, pause, end, CSV export\n\n"
                f"<b>Commands</b>\n/start - main menu\n/create - new giveaway\n/manage - your giveaways\n"
                f"/cancel - current step cancel\n/id - apna Telegram ID\n\n"
                f"{ic('diamond')} <b>BUY VOTING</b> (agar owner ne ON kiya ho) - pack chuno, UPI se pay karo, screenshot bhejo, admin approve karega")

    def back_home_kb(self):
        return [[B(f"{ic('home')} HOME", "home")]]

    def cancel_kb(self):
        return [[B(f"{ic('cross')} CANCEL", "cancel", style="danger")]]

    # =====================================================================
    # messages
    # =====================================================================
    def on_message(self, m):
        chat = m["chat"]
        if chat["type"] != "private":
            return
        user = m.get("from") or {}
        uid = user.get("id")
        if not uid or user.get("is_bot"):
            return
        self.db.upsert_user(user)
        if not self.is_admin(uid):
            if self.db.is_banned(uid):
                self.tg.send(uid, f"{ic('ban')} You are banned from using this bot.")
                return
            if self.db.get_setting("maintenance") == "1":
                self.tg.send(uid, f"{ic('gear')} Bot is under maintenance. Please try again later.")
                return
        text = (m.get("text") or "").strip()
        if text.startswith("/"):
            cmd, _, arg = text.partition(" ")
            return self.on_command(uid, user, cmd.split("@")[0].lower(), arg.strip())
        state, data = self.db.get_state(uid)
        if not state:
            self.tg.send(uid, f"{ic('point')} Use the buttons below or send /start", self.main_kb(uid))
            return
        self.on_state_input(uid, user, m, text, state, data)

    def on_command(self, uid, user, cmd, arg):
        if cmd == "/start":
            self.db.clear_state(uid)
            if arg and CODE_RE.match(arg):
                return self.participate(uid, user, arg)
            return self.send_welcome(uid)
        if cmd == "/help":
            return self.tg.send(uid, self.help_text(), self.back_home_kb())
        if cmd == "/cancel":
            self.db.clear_state(uid)
            self.tg.send(uid, f"{ic('check')} Cancelled.")
            return self.send_welcome(uid)
        if cmd == "/id":
            return self.tg.send(uid, f"{ic('id')} Your Telegram ID: <code>{uid}</code>")
        if cmd == "/create":
            return self.start_create(uid)
        if cmd == "/manage":
            return self.manage_list(uid, None, None)
        if cmd == "/admin" and self.is_admin(uid):
            return self.admin_panel(uid, None)
        self.send_welcome(uid)

    # ---------------------------------------------------------------------
    def on_state_input(self, uid, user, m, text, state, data):
        if state == "await_proof":
            return self.receive_proof(uid, user, m, text, data)
        if state == "await_channel":
            ref = text
            fwd = m.get("forward_origin")
            if fwd and fwd.get("type") == "channel":
                ref = str(fwd["chat"]["id"])
            elif m.get("forward_from_chat"):
                ref = str(m["forward_from_chat"]["id"])
            if not ref:
                return self.tg.send(uid, f"{ic('cross')} Send channel @username or ID.", self.cancel_kb())
            wait = self.tg.send(uid, f"{ic('loading')} Verifying...")
            return self.verify_and_continue(uid, ref, wait["message_id"])

        if state == "await_title":
            if len(text) < 3:
                return self.tg.send(uid, f"{ic('cross')} Title/prizes thoda detail me bhejo (min 3 characters).", self.cancel_kb())
            if len(text) > 800:
                return self.tg.send(uid, f"{ic('cross')} Maximum 800 characters allowed.", self.cancel_kb())
            data["title"] = text
            self.db.set_state(uid, "await_duration", data)
            kb = [
                [B("1 HOUR", "cr:dur:1", style="primary"), B("6 HOURS", "cr:dur:6", style="primary"),
                 B("12 HOURS", "cr:dur:12", style="primary")],
                [B("24 HOURS", "cr:dur:24", style="primary"), B("3 DAYS", "cr:dur:72", style="primary"),
                 B("7 DAYS", "cr:dur:168", style="primary")],
                [B(f"{ic('star')} NO TIME LIMIT", "cr:dur:0", style="success")],
                [B(f"{ic('cross')} CANCEL", "cancel", style="danger")],
            ]
            return self.tg.send(uid, f"{ic('clock')} <b>GIVEAWAY DURATION</b>\n{ic('div')}\n\nKitne time ke liye giveaway chalana hai?", kb)

        if state == "await_duration":
            return self.tg.send(uid, f"{ic('point')} Upar diye buttons se duration select karo.", self.cancel_kb())

        if state in ("mg_add", "mg_rm"):
            nums = re.findall(r"-?\d+", text)
            if len(nums) < 2:
                return self.tg.send(uid, f"{ic('cross')} Format: <code>USER_ID AMOUNT</code>\nExample: <code>8845565421 10</code>", self.cancel_kb())
            tid, amt = int(nums[0]), abs(int(nums[1]))
            g = self.owned(data.get("gid"), uid)
            if not g or g["status"] == "ended":
                self.db.clear_state(uid)
                return self.tg.send(uid, f"{ic('cross')} Giveaway not available.")
            delta = amt if state == "mg_add" else -amt
            new = self.db.adjust_votes(g["id"], tid, delta)
            if new is None:
                return self.tg.send(uid, f"{ic('cross')} Participant <code>{tid}</code> nahi mila. Sahi ID bhejo.", self.cancel_kb())
            p = self.db.participant(g["id"], tid)
            self.refresh_card(g, tid, p["msg_id"], new)
            self.db.clear_state(uid)
            verb = "added" if delta > 0 else "removed"
            self.tg.send(uid, f"{ic('check')} {amt} voting {verb}. <b>{esc(p['name'])}</b> now has <b>{new}</b> voting.")
            return self.send_panel(uid, g["id"])

        if state == "mg_dq":
            nums = re.findall(r"\d+", text)
            g = self.owned(data.get("gid"), uid)
            if not nums or not g:
                return self.tg.send(uid, f"{ic('cross')} Participant ID bhejo.", self.cancel_kb())
            tid = int(nums[0])
            p = self.db.disqualify(g["id"], tid)
            if not p:
                return self.tg.send(uid, f"{ic('cross')} Participant <code>{tid}</code> nahi mila.", self.cancel_kb())
            if p["msg_id"]:
                try:
                    self.tg.call("deleteMessage", {"chat_id": g["chat_id"], "message_id": p["msg_id"]})
                except TgError:
                    pass
            self.db.clear_state(uid)
            self.tg.send(uid, f"{ic('ban')} <b>{esc(p['name'])}</b> disqualified &amp; card removed from channel.")
            return self.send_panel(uid, g["id"])

        # ---------------- admin states ----------------
        if not self.is_admin(uid):
            self.db.clear_state(uid)
            return
        if state == "adm_bc":
            data = {"chat": uid, "mid": m["message_id"]}
            self.db.set_state(uid, "adm_bc_confirm", data)
            n = len(self.db.all_user_ids())
            kb = [[B(f"{ic('send')} SEND TO {n} USERS", "ad:bcgo", style="success")],
                  [B(f"{ic('cross')} CANCEL", "cancel", style="danger")]]
            return self.tg.send(uid, f"{ic('broadcast')} Upar wala message {n} users ko bhejna hai?", kb)
        if state in ("adm_ban", "adm_unban"):
            nums = re.findall(r"\d+", text)
            if not nums:
                return self.tg.send(uid, f"{ic('cross')} User ID bhejo (numbers).", self.cancel_kb())
            tid = int(nums[0])
            if tid in C.ADMIN_IDS:
                return self.tg.send(uid, f"{ic('cross')} Admin ko ban nahi kar sakte.", self.cancel_kb())
            self.db.set_ban(tid, state == "adm_ban")
            self.db.clear_state(uid)
            self.tg.send(uid, f"{ic('check')} User <code>{tid}</code> {'banned' if state == 'adm_ban' else 'unbanned'}.")
            return self.admin_panel(uid, None)
        if state == "adm_wt":
            if not text:
                return self.tg.send(uid, f"{ic('cross')} Text bhejo.", self.cancel_kb())
            try:
                self.tg.send(uid, text)  # preview + HTML check
            except TgError as e:
                return self.tg.send(uid, f"{ic('cross')} HTML galat hai: {esc(e.desc)}\nDobara bhejo.", self.cancel_kb())
            self.db.set_setting("welcome_text", text)
            self.db.clear_state(uid)
            self.tg.send(uid, f"{ic('check')} Welcome text saved.")
            return self.admin_panel(uid, None)
        if state == "adm_wp":
            photos = m.get("photo")
            if not photos:
                return self.tg.send(uid, f"{ic('cross')} Photo bhejo (as photo, file nahi).", self.cancel_kb())
            self.db.set_setting("welcome_photo", photos[-1]["file_id"])
            self.db.clear_state(uid)
            self.tg.send(uid, f"{ic('check')} Welcome image saved.")
            return self.admin_panel(uid, None)
        if state == "adm_up":
            return self.receive_backup_upload(uid, m)
        if state == "adm_up_ready":
            return self.tg.send(uid, f"{ic('point')} Upar wale message me <b>RECOVER DATABASE</b> ya <b>CANCEL</b> dabao.")
        if state == "adm_upi":
            if not re.fullmatch(r"[\w.\-]{2,64}@[A-Za-z]{2,32}", text):
                return self.tg.send(uid, f"{ic('cross')} Sahi UPI ID bhejo (example: name@okhdfc).", self.cancel_kb())
            self.db.set_setting("upi", text)
            self.db.clear_state(uid)
            self.tg.send(uid, f"{ic('check')} UPI ID saved: <code>{esc(text)}</code>")
            return self.sell_panel(uid, None)
        if state == "adm_packs":
            packs = self.parse_packs(text)
            if not packs:
                return self.tg.send(uid, f"{ic('cross')} Format galat. Example:\n<code>10=10\n50=45\n100=80</code> (voting=price)", self.cancel_kb())
            self.db.set_setting("packs", ",".join(f"{v}={p}" for v, p in packs))
            self.db.clear_state(uid)
            self.tg.send(uid, f"{ic('check')} {len(packs)} packs saved.")
            return self.sell_panel(uid, None)
        if state == "adm_qr":
            photos = m.get("photo")
            if not photos:
                return self.tg.send(uid, f"{ic('cross')} QR ki photo bhejo.", self.cancel_kb())
            self.db.set_setting("sell_qr", photos[-1]["file_id"])
            self.db.clear_state(uid)
            self.tg.send(uid, f"{ic('check')} QR saved.")
            return self.sell_panel(uid, None)
        self.db.clear_state(uid)
        self.send_welcome(uid)

    # =====================================================================
    # channel connect event
    # =====================================================================
    def on_my_chat_member(self, ev):
        chat = ev["chat"]
        if chat["type"] not in ("channel", "supergroup", "group"):
            return
        status = ev["new_chat_member"]["status"]
        by = (ev.get("from") or {}).get("id")
        if status == "administrator":
            self.db.upsert_channel(chat["id"], chat.get("title", ""), chat.get("username"), by)
            if by and by != self.bot_id:
                try:
                    kb = [[B(f"{ic('create')} CREATE GIVEAWAY", "create", style="primary")]]
                    self.tg.send(by, f"{ic('check')} <b>{esc(chat.get('title', 'Channel'))}</b> connected successfully!\n\n"
                                     f"Ab CREATE dabake giveaway start karo.", kb)
                except TgError:
                    pass
        elif status in ("left", "kicked"):
            self.db.deactivate_channel(chat["id"])

    # =====================================================================
    # callbacks
    # =====================================================================
    def on_callback(self, cq):
        cid = cq["id"]
        user = cq["from"]
        uid = user["id"]
        data = cq.get("data") or ""
        msg = cq.get("message") or {}
        chat_id = (msg.get("chat") or {}).get("id")
        mid = msg.get("message_id")
        self.db.upsert_user(user)
        answered = False

        def ans(text=None, alert=False):
            nonlocal answered
            answered = True
            self.tg.answer(cid, text, alert)

        try:
            if not self.is_admin(uid):
                if self.db.is_banned(uid):
                    return ans(f"{ic('ban')} You are banned.", True)
                if self.db.get_setting("maintenance") == "1" and not data.startswith("v:"):
                    return ans("Maintenance mode", True)
            if data == "noop":
                return
            if data.startswith("v:"):
                return self.on_vote(cq, user, data, ans)
            if chat_id is None:
                return
            self.route_callback(uid, user, data, chat_id, mid, ans)
        finally:
            if not answered:
                self.tg.answer(cid)

    def route_callback(self, uid, user, data, chat_id, mid, ans):
        if data == "home":
            self.db.clear_state(uid)
            return self.send_welcome(uid)
        if data == "help":
            return self.tg.send(uid, self.help_text(), self.back_home_kb())
        if data == "cancel":
            self.db.clear_state(uid)
            ans("Cancelled")
            return self.send_welcome(uid)
        if data == "create":
            return self.start_create(uid)
        if data == "manage":
            return self.manage_list(uid, chat_id, mid)
        if data.startswith("cr:ch:"):
            state, _ = self.db.get_state(uid)
            if state != "await_channel":
                return ans("Session expired. Tap CREATE again.", True)
            self.show(chat_id, mid, f"{ic('loading')} Verifying...", None)
            return self.verify_and_continue(uid, data[6:], mid)
        if data.startswith("cr:dur:"):
            return self.finish_create(uid, data[7:], chat_id, mid, ans)
        if data.startswith("chk:"):
            return self.participate(uid, user, data[4:])
        if data == "buy":
            return self.buy_start(uid, chat_id, mid, ans)
        if data.startswith("bg:"):
            return self.buy_packs(uid, int(data[3:] or 0), chat_id, mid, ans)
        if data.startswith("bp:"):
            _, g_, i_ = data.split(":")
            return self.buy_pick(uid, int(g_), int(i_), chat_id, mid, ans)
        if data.startswith("bpaid:"):
            return self.buy_paid(uid, int(data[6:]), chat_id, mid, ans)
        if data.startswith("bx:"):
            o = self.db.order(int(data[3:]))
            if o and o["user_id"] == uid and self.db.set_order(o["id"], "created", "cancelled"):
                ans("Order cancelled")
                return self.show(chat_id, mid, f"{ic('no')} Order #{o['id']} cancelled.", self.back_home_kb())
            return ans("Order not available", True)
        if data.startswith(("oa:", "or:")):
            if not self.is_admin(uid):
                return ans("Admin only", True)
            return self.order_decide(uid, int(data[3:]), data.startswith("oa:"), chat_id, mid, ans)
        if data == "ad" or data.startswith("ad:"):
            if not self.is_admin(uid):
                return ans("Admin only", True)
            return self.admin_callback(uid, data, chat_id, mid, ans)
        m = re.match(r"^(g|gl|ga|gr|gd|gp|gs|gx|gpost|ge|gey):(\d+)(?::(\w+))?$", data)
        if m:
            return self.giveaway_callback(uid, m.group(1), int(m.group(2)), m.group(3), chat_id, mid, ans)

    # =====================================================================
    # CREATE flow
    # =====================================================================
    def start_create(self, uid):
        self.db.set_state(uid, "await_channel")
        rows = []
        for c in self.db.list_channels(uid):
            rows.append([B(f"{ic('megaphone')} {(c['title'] or 'Channel')[:32]}", f"cr:ch:{c['chat_id']}")])
        rows.append([B(f"{ic('cross')} CANCEL", "cancel", style="danger")])
        extra = "\n\n<i>Ya channel ka koi post yahan forward karo. Neeche tumhare connected channels bhi hain.</i>" if len(rows) > 1 else \
            "\n\n<i>Ya channel ka koi post yahan forward kar do.</i>"
        self.tg.send(uid, f"{ic('bolt')} <b>CREATE GIVEAWAY</b>\n{ic('div')}\n\n"
                          f"{ic('point')} Send your channel information:\n\n"
                          f"<b>Public:</b> @username\n<b>Private:</b> -1001234567890\n\n"
                          f"{ic('warn')} Pehle bot ko channel me <b>admin</b> banao (CONNECT button).{extra}", rows)

    def resolve_chat_ref(self, ref):
        ref = ref.strip()
        mt = re.match(r"^(?:https?://)?t\.me/([A-Za-z][A-Za-z0-9_]{3,})/?$", ref)
        if mt:
            ref = "@" + mt.group(1)
        if re.fullmatch(r"-\d{5,}", ref):
            return int(ref)
        if re.fullmatch(r"\d{8,}", ref):
            return int("-100" + ref)
        if re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{3,}", ref):
            return "@" + ref.lstrip("@")
        return None

    def verify_channel(self, uid, ref):
        chat_ref = self.resolve_chat_ref(str(ref))
        if chat_ref is None:
            return None, "Invalid format. Use @username ya -100xxxxxxxxxx"
        try:
            chat = self.tg.call("getChat", {"chat_id": chat_ref}, retries=1)
        except TgError:
            return None, "Channel nahi mila. Username/ID check karo aur bot ko channel me admin banao."
        if chat.get("type") not in ("channel", "supergroup"):
            return None, "Sirf channel ya supergroup allowed hai."
        bm = self.tg.get_member(chat["id"], self.bot_id)
        if not bm or bm.get("status") not in ("administrator", "creator"):
            return None, "Bot is channel me admin nahi hai. Pehle CONNECT dabake bot ko admin banao."
        if chat["type"] == "channel" and bm.get("status") == "administrator" and not bm.get("can_post_messages"):
            return None, "Bot ko 'Post Messages' permission do."
        um = self.tg.get_member(chat["id"], uid)
        if not um:
            return None, "Tumhari admin status verify nahi ho payi."
        if um.get("status") not in ("creator", "administrator"):
            return None, "Tum is channel ke admin nahi ho."
        return chat, None

    def verify_and_continue(self, uid, ref, wait_mid):
        chat, err = self.verify_channel(uid, ref)
        if err:
            return self.show(uid, wait_mid, f"{ic('cross')} {esc(err)}\n\nDobara channel info bhejo.", self.cancel_kb())
        invite = ""
        if chat.get("username"):
            invite = f"https://t.me/{chat['username']}"
        else:
            invite = chat.get("invite_link") or ""
            if not invite:
                try:
                    invite = self.tg.call("exportChatInviteLink", {"chat_id": chat["id"]}, retries=1)
                except TgError:
                    invite = ""
        data = {"chat_id": chat["id"], "chan_title": chat.get("title", ""), "username": chat.get("username"), "invite": invite}
        self.db.set_state(uid, "await_title", data)
        self.show(uid, wait_mid,
                  f"{ic('check')} <b>Channel verified:</b> {esc(chat.get('title', ''))}\n\n"
                  f"{ic('gift')} Ab giveaway ka <b>title / prizes / rules</b> bhejo.\n"
                  f"<i>Example: AJ giveaway hoga jiske sabse jyada voting usko Prizes milenge\n1st - Telegram Account</i>",
                  self.cancel_kb())

    def finish_create(self, uid, hours_s, chat_id, mid, ans):
        state, data = self.db.get_state(uid)
        if state != "await_duration" or not data.get("chat_id"):
            return ans("Session expired. Tap CREATE again.", True)
        try:
            hours = int(hours_s)
        except ValueError:
            return
        now = int(time.time())
        ends = now + hours * 3600 if hours > 0 else None
        code = self.new_code()
        gid = self.db.create_giveaway(code=code, owner_id=uid, chat_id=data["chat_id"], chat_title=data.get("chan_title", ""),
                                      chat_username=data.get("username"), invite_link=data.get("invite"),
                                      title=data["title"], created_at=now, ends_at=ends)
        g = self.db.giveaway(gid)
        link = self.deep_link(code)
        text = (f"{ic('party')} <b>NEW GIVEAWAY STARTED!</b>\n{ic('div')}\n\n<blockquote>{esc(g['title'])}</blockquote>\n\n"
                + (f"{ic('clock')} <b>Ends:</b> {fmt_ts(ends)}\n\n" if ends else "")
                + f"{ic('arrow')} <b>JOIN HERE:</b>\n{link}")
        kb = [[B(f"{ic('party')} JOIN GIVEAWAY", url=link, style="success")]]
        try:
            res = self.tg.send(g["chat_id"], text, kb)
        except TgError as e:
            self.db.delete_giveaway(gid)
            self.db.clear_state(uid)
            return self.show(chat_id, mid, f"{ic('cross')} Channel me post nahi ho paya: {esc(e.desc)}\n\n"
                                            f"Bot ko admin + Post Messages permission do aur dobara CREATE karo.",
                             self.back_home_kb())
        self.db.set_announce(gid, res["message_id"])
        try:
            self.tg.call("pinChatMessage", {"chat_id": g["chat_id"], "message_id": res["message_id"], "disable_notification": True}, retries=0)
        except TgError:
            pass
        self.db.clear_state(uid)
        self.show(chat_id, mid, f"{ic('check')} <b>GIVEAWAY CREATED!</b>\n{ic('div')}\n\n{ic('link')} Join link:\n{link}\n\nChannel me post ho gaya.", None)
        self.send_panel(uid, gid)

    # =====================================================================
    # participant flow
    # =====================================================================
    def participate(self, uid, user, code):
        g = self.db.giveaway_by_code(code)
        if not g:
            return self.tg.send(uid, f"{ic('cross')} Invalid or expired giveaway link.", self.back_home_kb())
        if g["status"] == "ended":
            return self.tg.send(uid, f"{ic('lock')} This giveaway has ended.", self.back_home_kb())
        if g["status"] == "paused":
            return self.tg.send(uid, f"{ic('pause')} Giveaway is paused right now. Try again later.", self.back_home_kb())
        if True:
            mem = self.tg.is_member(g["chat_id"], uid)
            if mem is None:
                return self.tg.send(uid, f"{ic('warn')} Channel verify nahi ho paya. Giveaway owner se bolo bot ko channel me admin rakhe.")
            if mem is False:
                rows = []
                if g["invite_link"]:
                    rows.append([B(f"{ic('megaphone')} JOIN CHANNEL", url=g["invite_link"], style="primary")])
                rows.append([B(f"{ic('check')} I JOINED - VERIFY", f"chk:{code}", style="success")])
                return self.tg.send(uid, f"{ic('lock')} Participate karne ke liye pehle channel join karo:\n<b>{esc(self.chan_name(g))}</b>", rows)
        p = self.db.participant(g["id"], uid)
        if p:
            if p["disq"]:
                return self.tg.send(uid, f"{ic('ban')} You were disqualified from this giveaway.")
            kb = [[B(f"{ic('link')} VIEW MY POST", url=self.post_link(g, p["msg_id"]), style="primary")]] if p["msg_id"] else None
            return self.tg.send(uid, f"{ic('check')} Tum already registered ho.\n\n{ic('heart')} Voting: <b>{p['votes']}</b>", kb)
        name = full_name(user)
        if not self.db.add_participant(g["id"], uid, name, user.get("username")):
            return self.tg.send(uid, f"{ic('check')} Already registered.")
        card = (f"{ic('smile')} <b>Name:</b> {esc(name)}\n{ic('heart')} <b>ID:</b> <code>{uid}</code>")
        try:
            res = self.tg.send(g["chat_id"], card, self.card_kb(g["id"], uid, 0))
        except TgError as e:
            self.db.remove_participant_row(g["id"], uid)
            log.warning("card post fail: %s", e)
            return self.tg.send(uid, f"{ic('cross')} Registration failed (channel me post nahi hua). Thodi der baad try karo.")
        self.db.set_part_msg(g["id"], uid, res["message_id"])
        plink = self.post_link(g, res["message_id"])
        share_target = plink if g["chat_username"] else self.deep_link(code)
        share = "https://t.me/share/url?url=" + quote(share_target, safe="") + "&text=" + quote("Voting for me! 💖", safe="")
        kb = [[B(f"{ic('link')} VIEW MY POST", url=plink, style="primary")],
              [B(f"{ic('send')} SHARE & GET VOTING", url=share, style="success")]]
        if self.sell_on():
            kb.append([B(f"{ic('diamond')} BUY VOTING", f"bg:{g['id']}", style="success")])
        self.tg.send(uid, f"{ic('check')} <b>Registration Successful!</b>\n\n{ic('smile')} {esc(name)}\n{ic('heart')} <code>{uid}</code>\n\n"
                          f"{ic('megaphone')} Profile shared in channel!", kb)

    def on_vote(self, cq, user, data, ans):
        try:
            _, gid_s, cand_s = data.split(":")
            gid, cand = int(gid_s), int(cand_s)
        except ValueError:
            return ans()
        uid = user["id"]
        g = self.db.giveaway(gid)
        if not g:
            return ans("Giveaway not found", True)
        if g["status"] == "ended":
            return ans(f"{ic('lock')} Giveaway has ended.", True)
        if g["status"] == "paused":
            return ans(f"{ic('pause')} Voting is paused.", True)
        if g["ends_at"] and g["ends_at"] <= int(time.time()):
            return ans(f"{ic('lock')} Giveaway time is over.", True)
        if uid == cand and not g["allow_self_vote"]:
            return ans(f"{ic('cross')} Apne aap ko voting nahi de sakte.", True)
        mem = self.tg.is_member(g["chat_id"], uid)
        if mem is False:
            return ans(f"{ic('lock')} Voting karne ke liye pehle channel join karo: {self.chan_name(g)}", True)
        if mem is None:
            return ans(f"{ic('warn')} Channel membership verify nahi ho paya. Owner se bolo bot ko admin rakhe.", True)
        res, total = self.db.cast_vote(gid, uid, cand, g["votes_per_user"])
        if res == "nocand":
            return ans("Participant removed", True)
        if res == "dup":
            return ans(f"{ic('check')} Tum is participant ko pehle hi voting de chuke ho.", True)
        if res == "limit":
            return ans(f"{ic('cross')} Voting limit reached ({g['votes_per_user']} per user).", True)
        ans(f"{ic('heart')} Voting counted! Total: {total}")
        msg = cq.get("message") or {}
        mid = msg.get("message_id")
        if mid:
            try:
                self.tg.edit_markup(msg["chat"]["id"], mid, self.card_kb(gid, cand, total))
            except TgError as e:
                log.info("vote edit fail: %s", e)

    # =====================================================================
    # MANAGE
    # =====================================================================
    def owned(self, gid, uid):
        if gid is None:
            return None
        g = self.db.giveaway(int(gid))
        if g and (g["owner_id"] == uid or self.is_admin(uid)):
            return g
        return None

    def manage_list(self, uid, chat_id, mid):
        gs = self.db.giveaways_of(uid)
        if not gs:
            text = f"{ic('manage')} <b>MANAGE</b>\n{ic('div')}\n\nTumne abhi tak koi giveaway nahi banaya. CREATE dabao."
            kb = [[B(f"{ic('create')} CREATE", "create", style="primary")], [B(f"{ic('home')} HOME", "home")]]
        else:
            dot = {"active": ic("green"), "paused": ic("yellow"), "ended": ic("red")}
            kb = [[B(f"{dot.get(g['status'], '')} {(g['chat_title'] or g['chat_username'] or 'Channel')[:26]} #{g['id']}", f"g:{g['id']}", style="primary")] for g in gs]
            kb.append([B(f"{ic('home')} HOME", "home")])
            text = f"{ic('manage')} <b>MANAGE GIVEAWAYS</b>\n{ic('div')}\n\nSelect a giveaway:"
        if chat_id and mid:
            self.show(chat_id, mid, text, kb)
        else:
            self.tg.send(uid, text, kb)

    def panel_content(self, g):
        n, v = self.db.gstats(g["id"])
        st = {"active": f"{ic('green')} ACTIVE", "paused": f"{ic('yellow')} PAUSED", "ended": f"{ic('red')} ENDED"}[g["status"]]
        text = (f"{ic('arrow')} <b>MANAGEMENT PANEL</b>\n{ic('div')}\n\n"
                f"<b>Status:</b> {st}\n<b>Channel:</b> {esc(self.chan_name(g))}\n"
                f"<b>Joined:</b> {n}\n<b>Total Voting:</b> {v}\n"
                f"<b>Voting per user:</b> {g['votes_per_user']}\n"
                f"<b>Ends:</b> {fmt_ts(g['ends_at']) if g['ends_at'] else 'No limit'}\n"
                f"<b>Link:</b> {self.deep_link(g['code'])}")
        i = g["id"]
        if g["status"] == "ended":
            kb = [[B(f"{ic('trophy')} LEADERBOARD", f"gl:{i}", style="primary")],
                  [B(f"{ic('send')} POST RESULTS", f"gpost:{i}"), B(f"{ic('file')} EXPORT CSV", f"gx:{i}")],
                  [B(f"{ic('back')} BACK", "manage")]]
        else:
            pr = (B(f"{ic('play')} RESUME", f"gp:{i}", style="success") if g["status"] == "paused"
                  else B(f"{ic('pause')} PAUSE", f"gp:{i}"))
            kb = [[B(f"{ic('plus')} ADD VOTING", f"ga:{i}", style="primary"), B(f"{ic('minus')} REMOVE VOTING", f"gr:{i}", style="danger")],
                  [B(f"{ic('trophy')} LEADERBOARD", f"gl:{i}", style="primary")],
                  [pr, B(f"{ic('gear')} SETTINGS", f"gs:{i}")],
                  [B(f"{ic('send')} POST LEADERBOARD", f"gpost:{i}"), B(f"{ic('file')} EXPORT CSV", f"gx:{i}")],
                  [B(f"{ic('ban')} DISQUALIFY", f"gd:{i}")],
                  [B(f"{ic('cross')} END GIVEAWAY", f"ge:{i}", style="danger")],
                  [B(f"{ic('back')} BACK", "manage", style="primary")]]
        return text, kb

    def send_panel(self, uid, gid, chat_id=None, mid=None):
        g = self.db.giveaway(gid)
        if not g:
            return
        text, kb = self.panel_content(g)
        if chat_id and mid:
            self.show(chat_id, mid, text, kb)
        else:
            self.tg.send(uid, text, kb)

    def lb_text(self, g, limit=10, title="LEADERBOARD"):
        rows = self.db.leaderboard(g["id"], limit)
        n, v = self.db.gstats(g["id"])
        medals = [ic("gold"), ic("silver"), ic("bronze")]
        lines = []
        for i, p in enumerate(rows):
            mark = medals[i] if i < 3 else f"<b>{i + 1}.</b>"
            lines.append(f"{mark} {esc(p['name'])} - <b>{p['votes']}</b> voting")
        body = "\n".join(lines) if lines else "<i>Abhi koi participant nahi hai.</i>"
        return (f"{ic('trophy')} <b>{title}</b>\n{ic('div')}\n\n{body}\n\n{ic('people')} Participants: {n}  |  {ic('heart')} Voting: {v}")

    def giveaway_callback(self, uid, action, gid, sub, chat_id, mid, ans):
        g = self.owned(gid, uid)
        if not g:
            return ans("Giveaway not found / access denied", True)
        back = [[B(f"{ic('back')} BACK", f"g:{gid}", style="primary")]]
        if action == "g":
            self.db.clear_state(uid)
            return self.send_panel(uid, gid, chat_id, mid)
        if action == "gl":
            return self.show(chat_id, mid, self.lb_text(g, 15), back)
        if action in ("ga", "gr", "gd"):
            if g["status"] == "ended":
                return ans("Giveaway ended", True)
            state = {"ga": "mg_add", "gr": "mg_rm", "gd": "mg_dq"}[action]
            self.db.set_state(uid, state, {"gid": gid})
            if action == "gd":
                text = f"{ic('ban')} <b>DISQUALIFY</b>\n{ic('div')}\n\nParticipant ka <b>User ID</b> bhejo:"
            else:
                what = "ADD" if action == "ga" else "REMOVE"
                text = (f"{ic('plus') if action == 'ga' else ic('minus')} <b>{what} VOTING</b>\n\n"
                        f"Participant ID aur voting bhejo:\n<code>USER_ID AMOUNT</code>\nExample: <code>8845565421 10</code>")
            return self.show(chat_id, mid, text, [[B(f"{ic('cross')} CANCEL", f"g:{gid}", style="danger")]])
        if action == "gp":
            if g["status"] == "active":
                self.db.set_gstatus(gid, "paused")
                ans("Paused")
            elif g["status"] == "paused":
                self.db.set_gstatus(gid, "active")
                ans("Resumed")
            return self.send_panel(uid, gid, chat_id, mid)
        if action == "gs":
            if g["status"] == "ended":
                return ans("Giveaway ended", True)
            if sub == "self":
                self.db.set_gopt(gid, "allow_self_vote", 0 if g["allow_self_vote"] else 1)
            elif sub == "lim":
                order = [1, 2, 3, 5, 10]
                cur = g["votes_per_user"]
                nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else 1
                self.db.set_gopt(gid, "votes_per_user", nxt)
            g = self.db.giveaway(gid)
            onoff = lambda x: f"{ic('green')} ON" if x else f"{ic('red')} OFF"
            text = (f"{ic('gear')} <b>GIVEAWAY SETTINGS</b>\n{ic('div')}\n\n"
                    f"Self voting: {onoff(g['allow_self_vote'])}\nChannel join required: {ic('lock')} ALWAYS ON\n"
                    f"Voting per user: <b>{g['votes_per_user']}</b>")
            kb = [[B(f"Self voting: {'ON' if g['allow_self_vote'] else 'OFF'}", f"gs:{gid}:self", style="primary")],
                  [B(f"Voting per user: {g['votes_per_user']} (change)", f"gs:{gid}:lim", style="primary")],
                  [B(f"{ic('back')} BACK", f"g:{gid}")]]
            return self.show(chat_id, mid, text, kb)
        if action == "gx":
            rows = self.db.all_participants(gid)
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["rank", "user_id", "name", "username", "voting", "disqualified", "joined_at"])
            for i, p in enumerate(rows, 1):
                w.writerow([i, p["user_id"], p["name"], p["username"] or "", p["votes"], p["disq"], fmt_ts(p["joined_at"])])
            data = ("\ufeff" + buf.getvalue()).encode("utf-8")
            ans("Exporting...")
            try:
                return self.tg.send_doc(uid, f"giveaway_{gid}_participants.csv", data, f"{ic('file')} Giveaway #{gid} export")
            except TgError as e:
                return self.tg.send(uid, f"{ic('cross')} Export failed: {esc(e.desc)}")
        if action == "gpost":
            title = "FINAL RESULTS" if g["status"] == "ended" else "LEADERBOARD"
            try:
                self.tg.send(g["chat_id"], self.lb_text(g, 10, title))
                return ans(f"{ic('check')} Posted in channel", True)
            except TgError as e:
                return ans(f"Post failed: {e.desc[:150]}", True)
        if action == "ge":
            if g["status"] == "ended":
                return ans("Already ended", True)
            kb = [[B(f"{ic('check')} YES, END NOW", f"gey:{gid}", style="danger")],
                  [B(f"{ic('cross')} NO", f"g:{gid}", style="success")]]
            return self.show(chat_id, mid, f"{ic('warn')} <b>END GIVEAWAY?</b>\n\nVoting band ho jayegi aur winners channel me announce honge.", kb)
        if action == "gey":
            if not self.end_giveaway(gid):
                return ans("Already ended", True)
            ans("Giveaway ended")
            return self.send_panel(uid, gid, chat_id, mid)

    def end_giveaway(self, gid):
        if not self.db.end_giveaway(gid):
            return False
        g = self.db.giveaway(gid)
        top = self.db.leaderboard(gid, 3)
        n, v = self.db.gstats(gid)
        medals = [ic("gold"), ic("silver"), ic("bronze")]
        lines = []
        for i, p in enumerate(top):
            lines.append(f"{medals[i]} <a href=\"tg://user?id={p['user_id']}\">{esc(p['name'])}</a> - <b>{p['votes']}</b> voting")
        win = "\n".join(lines) if lines else "<i>No participants</i>"
        text = (f"{ic('party')} <b>GIVEAWAY ENDED!</b>\n{ic('div')}\n\n{esc(g['title'])}\n\n"
                f"{ic('trophy')} <b>WINNERS</b>\n{win}\n\n{ic('people')} Participants: {n}  |  {ic('heart')} Voting: {v}\n\n"
                f"{ic('heart')} Thanks to everyone for participating!")
        try:
            self.tg.send(g["chat_id"], text)
        except TgError as e:
            log.warning("result post fail: %s", e)
        if g["announce_msg_id"]:
            try:
                self.tg.edit(g["chat_id"], g["announce_msg_id"],
                             f"{ic('lock')} <b>GIVEAWAY ENDED</b>\n{ic('div')}\n\n{esc(g['title'])}", [])
            except TgError:
                pass
        try:
            self.tg.send(g["owner_id"], f"{ic('lock')} Giveaway #{gid} ended.\n\n" + self.lb_text(g, 10, "FINAL LEADERBOARD"))
        except TgError:
            pass
        for i, p in enumerate(top):
            try:
                self.tg.send(p["user_id"], f"{ic('party')} Congratulations! You finished <b>#{i + 1}</b> in the giveaway of "
                                           f"<b>{esc(self.chan_name(g))}</b> with {p['votes']} voting!")
            except TgError:
                pass
        return True

    # =====================================================================
    # ADMIN PANEL
    # =====================================================================
    def admin_panel(self, uid, mid_pair):
        mt = self.db.get_setting("maintenance") == "1"
        text = f"{ic('admin')} <b>ADMIN PANEL</b>\n{ic('div')}\n\nBot owner controls."
        kb = [[B(f"{ic('backup')} DATABASE MANAGEMENT", "ad:db", style="primary")],
              [B(f"{ic('stats')} STATS", "ad:stats", style="primary"), B(f"{ic('broadcast')} BROADCAST", "ad:bc", style="primary")],
              [B(f"{ic('ban')} BAN USER", "ad:ban", style="danger"), B(f"{ic('check')} UNBAN USER", "ad:unban", style="success")],
              [B(f"{ic('diamond')} VOTING SELLING", "ad:sell", style="success"), B(f"{ic('gift')} ALL GIVEAWAYS", "ad:gv")],
              [B(f"{ic('pin')} WELCOME TEXT", "ad:wt"), B(f"{ic('star')} WELCOME IMAGE", "ad:wp")],
              [B(f"{ic('refresh')} RESET WELCOME", "ad:wr")],
              [B(f"{ic('gear')} MAINTENANCE: {'ON' if mt else 'OFF'}", "ad:mt", style="danger" if mt else "success")],
              [B(f"{ic('home')} HOME", "home")]]
        if mid_pair:
            self.show(mid_pair[0], mid_pair[1], text, kb)
        else:
            self.tg.send(uid, text, kb)

    def admin_callback(self, uid, data, chat_id, mid, ans):
        back = [[B(f"{ic('back')} BACK", "ad", style="primary")]]
        if data == "ad":
            self.db.clear_state(uid)
            self.drop_pending(uid)
            return self.admin_panel(uid, (chat_id, mid))
        act = data[3:]
        if act == "stats":
            s = self.db.stats()
            text = (f"{ic('stats')} <b>BOT STATS</b>\n{ic('div')}\n\n{ic('people')} Users: <b>{s['users']}</b> (banned {s['banned']})\n"
                    f"{ic('gift')} Giveaways: <b>{s['giveaways']}</b> (active {s['active']})\n"
                    f"{ic('user')} Participants: <b>{s['participants']}</b>\n{ic('heart')} Total voting: <b>{s['votes']}</b>\n"
                    f"{ic('megaphone')} Connected channels: <b>{s['channels']}</b>\n"
                    f"{ic('diamond')} Voting sales: <b>{s['sales']}</b> | Revenue: <b>Rs {s['revenue']}</b> | Pending: <b>{s['pending']}</b>")
            return self.show(chat_id, mid, text, back)
        if act == "sell":
            return self.sell_panel(uid, (chat_id, mid))
        if act.startswith("sell:"):
            return self.sell_action(uid, act[5:], chat_id, mid, ans)
        if act == "bc":
            self.db.set_state(uid, "adm_bc")
            return self.show(chat_id, mid, f"{ic('broadcast')} <b>BROADCAST</b>\n{ic('div')}\n\nJo message sabko bhejna hai wo ab bhejo (text/photo/video sab chalega).",
                             self.cancel_kb())
        if act == "bcgo":
            state, d = self.db.get_state(uid)
            if state != "adm_bc_confirm":
                return ans("Session expired", True)
            self.db.clear_state(uid)
            ans("Broadcast started")
            self.show(chat_id, mid, f"{ic('send')} Broadcast started in background...", None)
            threading.Thread(target=self.do_broadcast, args=(uid, d["chat"], d["mid"]), daemon=True).start()
            return
        if act in ("ban", "unban"):
            self.db.set_state(uid, f"adm_{act}")
            return self.show(chat_id, mid, f"{ic('ban')} <b>{act.upper()} USER</b>\n\nUser ka Telegram ID bhejo:", self.cancel_kb())
        if act == "gv":
            gs = self.db.all_giveaways(12)
            dot = {"active": ic("green"), "paused": ic("yellow"), "ended": ic("red")}
            kb = [[B(f"{dot.get(g['status'], '')} #{g['id']} {(g['chat_title'] or g['chat_username'] or '')[:22]}", f"ad:gx:{g['id']}", style="primary")] for g in gs]
            kb.append([B(f"{ic('back')} BACK", "ad")])
            return self.show(chat_id, mid, f"{ic('gift')} <b>ALL GIVEAWAYS</b> (latest 12)", kb)
        if act.startswith("gx:"):
            gid = int(act[3:])
            g = self.db.giveaway(gid)
            if not g:
                return ans("Not found", True)
            text, kb = self.panel_content(g)
            text += f"\n<b>Owner:</b> <code>{g['owner_id']}</code>"
            kb[-1] = [B(f"{ic('back')} BACK", "ad:gv")]
            return self.show(chat_id, mid, text, kb)
        if act == "wt":
            self.db.set_state(uid, "adm_wt")
            return self.show(chat_id, mid, f"{ic('pin')} <b>WELCOME TEXT</b>\n{ic('div')}\n\nNaya welcome text bhejo. HTML allowed: &lt;b&gt;bold&lt;/b&gt;, &lt;i&gt;italic&lt;/i&gt;. "
                                           f"Icons apne emoji se daal sakte ho.", self.cancel_kb())
        if act == "wp":
            self.db.set_state(uid, "adm_wp")
            return self.show(chat_id, mid, f"{ic('star')} <b>WELCOME IMAGE</b>\n{ic('div')}\n\nPhoto bhejo (as photo).", self.cancel_kb())
        if act == "wr":
            self.db.set_setting("welcome_text", None)
            self.db.set_setting("welcome_photo", None)
            ans("Welcome reset to default", True)
            return
        if act == "mt":
            cur = self.db.get_setting("maintenance") == "1"
            self.db.set_setting("maintenance", "0" if cur else "1")
            return self.admin_panel(uid, (chat_id, mid))
        if act == "db" or act.startswith("db:"):
            return self.db_action(uid, act[3:], chat_id, mid, ans)

    def do_broadcast(self, admin_id, from_chat, msg_id):
        ok = fail = 0
        ids = self.db.all_user_ids()
        for u in ids:
            try:
                self.tg.call("copyMessage", {"chat_id": u, "from_chat_id": from_chat, "message_id": msg_id}, retries=1)
                ok += 1
            except TgError:
                fail += 1
            time.sleep(0.05)
        try:
            self.tg.send(admin_id, f"{ic('check')} <b>Broadcast finished</b>\n\nSent: {ok}\nFailed/blocked: {fail}")
        except TgError:
            pass

    def send_backup(self, chat_id, caption=None):
        """consistent sqlite backup file bana ke chat me bhejta hai. True / False return karta hai."""
        fd, tmp = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            self.db.backup_to(tmp)
            with open(tmp, "rb") as f:
                blob = f.read()
            now = datetime.now(timezone(timedelta(minutes=C.TZ_OFFSET_MIN)))
            name = "voting_bot_backup_" + now.strftime("%Y%m%d_%H%M") + ".db"
            if not caption:
                s = self.db.stats()
                caption = (f"{ic('backup')} <b>DATABASE BACKUP</b>\n{ic('div')}\n"
                           f"{now.strftime('%d %b %Y, %I:%M %p')} {C.TZ_NAME}\n"
                           f"Size: {fmt_size(len(blob))}\n"
                           f"Users: {s['users']} | Giveaways: {s['giveaways']} | Voting: {s['votes']}\n\n"
                           f"Restore: ADMIN PANEL {ic('arrow')} DATABASE MANAGEMENT {ic('arrow')} UPLOAD BACKUP")
            self.tg.send_doc(chat_id, name, blob, caption)
            self.db.set_setting("last_backup", int(time.time()))
            return True
        except Exception as e:
            log.warning("backup fail: %s", e)
            return False
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass

    # =====================================================================
    # DATABASE MANAGEMENT
    # =====================================================================
    def pending_path(self, uid):
        d = os.path.dirname(C.DB_PATH) or "."
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, f"pending_restore_{uid}.db")

    def drop_pending(self, uid):
        try:
            os.remove(self.pending_path(uid))
        except OSError:
            pass

    def cleanup_pending(self):
        """upload karke chhod di gayi purani temp files (1 ghante se purani) hata do"""
        d = os.path.dirname(C.DB_PATH) or "."
        for f in glob.glob(os.path.join(d, "pending_restore_*.db")):
            try:
                if time.time() - os.path.getmtime(f) > 3600:
                    os.remove(f)
            except OSError:
                pass

    def tables_block(self, info):
        lines = []
        for t in ALL_TABLES:
            if t in info["tables"]:
                n = info["tables"][t]
                lines.append(f"{ic('ok')} <code>{t}</code> - {n if n is not None else '?'} rows")
            else:
                lines.append(f"{ic('no')} <code>{t}</code> - <b>MISSING</b>")
        for t in info["extra"]:
            lines.append(f"{ic('tri')} <code>{esc(t)}</code> - {info['tables'][t]} rows (extra)")
        return "\n".join(lines)

    def summary_block(self, s):
        return (f"{ic('people')} Users: <b>{s['users']}</b> (banned {s['banned']})\n"
                f"{ic('gift')} Giveaways: <b>{s['giveaways']}</b> (active {s['active']})\n"
                f"{ic('user')} Participants: <b>{s['participants']}</b>\n"
                f"{ic('heart')} Total voting: <b>{s['votes']}</b>\n"
                f"{ic('megaphone')} Channels: <b>{s['channels']}</b>\n"
                f"{ic('diamond')} Orders: <b>{s['orders']}</b> | Revenue: <b>Rs {s['revenue']}</b>")

    def db_panel(self, uid, pair=None):
        i = self.db.info()
        last = self.db.get_setting("last_backup")
        health = f"{ic('green')} HEALTHY" if i["ok"] else f"{ic('red')} PROBLEM"
        auto = f"every {C.BACKUP_HOURS} hours" if C.BACKUP_HOURS > 0 else "OFF"
        text = (f"{ic('backup')} <b>DATABASE MANAGEMENT</b>\n{ic('div')}\n\n"
                f"<b>Status:</b> {health}\n"
                f"<b>Size:</b> {fmt_size(i['size'])}\n"
                f"<b>Tables:</b> {len(ALL_TABLES) - len(i['missing'])}/{len(ALL_TABLES)} present\n"
                f"<b>Last backup:</b> {fmt_ts(int(last)) if last else 'abhi tak nahi liya'}\n"
                f"<b>Auto backup:</b> {auto}\n\n"
                f"{ic('stats')} <b>DATABASE INFO</b> - andar kya hai aur kya missing hai\n"
                f"{ic('download')} <b>BACKUP</b> - database ki file nikalo\n"
                f"{ic('upload')} <b>UPLOAD BACKUP</b> - purana backup daalo, phir RECOVER dabao")
        kb = [[B(f"{ic('stats')} DATABASE INFO", "ad:db:info", style="primary")],
              [B(f"{ic('download')} BACKUP DATABASE", "ad:db:bk", style="success"),
               B(f"{ic('upload')} UPLOAD BACKUP", "ad:db:up", style="primary")],
              [B(f"{ic('back')} BACK", "ad")]]
        if pair:
            self.show(pair[0], pair[1], text, kb)
        else:
            self.tg.send(uid, text, kb)

    def db_report(self, full=False):
        """database ki poori jankari plain text me. Message me <pre> me dikhta hai, full=True par .txt file ke liye."""
        i = self.db.info()
        s = i["summary"]
        tz = timezone(timedelta(minutes=C.TZ_OFFSET_MIN))
        last = self.db.get_setting("last_backup")
        upi = self.db.get_setting("upi")
        qr = self.db.get_setting("sell_qr")
        L = [f"DATABASE REPORT - {C.BRAND}",
             datetime.now(tz).strftime("%d %b %Y, %I:%M %p") + f" {C.TZ_NAME}",
             "=" * 38, "",
             "FILE",
             f"  Path        : {C.DB_PATH}",
             f"  Size        : {fmt_size(i['size'])}",
             f"  Modified    : {fmt_ts(i['mtime']) if i['mtime'] else '-'}",
             f"  SQLite      : {sqlite3.sqlite_version}",
             f"  Integrity   : {'OK' if i['integrity'] == 'ok' else i['integrity']}",
             f"  Last backup : {fmt_ts(int(last)) if last else 'not taken yet'}",
             f"  Auto backup : {('every %d hours' % C.BACKUP_HOURS) if C.BACKUP_HOURS > 0 else 'OFF'}",
             "",
             f"TABLES ({len(ALL_TABLES) - len(i['missing'])}/{len(ALL_TABLES)} present)"]
        for t in ALL_TABLES:
            if t in i["tables"]:
                n = i["tables"][t]
                L.append(f"  [OK]      {t:<13}{n if n is not None else '?'} rows")
            else:
                L.append(f"  [MISSING] {t}")
        for t in i["extra"]:
            L.append(f"  [EXTRA]   {t:<13}{i['tables'][t]} rows")
        L += ["",
              "DATA",
              f"  Users        : {s['users']} (banned {s['banned']})",
              f"  Giveaways    : {s['giveaways']} (active {s['active']})",
              f"  Participants : {s['participants']}",
              f"  Total voting : {s['votes']}",
              f"  Channels     : {s['channels']}",
              f"  Orders       : {s['orders']} | Revenue Rs {s['revenue']}",
              "",
              "BOT SETTINGS",
              f"  Welcome text   : {'custom' if self.db.get_setting('welcome_text') else 'default'}",
              f"  Welcome photo  : {'custom' if (self.db.get_setting('welcome_photo') or C.WELCOME_IMAGE) else 'none'}",
              f"  Voting selling : {'ON' if self.db.get_setting('sell_on') == '1' else 'OFF'}",
              f"  UPI ID         : {upi or 'not set'}",
              f"  Payment QR     : {'set' if qr else 'not set'}",
              f"  Voting packs   : {'custom' if self.db.get_setting('packs') else 'default'}",
              f"  Maintenance    : {'ON' if self.db.get_setting('maintenance') == '1' else 'OFF'}",
              "",
              "LATEST GIVEAWAYS" + ("" if full else " (5)")]
        gs = self.db.all_giveaways(50 if full else 5)
        if not gs:
            L.append("  none")
        for g in gs:
            n, v = self.db.gstats(g["id"])
            L.append(f"  #{g['id']:<4}{g['status']:<8}{self.chan_name(g)[:24]} | {n} participants | {v} voting")
        if full:
            L += ["", "CONNECTED CHANNELS"]
            chs = self.db.q("SELECT * FROM channels ORDER BY rowid DESC LIMIT 50")
            if not chs:
                L.append("  none")
            for c in chs:
                who = f"@{c['username']}" if c["username"] else str(c["chat_id"])
                L.append(f"  [{'active' if c['active'] else 'removed'}] {c['title'] or '-'} ({who})")
            L += ["", "ORDERS BY STATUS"]
            ods = self.db.q("SELECT status, COUNT(*) n, COALESCE(SUM(amount),0) a FROM orders GROUP BY status")
            if not ods:
                L.append("  none")
            for o in ods:
                L.append(f"  {o['status']:<10}{o['n']} orders | Rs {o['a']}")
        todo = [f"table '{t}' missing" for t in i["missing"]]
        if i["integrity"] != "ok":
            todo.append("integrity check failed")
        if not s["channels"]:
            todo.append("no channel connected yet")
        if not s["giveaways"]:
            todo.append("no giveaway created yet")
        if not upi:
            todo.append("UPI ID not set (needed for voting selling)")
        if not qr:
            todo.append("payment QR not set")
        L += ["", "MISSING / NOT SET"]
        L += [f"  - {x}" for x in todo] if todo else ["  nothing - sab kuch theek hai"]
        return "\n".join(L)

    def db_action(self, uid, sub, chat_id, mid, ans):
        pair = (chat_id, mid)
        if sub == "":
            self.db.clear_state(uid)
            self.drop_pending(uid)
            return self.db_panel(uid, pair)

        if sub == "info":
            rep = self.db_report()
            if len(rep) > 3300:
                rep = rep[:3300] + "\n..."
            text = f"{ic('stats')} <b>DATABASE INFO</b>\n{ic('div')}\n\n<pre>{esc(rep)}</pre>"
            kb = [[B(f"{ic('file')} DOWNLOAD REPORT (.txt)", "ad:db:rpt", style="success")],
                  [B(f"{ic('refresh')} REFRESH", "ad:db:info", style="primary"), B(f"{ic('back')} BACK", "ad:db")]]
            return self.show(chat_id, mid, text, kb)

        if sub == "rpt":
            ans("Report ban rahi hai...")
            now = datetime.now(timezone(timedelta(minutes=C.TZ_OFFSET_MIN)))
            try:
                self.tg.send_doc(uid, "database_report_" + now.strftime("%Y%m%d_%H%M") + ".txt",
                                 self.db_report(True).encode("utf-8"), f"{ic('stats')} <b>Database report</b>")
            except TgError as e:
                self.tg.send(uid, f"{ic('cross')} Report nahi bheji ja saki: {esc(e.desc)}")
            return

        if sub == "bk":
            ans("Backup ban raha hai...")
            if not self.send_backup(uid):
                self.tg.send(uid, f"{ic('cross')} Backup fail ho gaya. Dobara try karo.")
            return self.db_panel(uid)

        if sub == "up":
            self.drop_pending(uid)
            self.db.set_state(uid, "adm_up")
            text = (f"{ic('upload')} <b>UPLOAD BACKUP</b>\n{ic('div')}\n\n"
                    f"Apna database backup <code>.db</code> file yahan bhejo (document ki tarah, max 20 MB).\n\n"
                    f"File verify hone ke baad <b>RECOVER DATABASE</b> ka button aayega.")
            return self.show(chat_id, mid, text, [[B(f"{ic('cross')} CANCEL", "ad:db:cx", style="danger")]])

        if sub == "cx":
            self.db.clear_state(uid)
            self.drop_pending(uid)
            ans("Cancelled")
            return self.db_panel(uid, pair)

        if sub == "rec":
            state, _ = self.db.get_state(uid)
            path = self.pending_path(uid)
            if state != "adm_up_ready" or not os.path.exists(path):
                return ans("Pehle backup file upload karo", True)
            ans("Recover ho raha hai...")
            self.show(chat_id, mid, f"{ic('loading')} Database recover ho raha hai, thoda wait karo...", None)
            safe_ok = self.send_backup(uid, f"{ic('warn')} <b>Recover se pehle ka database</b> (safety backup)")
            ok = self.db.restore(path)
            self.drop_pending(uid)
            self.db.clear_state(uid)
            kb = [[B(f"{ic('backup')} DATABASE MANAGEMENT", "ad:db", style="primary")],
                  [B(f"{ic('home')} HOME", "home")]]
            if not ok:
                return self.show(chat_id, mid, f"{ic('cross')} Recover fail hua - file valid database nahi hai. Purana database waise hi chal raha hai.", kb)
            i = self.db.info()
            note = ("Purane database ka safety backup upar file me bheja gaya hai." if safe_ok
                    else "Safety backup nahi ban paya.")
            text = (f"{ic('ok')} <b>DATABASE RECOVERED</b>\n{ic('div')}\n\n"
                    f"Bot ab uploaded backup ke data par chal raha hai.\n\n"
                    f"<b>DATA</b>\n{self.summary_block(i['summary'])}\n\n"
                    f"{ic('check')} {note}")
            return self.show(chat_id, mid, text, kb)

    def receive_backup_upload(self, uid, m):
        cancel = [[B(f"{ic('cross')} CANCEL", "ad:db:cx", style="danger")]]
        doc = m.get("document")
        if not doc:
            return self.tg.send(uid, f"{ic('cross')} Backup <code>.db</code> file bhejo (document ki tarah, photo/text nahi).", cancel)
        if (doc.get("file_size") or 0) > 20 * 1024 * 1024:
            return self.tg.send(uid, f"{ic('cross')} File 20 MB se badi hai - Telegram bot itni badi file download nahi kar sakta.", cancel)
        self.tg.send(uid, f"{ic('loading')} Backup file check ho rahi hai...")
        try:
            blob = self.tg.download(doc["file_id"])
        except TgError as e:
            return self.tg.send(uid, f"{ic('cross')} Download fail: {esc(e.desc)}", cancel)
        path = self.pending_path(uid)
        with open(path, "wb") as f:
            f.write(blob)
        info, err = DB.inspect_file(path)
        bad = None
        if err:
            bad = f"Ye valid database file nahi hai ({esc(err)})."
        elif REQUIRED_TABLES & set(info["missing"]):
            bad = "Ye is bot ka backup nahi lagta. Missing: " + esc(", ".join(sorted(REQUIRED_TABLES & set(info["missing"]))))
        elif info["integrity"] != "ok":
            bad = "File corrupt hai (integrity check fail): " + esc(info["integrity"])
        if bad:
            self.drop_pending(uid)
            return self.tg.send(uid, f"{ic('cross')} {bad}\n\nSahi backup file bhejo.", cancel)
        name = doc.get("file_name") or "backup.db"
        self.db.set_state(uid, "adm_up_ready", {"name": name})
        cur = self.db.info()
        text = (f"{ic('ok')} <b>BACKUP FILE VERIFIED</b>\n{ic('div')}\n\n"
                f"<b>File:</b> <code>{esc(name)}</code>\n"
                f"<b>Size:</b> {fmt_size(info['size'])}\n"
                f"<b>Integrity:</b> {ic('ok')} OK\n\n"
                f"<b>TABLES</b>\n{self.tables_block(info)}\n\n")
        if info["missing"]:
            text += f"{ic('warn')} Missing tables recover ke baad apne aap ban jayengi.\n\n"
        text += (f"<b>UPLOADED BACKUP</b>\n{self.summary_block(info['summary'])}\n\n"
                 f"<b>CURRENT DATABASE</b>\n{self.summary_block(cur['summary'])}\n\n"
                 f"{ic('warn')} RECOVER dabate hi current data replace ho jayega aur bot isi backup ke data par chalega. "
                 f"Recover se pehle purane database ka safety backup aapko bhej diya jayega.")
        kb = [[B(f"{ic('refresh')} RECOVER DATABASE", "ad:db:rec", style="success")],
              [B(f"{ic('cross')} CANCEL", "ad:db:cx", style="danger")]]
        return self.tg.send(uid, text, kb)

    # =====================================================================
    # VOTING SELLING
    # =====================================================================
    def sell_on(self):
        return self.db.get_setting("sell_on") == "1" and bool(self.db.get_setting("upi"))

    @staticmethod
    def parse_packs(raw):
        out = []
        for part in re.split(r"[,\n]+", raw or ""):
            m = re.match(r"^\s*(\d+)\s*[=:@-]\s*(\d+)\s*$", part)
            if m and int(m.group(1)) > 0 and int(m.group(2)) > 0:
                out.append((int(m.group(1)), int(m.group(2))))
        return out[:8]

    def packs(self):
        return self.parse_packs(self.db.get_setting("packs") or "10=10,50=45,100=80,500=350")

    def sell_panel(self, uid, pair):
        on = self.db.get_setting("sell_on") == "1"
        upi = self.db.get_setting("upi")
        s = self.db.stats()
        packs = "\n".join(f"{ic('tri')} {v} voting = Rs {p}" for v, p in self.packs())
        text = (f"{ic('diamond')} <b>VOTING SELLING</b>\n{ic('div')}\n\n"
                f"<b>Status:</b> {ic('green') + ' ON' if on else ic('red') + ' OFF'}\n"
                f"<b>UPI:</b> {('<code>' + esc(upi) + '</code>') if upi else 'not set'}\n"
                f"<b>QR:</b> {'set' if self.db.get_setting('sell_qr') else 'not set'}\n\n<b>Packs</b>\n{packs}\n\n"
                f"Sales: <b>{s['sales']}</b> | Revenue: <b>Rs {s['revenue']}</b> | Pending: <b>{s['pending']}</b>")
        kb = [[B(f"{ic('refresh')} TURN {'OFF' if on else 'ON'}", "ad:sell:tog", style="danger" if on else "success")],
              [B(f"{ic('key')} SET UPI ID", "ad:sell:upi", style="primary"), B(f"{ic('star')} SET QR", "ad:sell:qr", style="primary")],
              [B(f"{ic('plan')} SET PACKS", "ad:sell:packs", style="primary")],
              [B(f"{ic('clock')} PENDING ORDERS ({s['pending']})", "ad:sell:orders")],
              [B(f"{ic('back')} BACK", "ad")]]
        if pair:
            self.show(pair[0], pair[1], text, kb)
        else:
            self.tg.send(uid, text, kb)

    def sell_action(self, uid, act, chat_id, mid, ans):
        if act == "tog":
            if self.db.get_setting("sell_on") != "1" and not self.db.get_setting("upi"):
                return ans("Pehle UPI ID set karo", True)
            self.db.set_setting("sell_on", "0" if self.db.get_setting("sell_on") == "1" else "1")
            return self.sell_panel(uid, (chat_id, mid))
        cancel = [[B(f"{ic('cross')} CANCEL", "ad:sell", style="danger")]]
        if act == "upi":
            self.db.set_state(uid, "adm_upi")
            return self.show(chat_id, mid, f"{ic('key')} <b>SET UPI ID</b>\n\nApni UPI ID bhejo (example: <code>name@okhdfc</code>)", cancel)
        if act == "qr":
            self.db.set_state(uid, "adm_qr")
            return self.show(chat_id, mid, f"{ic('star')} <b>SET QR</b>\n\nPayment QR ki photo bhejo.", cancel)
        if act == "packs":
            self.db.set_state(uid, "adm_packs")
            return self.show(chat_id, mid, f"{ic('plan')} <b>SET PACKS</b>\n\nHar line me <code>voting=price</code> bhejo (max 8):\n"
                                           f"<code>10=10\n50=45\n100=80\n500=350</code>", cancel)
        if act == "orders":
            rows = self.db.pending_orders(10)
            if not rows:
                return ans("Koi pending order nahi", True)
            ans(f"{len(rows)} pending orders bheje")
            for o in rows:
                self.send_order_to(uid, o)

    def order_caption(self, o):
        g = self.db.giveaway(o["giveaway_id"])
        p = self.db.participant(o["giveaway_id"], o["user_id"])
        return (f"{ic('diamond')} <b>VOTING ORDER #{o['id']}</b>\n{ic('div')}\n\n"
                f"<b>User:</b> {esc(p['name'] if p else '?')} (<code>{o['user_id']}</code>)\n"
                f"<b>Giveaway:</b> #{o['giveaway_id']} {esc(self.chan_name(g) if g else '')}\n"
                f"<b>Voting:</b> {o['votes']}\n<b>Amount:</b> Rs {o['amount']}\n<b>UTR:</b> {esc(o['utr'] or 'not given')}")

    def send_order_to(self, admin_id, o):
        kb = [[B(f"{ic('ok')} APPROVE", f"oa:{o['id']}", style="success"), B(f"{ic('no')} REJECT", f"or:{o['id']}", style="danger")]]
        try:
            if o["proof"]:
                self.tg.send_photo(admin_id, o["proof"], self.order_caption(o), kb)
            else:
                self.tg.send(admin_id, self.order_caption(o), kb)
        except TgError as e:
            log.warning("order notify fail: %s", e)

    def valid_buy_target(self, uid, gid):
        g = self.db.giveaway(gid)
        p = self.db.participant(gid, uid) if g else None
        if not g or g["status"] != "active" or not p or p["disq"]:
            return None
        return g

    def buy_start(self, uid, chat_id, mid, ans):
        if not self.sell_on():
            return ans("Voting selling abhi band hai", True)
        gs = self.db.user_participations(uid)
        if not gs:
            return self.show(chat_id, mid, f"{ic('warn')} Voting kharidne ke liye pehle kisi giveaway me register karo.", self.back_home_kb())
        if len(gs) == 1:
            return self.buy_packs(uid, gs[0]["id"], chat_id, mid, ans)
        kb = [[B(f"{(g['chat_title'] or g['chat_username'] or 'Giveaway')[:28]} #{g['id']}", f"bg:{g['id']}", style="primary")] for g in gs]
        kb.append([B(f"{ic('home')} HOME", "home")])
        self.show(chat_id, mid, f"{ic('diamond')} <b>BUY VOTING</b>\n{ic('div')}\n\nKis giveaway ke liye?", kb)

    def buy_packs(self, uid, gid, chat_id, mid, ans):
        if not self.sell_on():
            return ans("Voting selling abhi band hai", True)
        g = self.valid_buy_target(uid, gid)
        if not g:
            return ans("Is giveaway me tum active participant nahi ho", True)
        kb = [[B(f"{v} VOTING - Rs {p}", f"bp:{gid}:{i}", style="success")] for i, (v, p) in enumerate(self.packs())]
        kb.append([B(f"{ic('home')} HOME", "home")])
        self.show(chat_id, mid, f"{ic('diamond')} <b>BUY VOTING</b>\n{ic('div')}\n\n<b>Giveaway:</b> {esc(self.chan_name(g))}\n\nPack chuno:", kb)

    def buy_pick(self, uid, gid, idx, chat_id, mid, ans):
        if not self.sell_on():
            return ans("Voting selling abhi band hai", True)
        g = self.valid_buy_target(uid, gid)
        packs = self.packs()
        if not g or idx < 0 or idx >= len(packs):
            return ans("Not available", True)
        if self.db.user_pending_count(uid) >= 3:
            return ans("Tumhare 3 orders pehle se pending hain. Pehle unhe complete karo.", True)
        votes, price = packs[idx]
        oid = self.db.create_order(uid, gid, votes, price)
        upi = self.db.get_setting("upi")
        text = (f"{ic('diamond')} <b>ORDER #{oid}</b>\n{ic('div')}\n\n"
                f"<b>Voting:</b> {votes}\n<b>Amount:</b> Rs {price}\n\n"
                f"{ic('key')} <b>Pay to UPI:</b>\n<code>{esc(upi)}</code>\n\n"
                f"{ic('warn')} Exact amount <b>Rs {price}</b> bhejo. Payment ke baad <b>I HAVE PAID</b> dabao aur screenshot bhejo (UTR/Txn ID caption me likho).")
        kb = [[B(f"{ic('ok')} I HAVE PAID", f"bpaid:{oid}", style="success")],
              [B(f"{ic('no')} CANCEL ORDER", f"bx:{oid}", style="danger")]]
        qr = self.db.get_setting("sell_qr")
        if qr:
            try:
                self.tg.send_photo(uid, qr, f"{ic('star')} Scan &amp; pay Rs {price}")
            except TgError:
                pass
        self.tg.send(uid, text, kb)

    def buy_paid(self, uid, oid, chat_id, mid, ans):
        o = self.db.order(oid)
        if not o or o["user_id"] != uid or o["status"] != "created":
            return ans("Order not available", True)
        self.db.set_state(uid, "await_proof", {"oid": oid})
        self.tg.send(uid, f"{ic('upload')} <b>Payment screenshot bhejo</b> (photo ki tarah).\n"
                          f"Caption me <b>UTR / Transaction ID</b> likh do.", [[B(f"{ic('cross')} CANCEL", "cancel", style="danger")]])

    def receive_proof(self, uid, user, m, text, data):
        o = self.db.order(data.get("oid") or 0)
        if not o or o["user_id"] != uid or o["status"] != "created":
            self.db.clear_state(uid)
            return self.tg.send(uid, f"{ic('cross')} Order available nahi hai. /start se dobara try karo.")
        photos = m.get("photo")
        if not photos:
            return self.tg.send(uid, f"{ic('cross')} Screenshot photo bhejo (file nahi, photo).", [[B(f"{ic('cross')} CANCEL", "cancel", style="danger")]])
        cap = m.get("caption") or text or ""
        mt = re.search(r"\b\d{9,18}\b", cap)
        utr = mt.group(0) if mt else None
        if utr and self.db.utr_used(utr):
            return self.tg.send(uid, f"{ic('cross')} Ye UTR pehle use ho chuka hai. Sahi screenshot bhejo.")
        if not self.db.attach_proof(o["id"], photos[-1]["file_id"], utr):
            self.db.clear_state(uid)
            return self.tg.send(uid, f"{ic('cross')} Order already processed.")
        self.db.clear_state(uid)
        o = self.db.order(o["id"])
        for a in C.ADMIN_IDS:
            self.send_order_to(a, o)
        self.tg.send(uid, f"{ic('ok')} <b>Request sent!</b>\n\nOrder #{o['id']} admin approval ke liye gaya hai. Approve hote hi voting add ho jayegi.",
                     self.back_home_kb())

    def order_decide(self, admin_uid, oid, approve, chat_id, mid, ans):
        o = self.db.order(oid)
        if not o or o["status"] != "pending":
            return ans("Already processed / not found", True)
        who = esc(self.db.one("SELECT first_name FROM users WHERE id=?", (admin_uid,))["first_name"] if self.db.one("SELECT 1 FROM users WHERE id=?", (admin_uid,)) else admin_uid)
        if approve:
            g = self.db.giveaway(o["giveaway_id"])
            p = self.db.participant(o["giveaway_id"], o["user_id"])
            if not g or g["status"] == "ended" or not p or p["disq"]:
                return ans("Giveaway ended ya participant disqualified - REJECT karo", True)
            if not self.db.set_order(oid, "pending", "approved"):
                return ans("Already processed", True)
            new = self.db.adjust_votes(o["giveaway_id"], o["user_id"], o["votes"])
            self.refresh_card(g, o["user_id"], p["msg_id"], new)
            try:
                self.tg.send(o["user_id"], f"{ic('ok')} <b>Payment approved!</b>\n\n{o['votes']} voting add ho gayi. Total voting: <b>{new}</b>")
            except TgError:
                pass
            status = f"{ic('ok')} APPROVED by {who}"
        else:
            if not self.db.set_order(oid, "pending", "rejected"):
                return ans("Already processed", True)
            try:
                self.tg.send(o["user_id"], f"{ic('no')} <b>Order #{oid} rejected.</b>\n\nPayment verify nahi hui. Galti lage to @{C.OWNER_USERNAME} se contact karo.")
            except TgError:
                pass
            status = f"{ic('no')} REJECTED by {who}"
        ans("Done")
        try:
            self.tg.call("editMessageCaption", {"chat_id": chat_id, "message_id": mid, "caption": self.order_caption(self.db.order(oid)) + f"\n\n<b>{status}</b>",
                                                "parse_mode": "HTML", "reply_markup": {"inline_keyboard": []}}, retries=0)
        except TgError:
            try:
                self.tg.edit(chat_id, mid, self.order_caption(self.db.order(oid)) + f"\n\n<b>{status}</b>", [])
            except TgError:
                pass

    # =====================================================================
    # background jobs
    # =====================================================================
    def scheduler_loop(self):
        last_backup = time.time()
        while not self.stop:
            try:
                now = int(time.time())
                for r in self.db.expired_giveaways(now):
                    log.info("auto-ending giveaway %s", r["id"])
                    self.end_giveaway(r["id"])
                self.cleanup_pending()
                if C.BACKUP_HOURS > 0 and C.ADMIN_IDS and time.time() - last_backup >= C.BACKUP_HOURS * 3600:
                    last_backup = time.time()
                    self.send_backup(C.ADMIN_IDS[0])
            except Exception:
                log.exception("scheduler error")
            time.sleep(20)


# =====================================================================
# START
# =====================================================================
def main():
    if not C.BOT_TOKEN or C.BOT_TOKEN.startswith("PASTE_"):
        print("ERROR: main.py ke upar CONFIG me BOT_TOKEN daalo.")
        sys.exit(1)
    if not C.ADMIN_IDS or C.ADMIN_IDS == [123456789]:
        log.warning("ADMIN_IDS abhi default hai - main.py me apna Telegram ID daalo, warna admin panel nahi khulega.")
    bot = Bot()
    try:
        me = bot.init_me()
    except TgError as e:
        print(f"ERROR: BOT_TOKEN galat hai ya Telegram se connect nahi hua: {e}")
        sys.exit(1)
    log.info("Bot started as @%s | admins=%s", me.get("username"), C.ADMIN_IDS)
    threading.Thread(target=bot.scheduler_loop, daemon=True).start()
    bot.run()


if __name__ == "__main__":
    main()
