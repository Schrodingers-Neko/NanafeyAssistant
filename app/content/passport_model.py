"""Miyoushe / HoYoLAB sign-ins ("passports") for the window (PLAN.md, M5 step 1).

Shared by the Accounts page, the sidebar card and the sign-in dialog. Lists what's saved, loads avatars
into a disk cache, and runs the network steps (finishing a QR sign-in, refreshing, signing out) on the
thread pool. A game account is linked to a passport when the passport's roles include a Nexus Anima role
with the same UID on the same server. Daily check-ins (module.hoyo.checkin, tasks.hoyo.checkin) run from
here too: on request, and once a day by themselves while Nanafey is open (`daily_checkin_auto`).
"""
import os
from datetime import datetime, timedelta

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtGui import QPixmap

from app.common import background
from module.hoyo import checkin, client, session
from module.hoyo.store import PassportStore
from module.localization import tr
from module.logger import log

GAME_BIZ = {"cn": "abc_cn", "global": "abc_global"}
REFRESH_AFTER = timedelta(hours=12)     # Profile and roles are loaded again after this long
CHECK_EVERY_MS = 3 * 60 * 60 * 1000     # While Nanafey runs, look for sign-ins due a refresh this often
RETRY_AFTER_MS = 15_000     # One more try after a network error before telling the user
CHECKIN_FIRST_MS = 20_000   # The automatic daily check-in looks a little after start…
CHECKIN_EVERY_MS = 30 * 60 * 1000   # …and then this often, so it also happens after midnight (Beijing time)
AUTO_CHECKIN = "daily_checkin_auto"
SIGNED_OUT_CODES = session.SIGNED_OUT_CODES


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
    signedOut = Signal(object)  # A passport whose stoken stopped working; emitted once, when that's found
    checkedIn = Signal(object)  # {pid: [checkin.Result]} after a check-in run (manual or automatic)

    def __init__(self, parent=None, *, store=None, send=None):
        super().__init__(parent)
        self.store = store or PassportStore()
        self._send = send or client.default_send  # Tests pass a fake Miyoushe.
        self._passports = ()
        self._pixmaps = {}
        self._pendants = {}  # Miyoushe avatar frames, by passport id
        self.busy = set()       # Passport ids with a refresh or sign-out running
        self.checking = set()   # Passport ids with a check-in running
        self._lapseReported = {}  # Passport id → the day its lapsed sign-in was last reported by the automatic run
        self.journal = checkin.journal(self.store)
        self.reload()
        self.checkTimer = QTimer(self)
        self.checkTimer.setInterval(CHECK_EVERY_MS)
        self.checkTimer.timeout.connect(self._refreshStale)
        self.checkinTimer = QTimer(self)
        self.checkinTimer.setInterval(CHECKIN_EVERY_MS)
        self.checkinTimer.timeout.connect(self.autoCheckIn)
        if network_enabled():
            QTimer.singleShot(1500, self._refreshStale)
            self.checkTimer.start()
            QTimer.singleShot(CHECKIN_FIRST_MS, self.autoCheckIn)
            self.checkinTimer.start()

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

    def pendant(self, passport):
        """The avatar frame (挂件) the user wears on Miyoushe, or None."""
        return self._pendants.get(passport.id) if passport is not None else None

    # ── Background work ─────────────────────────────────────────────────────

    def _run(self, work, done):
        background.run(work, done)

    def _loadAvatars(self):
        """Avatars and avatar frames: from the cache folder, else downloaded in the background."""
        self._loadImages(self._pixmaps, {p.id: p.avatar_url for p in self._passports if p.avatar_url})
        self._loadImages(self._pendants, {p.id: p.pendant_url for p in self._passports if p.pendant_url})

    def _loadImages(self, pixmaps, wanted):
        for pid in list(pixmaps):
            if pid not in wanted:
                del pixmaps[pid]
        for pid, url in wanted.items():
            from module.hna import content
            path = content.image_path(url, avatar_folder())
            if os.path.isfile(path):
                pixmap = QPixmap(path)
                if not pixmap.isNull():
                    pixmaps[pid] = pixmap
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
                        pixmaps[pid] = pixmap
                        self.changed.emit()
            self._run(work, done)

    def finish_sign_in(self, server, tokens):
        """After the QR code was confirmed: save the sign-in now (the user is done), then load the web
        tokens, profile and roles in the background. Miyoushe can take a while from abroad."""
        passport = self.store.save(server, tokens)
        self.reload()
        self.refresh(passport.id)
        return passport

    def refresh(self, pid, *, quiet=False, retried=False):
        """Profile and roles again, with new web cookies only if the saved ones lapsed (module.hoyo.session)."""
        passport = self.store.get(pid)
        if passport is None or pid in self.busy or self.store.tokens(pid) is None:
            return
        self.busy.add(pid)
        self.changed.emit()
        store, send = self.store, self._send

        def work():
            return session.refresh(store, pid, send=send, log=log)

        def finished(_result, error):
            self.busy.discard(pid)
            if isinstance(error, session.SignedOut):
                self.store.mark_expired(pid)
                log.warning(f"米游社 / HoYoLAB 登录已失效，需要重新登录：{error}")
                self.failed.emit("expired")
                self.signedOut.emit(self.store.get(pid) or passport)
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
        try:
            self.journal.forget(pid)
        except OSError:
            pass
        self.reload()

    # ── Daily check-in ──────────────────────────────────────────────────────

    def attention(self):
        """(kind, text) when a sign-in needs the user, for the sidebar avatar's mark; else None. A lapsed
        sign-in ("warning": no check-in, avatar or characters until it's signed in again), or a check-in
        that didn't finish today ("error")."""
        lapsed = [p for p in self._passports if p.status != "ok"]
        if any(checkin.chosen_roles(p) for p in lapsed):
            return "warning", tr("米游社 / HoYoLAB 登录已失效，无法签到，请前往账号页重新登录")
        if lapsed:
            return "warning", tr("米游社 / HoYoLAB 登录已失效，请在账号页重新登录")
        for passport in (p for p in self._passports if checkin.chosen_roles(p)):
            results = self.journal.results(passport.id)
            if results and not all(r.ok for r in results):
                return "error", tr("今日米游社 / HoYoLAB 签到未全部完成，详情请查看账号页")
        return None

    def checkin_results(self, pid):
        """Today's check-in results for a sign-in, or None if it hasn't run today."""
        return self.journal.results(pid)

    def set_checkin_games(self, pid, games):
        """What a sign-in checks in (game_biz for a whole game, checkin.role_key for one character), or None
        for everything it has."""
        self.store.set_checkin(pid, games)
        self.reload()

    def check_in(self, pid=None, *, auto=False):
        """Check in one sign-in (or all of them) on the thread pool. Automatic runs skip what's done today,
        stay quiet in the window and send the usual notification. False if nothing was started."""
        wanted = [p for p in self._passports if (pid is None or p.id == pid) and p.status == "ok"
                  and p.id not in self.checking and checkin.chosen_roles(p)]
        lapsed = []
        if auto:
            wanted = [p for p in wanted if not self.journal.done_today(p.id)]
            # A lapsed sign-in can't check in, but the automatic run says so once a day (in its notification):
            # unattended, nobody would notice the rewards stopped.
            day = checkin.today()
            lapsed = [p.id for p in self._passports if (pid is None or p.id == pid) and p.status != "ok"
                      and checkin.chosen_roles(p) and self._lapseReported.get(p.id) != day]
            self._lapseReported.update(dict.fromkeys(lapsed, day))
        if not wanted and not lapsed:
            return False
        ids = [p.id for p in wanted]
        self.checking.update(ids)
        self.changed.emit()
        store, send, only = self.store, self._send, ids + lapsed

        def work():
            from tasks.hoyo.checkin import run_checkins
            return run_checkins(store=store, only=only, skip_done=auto, send=send, notify=auto)

        def finished(results, error):
            self.checking.difference_update(ids)
            if error is not None:
                log.warning(f"米游社 / HoYoLAB 签到没能完成：{error}")
            for found_pid, found in (results or {}).items():
                # Only a sign-in found lapsed just now: one already marked was told about when it was found.
                if found_pid in ids and any(r.state == "expired" and not r.game for r in found):
                    passport = self.store.get(found_pid)
                    if passport is not None:
                        self.signedOut.emit(passport)
            self.reload()
            self.checkedIn.emit(results or {})
        self._run(work, finished)
        return True

    @Slot()
    def autoCheckIn(self):
        try:
            from module.config import cfg
            if not cfg.get_value(AUTO_CHECKIN, True):
                return
        except Exception:
            return
        if network_enabled():
            self.check_in(auto=True)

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
