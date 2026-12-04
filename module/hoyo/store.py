"""Saved Miyoushe / HoYoLAB sign-ins ("passports") in the accounts folder (PLAN.md, M5 step 1).

`passports.yaml` lists them with what's safe to show (nickname, avatar, cached roles); each passport's
tokens sit in `passports/<id>.bin`, encrypted with Windows DPAPI for the current user, like a game
account's `secret.bin`. `passports/device.json` keeps this install's device id, so Miyoushe sees one
device rather than a new one on every call.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path

from ruamel.yaml import YAML

from module.accounts.files import write_bytes, write_yaml
from utils import paths

from .client import Device, Profile, Role, Tokens

SERVERS = ("cn", "global")


@dataclass(frozen=True)
class Passport:
    id: str                         # "<server>_<stuid>"
    server: str                     # "cn" (Miyoushe) or "global" (HoYoLAB)
    stuid: str
    nickname: str = ""
    avatar_url: str = ""
    pendant_url: str = ""
    roles: tuple = field(default=())  # Role
    updated_at: str = ""
    status: str = "ok"              # "ok" or "expired" (sign in again)
    checkin: tuple | None = None    # What to check in daily: game_biz (all its characters) or one character
                                    # (checkin.role_key); None = everything it has (checkin.py)

    def roles_for(self, game_biz):
        return tuple(role for role in self.roles if role.game_biz == game_biz)


def passport_id(server, stuid):
    if server not in SERVERS or not str(stuid).isdigit():
        raise ValueError("无效的米游社 / HoYoLAB 账号")
    return f"{server}_{stuid}"


class PassportStore:
    def __init__(self, root=None, *, protect=None, unprotect=None):
        self.root = Path(paths.accounts_dir() if root is None else root)
        self.folder = self.root / "passports"
        if protect is None or unprotect is None:
            from utils.encryption import wdp_decrypt, wdp_encrypt
            protect, unprotect = protect or wdp_encrypt, unprotect or wdp_decrypt
        self._protect, self._unprotect = protect, unprotect

    # ── Index ───────────────────────────────────────────────────────────────

    @property
    def index_path(self):
        return self.root / "passports.yaml"

    def list(self) -> tuple[Passport, ...]:
        try:
            data = YAML(typ="safe", pure=True).load(self.index_path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            return ()
        found = []
        for row in data.get("passports") or ():
            try:
                roles = tuple(Role(**role) for role in row.get("roles") or ())
                checkin = row.get("checkin")
                checkin = tuple(str(key) for key in checkin) if isinstance(checkin, list) else None
                passport = Passport(**{k: v for k, v in row.items() if k not in ("roles", "checkin")})
                found.append(replace(passport, roles=roles, checkin=checkin))
            except (TypeError, ValueError):
                continue
        return tuple(found)

    def get(self, pid) -> Passport | None:
        return next((p for p in self.list() if p.id == pid), None)

    def _write_index(self, passports):
        rows = []
        for passport in passports:
            row = asdict(passport)
            row["roles"] = [asdict(role) for role in passport.roles]
            row["checkin"] = None if passport.checkin is None else list(passport.checkin)
            rows.append(row)
        write_yaml(self.index_path, {"passports": rows})

    # ── Secrets ─────────────────────────────────────────────────────────────

    def _secret_path(self, pid):
        passport_id(*pid.split("_", 1))  # Rejects anything that isn't "<server>_<digits>".
        return self.folder / f"{pid}.bin"

    def tokens(self, pid) -> Tokens | None:
        try:
            raw = self._unprotect(self._secret_path(pid).read_bytes())
            return Tokens(**json.loads(raw.decode("utf-8")))
        except (OSError, ValueError, TypeError):
            return None

    def save(self, server, tokens: Tokens, profile: Profile | None = None, roles=()) -> Passport:
        """Add or update a passport after signing in (or refreshing). Secrets first, then the listing."""
        pid = passport_id(server, tokens.stuid)
        write_bytes(self._secret_path(pid), self._protect(json.dumps(asdict(tokens)).encode("utf-8")))
        existing = self.get(pid)
        passport = existing or Passport(pid, server, tokens.stuid)
        if profile is not None:
            passport = replace(passport, nickname=profile.nickname, avatar_url=profile.avatar_url,
                               pendant_url=profile.pendant_url)
        if roles:
            passport = replace(passport, roles=tuple(roles))
        passport = replace(passport, status="ok", updated_at=datetime.now().isoformat(timespec="seconds"))
        others = [p for p in self.list() if p.id != pid]
        self._write_index([*others, passport])
        return passport

    def set_checkin(self, pid, games):
        """What this sign-in checks in daily: game_biz (every character of the game) and single characters
        (checkin.role_key), or None for everything."""
        games = None if games is None else tuple(dict.fromkeys(str(key) for key in games))
        self._write_index([replace(p, checkin=games) if p.id == pid else p for p in self.list()])

    def mark_expired(self, pid):
        passports = [replace(p, status="expired") if p.id == pid else p for p in self.list()]
        self._write_index(passports)

    def remove(self, pid):
        """Sign out: forget the tokens and the listing."""
        try:
            self._secret_path(pid).unlink()
        except FileNotFoundError:
            pass
        self._write_index([p for p in self.list() if p.id != pid])

    # ── Device ──────────────────────────────────────────────────────────────

    def device(self) -> Device:
        path = self.folder / "device.json"
        try:
            device_id = json.loads(path.read_text(encoding="utf-8"))["device_id"]
            if isinstance(device_id, str) and len(device_id) == 32:
                return Device(device_id)
        except (OSError, ValueError, KeyError, TypeError):
            pass
        device = Device.new()
        write_bytes(path, json.dumps({"device_id": device.device_id}).encode("utf-8"))
        return device
