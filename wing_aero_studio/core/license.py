"""Hardware-locked licensing.

A license key is a signed record:  WAS1-<base32(payload | signature)>
payload  = compact JSON {n: licensee, o: organisation, e: edition, h: product id,
                         i: issue date, x: expiry date or "", s: serial}
signature = Ed25519 over the payload bytes.

Only the public key ships with the application. Keys are produced by the separate
License Manager, which holds the private key.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import platform
import uuid
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PUBLIC_KEY_HEX = "2f45965c337cbec47f94f00f13daf7dc9a7fd186493a0de200322d73cd189298"
PREFIX = "WAS1-"
EDITIONS = ("Student", "Team", "Professional")


# ------------------------------------------------------------------ hardware
def _windows_ids() -> list[str]:
    ids = []
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                           winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0))
        ids.append(str(winreg.QueryValueEx(k, "MachineGuid")[0]))
    except Exception:
        pass
    try:
        import ctypes
        serial = ctypes.c_uint32()
        ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(os.environ.get("SystemDrive", "C:") + "\\"), None, 0,
            ctypes.byref(serial), None, None, None, 0)
        ids.append(f"{serial.value:08X}")
    except Exception:
        pass
    return ids


def _posix_ids() -> list[str]:
    ids = []
    for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            with open(p) as fh:
                ids.append(fh.read().strip())
                break
        except OSError:
            continue
    return ids


def product_id() -> str:
    """Stable identifier of this computer, shown to the user as XXXX-XXXX-XXXX-XXXX."""
    ids = _windows_ids() if os.name == "nt" else _posix_ids()
    if not ids:
        ids = [platform.node(), f"{uuid.getnode():012x}"]
    h = hashlib.sha256(("|".join(ids) + "|WingAeroStudio").encode()).hexdigest().upper()
    return "-".join(h[i:i + 4] for i in range(0, 16, 4))


# ------------------------------------------------------------------ keys
@dataclass
class License:
    licensee: str
    organisation: str
    edition: str
    product_id: str
    issued: str
    expires: str          # "" = perpetual
    serial: str

    @property
    def perpetual(self) -> bool:
        return not self.expires

    def days_left(self) -> int | None:
        if self.perpetual:
            return None
        return (dt.date.fromisoformat(self.expires) - dt.date.today()).days


def _b32(data: bytes) -> str:
    return base64.b32encode(data).decode().rstrip("=")


def _unb32(text: str) -> bytes:
    text = text.upper()
    return base64.b32decode(text + "=" * (-len(text) % 8))


def format_key(payload: bytes, signature: bytes) -> str:
    body = _b32(len(payload).to_bytes(2, "big") + payload + signature)
    return PREFIX + "-".join(body[i:i + 5] for i in range(0, len(body), 5))


def decode_key(key: str) -> tuple[bytes, bytes]:
    key = "".join(key.split())
    if not key.upper().startswith(PREFIX):
        raise ValueError("This is not a Wing Aero Studio license key.")
    raw = _unb32(key[len(PREFIX):].replace("-", ""))
    n = int.from_bytes(raw[:2], "big")
    payload, sig = raw[2:2 + n], raw[2 + n:]
    if len(sig) != 64:
        raise ValueError("The license key is incomplete.")
    return payload, sig


def verify(key: str, pid: str | None = None, public_hex: str = PUBLIC_KEY_HEX) -> License:
    """Return the License or raise ValueError with a message for the user."""
    try:
        payload, sig = decode_key(key)
    except ValueError:
        raise
    except Exception:
        raise ValueError("The license key could not be read. Check that it was copied completely.")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_hex)).verify(sig, payload)
    except InvalidSignature:
        raise ValueError("The license key is not valid.")
    d = json.loads(payload.decode())
    lic = License(d.get("n", ""), d.get("o", ""), d.get("e", "Professional"), d.get("h", ""),
                  d.get("i", ""), d.get("x", ""), d.get("s", ""))
    pid = pid or product_id()
    if lic.product_id != pid:
        raise ValueError(f"This key was issued for computer {lic.product_id}, "
                         f"but this computer is {pid}.")
    if lic.expires and dt.date.fromisoformat(lic.expires) < dt.date.today():
        raise ValueError(f"The license expired on {lic.expires}.")
    return lic


# ------------------------------------------------------------------ storage
def license_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    d = os.path.join(base, "WingAeroStudio")
    os.makedirs(d, exist_ok=True)
    return d


def _path():
    return os.path.join(license_dir(), "license.key")


def _stamp_path():
    return os.path.join(license_dir(), "state.dat")


def save_key(key: str):
    with open(_path(), "w") as fh:
        fh.write(key.strip())


def remove_key():
    if os.path.exists(_path()):
        os.remove(_path())


def stored_key() -> str | None:
    try:
        with open(_path()) as fh:
            return fh.read().strip() or None
    except OSError:
        return None


def _check_clock():
    """Refuse to run if the system date moved back by more than a day since last use."""
    today = dt.date.today()
    last = None
    try:
        with open(_stamp_path()) as fh:
            raw = fh.read().strip()
        date_s, mac = raw.split("|")
        if hashlib.sha256((date_s + product_id()).encode()).hexdigest()[:16] == mac:
            last = dt.date.fromisoformat(date_s)
    except Exception:
        pass
    if last and today < last - dt.timedelta(days=1):
        raise ValueError("The system date is earlier than the last time the program was used. "
                         "Correct the date and time of this computer.")
    if not last or today > last:
        with open(_stamp_path(), "w") as fh:
            s = today.isoformat()
            fh.write(s + "|" + hashlib.sha256((s + product_id()).encode()).hexdigest()[:16])


def current_license() -> tuple[License | None, str]:
    """(license, message). license is None when the program must not run."""
    key = stored_key()
    if not key:
        return None, "No license is installed on this computer."
    try:
        _check_clock()
        return verify(key), "Active"
    except ValueError as exc:
        return None, str(exc)
