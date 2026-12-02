"""Miyoushe / HoYoLAB sign-ins ("passports") for the window (PLAN.md, M5 step 1).

Shared by the Accounts page, the sidebar card and the sign-in dialog. Lists what's saved, loads avatars
into a disk cache, and runs the network steps (finishing a QR sign-in, refreshing, signing out) on the
thread pool. A game account is linked to a passport when the passport's roles include a Nexus Anima role
with the same UID on the same server.
"""
import os
from datetime import datetime, timedelta

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot
from PySide6.QtGui import QPixmap

from module.hoyo import client
from module.hoyo.store import PassportStore
from module.logger import log

GAME_BIZ = {"cn": "abc_cn", "global": "abc_global"}
REFRESH_AFTER = timedelta(hours=12)
RETRY_AFTER_MS = 15_000     # One more try after a network error before telling the user
# Miyoushe's answers when the stoken itself is no longer accepted: the user has to sign in again.
SIGNED_OUT_CODES = (-100, -1004, -3101, -10001, 10001)


class _Signals(QObject):
    done = Signal(object, object)


class _Job(QRunnable):
    def __init__(self, work):
        super().__init__()
        self.work = work
        self.signals = _Signals()

    def run(self):
        try:
            result, error = self.work(), None
        except Exception as caught:  # The job must report back; messages never carry tokens (client.py).
            result, error = None, caught
        try:
            self.signals.done.emit(result, error)
        except RuntimeError:
            pass  # The window closed meanwhile.


def is_network_error(error):
    """No answer from Miyoushe at all (timeouts, refused connections), as opposed to Miyoushe saying no."""
    return isinstance(error, client.HoyoError) and error.code is None and "网络错误" in str(error)


def avatar_folder():
    from utils import paths
    return os.path.join(paths.cache_dir(), "avatars")


def network_enabled():
    from module.hna import content
    return content.NETWORK_ENABLED


class PassportModel(QObject):
    changed = Signal()
    failed = Signal(str)        # A user-facing message for a refresh or sign-in that went wrong

    def __init__(self, parent=None, *, store=None, send=None):
        super().__init__(parent)
        self.store = store or PassportStore()
        self._send = send or client.default_send  # Tests pass a fake Miyoushe.
        self._passports = ()
        self._pixmaps = {}
        self._jobs = set()
        self.busy = set()       # Passport ids with a refresh or sign-out running
        self.reload()
        if network_enabled():
            QTimer.singleShot(1500, self._refreshStale)

    # ── Reading ─────────────────────────────────────────────────────────────

    def reload(self):
        self._passports = self.store.list()
        self._loadAvatars()
        self.changed.emit()

    def passports(self):
        return self._passports

    def primary(self):
        """The passport to show when no game account is saved: the first one that's still signed in."""
        return next((p for p in self._passports if p.status == "ok"), None) or next(iter(self._passports), None)

    def for_account(self, uid, server="cn"):
        """The passport whose Nexus Anima role is this game account, or None."""
        biz = GAME_BIZ.get(server or "cn")
        for passport in self._passports:
            if passport.server == (server or "cn") and any(r.game_uid == str(uid) for r in passport.roles_for(biz)):
                return passport
        return None

    def linked(self, uid, server="cn", link=""):
        """The passport shown for a game account: the pinned one, none when turned off, else by UID."""
        if link == "none":
            return None
        if link:
            pinned = next((p for p in self._passports if p.id == link), None)
            if pinned is not None:
                return pinned
        return self.for_account(uid, server)

    def role_for(self, passport, uid):
        """This game account's Nexus Anima role on the passport (level, server name), or None."""
        if passport is None:
            return None
        return next((r for r in self.game_roles(passport) if r.game_uid == str(uid)), None)

    def unclaimed(self, saved_uids):
        """(passport, role) for Nexus Anima characters on signed-in passports with no saved account."""
        saved = {str(uid) for uid in saved_uids}
        found, seen = [], set()
        for passport in self._passports:
            if passport.status != "ok":
                continue
            for role in self.game_roles(passport):
                if role.game_uid not in saved and role.game_uid not in seen:
                    seen.add(role.game_uid)
                    found.append((passport, role))
        return tuple(found)

    def game_roles(self, passport):
        return passport.roles_for(GAME_BIZ.get(passport.server, "abc_cn"))

    def avatar(self, passport):
        return self._pixmaps.get(passport.id) if passport is not None else None

    # ── Background work ─────────────────────────────────────────────────────

    def _run(self, work, done):
        job = _Job(work)
        job.signals.done.connect(done)
        job.signals.done.connect(lambda *_args, job=job: self._jobs.discard(job))
        self._jobs.add(job)
        QThreadPool.globalInstance().start(job)

    def _loadAvatars(self):
        wanted = {p.id: p.avatar_url for p in self._passports if p.avatar_url}
        for pid in list(self._pixmaps):
            if pid not in wanted:
                del self._pixmaps[pid]
        for pid, url in wanted.items():
            from module.hna import content
            path = content.image_path(url, avatar_folder())
            if os.path.isfile(path):
                pixmap = QPixmap(path)
                if not pixmap.isNull():
                    self._pixmaps[pid] = pixmap
                    continue
            if not network_enabled():
                continue

            def work(url=url):
                from module.hna import content
                return content.download_image(url, folder=avatar_folder())

            def done(path, error, pid=pid):
                if error is None and path:
                    pixmap = QPixmap(path)
                    if not pixmap.isNull():
                        self._pixmaps[pid] = pixmap
                        self.changed.emit()
            self._run(work, done)

    def _fetchAll(self, server, tokens):
        """Web tokens, profile and roles for a passport, saved. Runs on the thread pool."""
        device = self.store.device()
        send = self._send
        if server == "global":  # HoYoLAB: its own account server and community APIs
            from module.hoyo import hoyolab
            tokens = hoyolab.exchange_web_tokens(device, tokens, send=send)
            self.store.save(server, tokens)
            profile = hoyolab.profile(device, tokens, send=send)
            roles = hoyolab.roles(device, tokens, send=send)
            return self.store.save(server, tokens, profile, roles)
        tokens = client.exchange_web_tokens(device, tokens, send=send)
        self.store.save(server, tokens)
        profile = client.profile(tokens, send=send)
        roles = client.roles(tokens, send=send)
        return self.store.save(server, tokens, profile, roles)

    def finish_sign_in(self, server, tokens):
        """After the QR code was confirmed: save the sign-in now (the user is done), then load the web
        tokens, profile and roles in the background. Miyoushe can take a while from abroad."""
        passport = self.store.save(server, tokens)
        self.reload()
        self.refresh(passport.id)
        return passport

    def refresh(self, pid, *, quiet=False, retried=False):
        passport = self.store.get(pid)
        tokens = self.store.tokens(pid)
        if passport is None or tokens is None or pid in self.busy:
            return
        self.busy.add(pid)
        self.changed.emit()

        def work():
            return self._fetchAll(passport.server, tokens)

        def finished(_result, error):
            self.busy.discard(pid)
            if isinstance(error, client.HoyoError) and error.code in SIGNED_OUT_CODES:
                self.store.mark_expired(pid)
                log.warning(f"米游社登录已失效，需要重新扫码：{error}")
                self.failed.emit("expired")
            elif error is not None and is_network_error(error) and not retried:
                log.info(f"读取米游社资料遇到网络问题，{RETRY_AFTER_MS // 1000} 秒后重试：{error}")
                self.busy.add(pid)  # Still loading, as far as the user is concerned.
                QTimer.singleShot(RETRY_AFTER_MS, self, lambda: self._retry(pid, quiet))
            elif error is not None:
                log.warning(f"刷新米游社资料失败：{error}")
                if not quiet:
                    self.failed.emit(str(error))
            self.reload()
        self._run(work, finished)

    def _retry(self, pid, quiet):
        self.busy.discard(pid)
        self.refresh(pid, quiet=quiet, retried=True)

    def sign_out(self, pid):
        self.store.remove(pid)
        self.reload()

    @Slot()
    def _refreshStale(self):
        now = datetime.now()
        for passport in self._passports:
            try:
                stale = now - datetime.fromisoformat(passport.updated_at) > REFRESH_AFTER
            except (TypeError, ValueError):
                stale = True
            stale = stale or not passport.nickname  # Signed in, but the profile never loaded.
            if passport.status == "ok" and stale:
                self.refresh(passport.id, quiet=True)


def model_for(window):
    model = getattr(window, "passportModel", None)
    from shiboken6 import isValid
    if not isinstance(model, PassportModel) or not isValid(model):
        model = PassportModel(window)
        try:
            window.passportModel = model
        except AttributeError:
            pass
    return model
