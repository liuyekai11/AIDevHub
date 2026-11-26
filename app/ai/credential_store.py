"""Provider credential store: the API key the user saves inside the app.

P1.3's only configuration route so far was ``.env`` plus a restart. This
store adds the second route the Models page needs: one API key per provider,
saved from the GUI, picked up by the manager's next ``refresh()``.

Rules this store keeps:

* **Precedence**: an environment variable always wins. A key saved here is
  used only when the environment has none, so a developer's ``.env`` (or a
  shell export, or CI) is never silently overridden by what someone typed
  into a window once.
* **The value never goes back out**: the GUI can save a key and ask whether
  one is stored, and nothing else. No read API returns the key, so no page,
  log line or report can show it.
* **Local, small, strict**: a JSON file with ``0o600`` permissions (POSIX)
  in the application's data directory; every read re-checks shape, size and
  permissions and treats anything unexpected as "no key". A value is only
  accepted when it is printable ASCII, 8–200 characters, with no whitespace
  inside — which also keeps it out of trouble if a provider ever puts it in
  a header.
* **No network, no third-party crypto**: saving writes the file and nothing
  else. The application cannot protect a key on a machine it does not own;
  the file mode and the directory are the boundary, and the report says so.
"""
from __future__ import annotations

import json
import logging
import os
import stat
from pathlib import Path
from typing import Dict, Mapping, Optional

from ..core.exceptions import ProviderError

logger = logging.getLogger(__name__)

#: Where the credential file lives, relative to the application's data dir.
CREDENTIALS_FILE = "provider_credentials.json"
STORE_VERSION = 1
_MIN_KEY_BYTES = 8
_MAX_KEY_BYTES = 200
#: The file's own cap: a key is 200 bytes, so a legitimate file is tiny.
_MAX_FILE_BYTES = 64 * 1024


class KeyRejected(ValueError):
    """A key that will not be stored. ``reason`` is a stable code."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.detail = detail or reason


class CredentialError(ProviderError):
    """A key change the app refuses (disabled, wrong provider, env wins).

    ``code`` is stable for the page; ``detail`` is a sentence for the user.
    """

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code
        self.detail = detail or code


def _validate_key(value: object) -> str:
    """Return the key stripped of nothing — whitespace is refused, not cut."""
    if not isinstance(value, str):
        raise KeyRejected("key_not_text", "the key must be text")
    stripped = value.strip()
    if not stripped:
        raise KeyRejected("key_empty", "the key is empty")
    if stripped != value:
        # A pasted key with a newline would be sent as part of the header;
        # refuse it instead of guessing which characters were meant.
        raise KeyRejected("key_has_whitespace",
                          "the key has leading or trailing whitespace")
    if any(ch.isspace() or not ch.isprintable() for ch in value):
        raise KeyRejected("key_has_whitespace",
                          "the key contains whitespace or control characters")
    if not value.isascii():
        raise KeyRejected("key_not_ascii",
                          "the key contains non-ASCII characters")
    encoded = value.encode("ascii")
    if not _MIN_KEY_BYTES <= len(encoded) <= _MAX_KEY_BYTES:
        raise KeyRejected("key_length",
                          f"the key must be {_MIN_KEY_BYTES}-"
                          f"{_MAX_KEY_BYTES} characters")
    return value


class ProviderCredentialStore:
    """Keys saved in the app, one per provider id."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self._path = Path(path)

    @classmethod
    def under(cls, data_dir: str | os.PathLike[str]
              ) -> "ProviderCredentialStore":
        return cls(Path(data_dir) / CREDENTIALS_FILE)

    @property
    def path(self) -> Path:
        return self._path

    # ------------------------------------------------------------------
    def stored_keys(self) -> Dict[str, str]:
        """Every stored key, by provider id. Never logs, never raises."""
        data = self._read()
        keys = data.get("keys") if isinstance(data, dict) else None
        if not isinstance(keys, dict):
            return {}
        result: Dict[str, str] = {}
        for provider_id, value in keys.items():
            if not isinstance(provider_id, str) or not provider_id.strip():
                continue
            try:
                result[provider_id] = _validate_key(value)
            except KeyRejected:
                logger.warning("credential entry ignored: provider=%s",
                               provider_id)
        return result

    def stored_key(self, provider_id: str) -> Optional[str]:
        return self.stored_keys().get(provider_id)

    def has_key(self, provider_id: str) -> bool:
        return self.stored_key(provider_id) is not None

    def save(self, provider_id: str, api_key: str) -> Dict[str, object]:
        """Store one key. Returns ``{"provider_id", "changed"}`` — no value."""
        if not isinstance(provider_id, str) or not provider_id.strip():
            raise KeyRejected("provider_unknown", "no provider id was given")
        key = _validate_key(api_key)
        keys = self.stored_keys()
        changed = keys.get(provider_id) != key
        keys[provider_id] = key
        self._write(keys)
        logger.info("provider_key_saved: provider=%s changed=%s",
                    provider_id, changed)
        return {"provider_id": provider_id, "changed": changed}

    def clear(self, provider_id: str) -> bool:
        """Remove the stored key. ``True`` when one was removed."""
        keys = self.stored_keys()
        if provider_id not in keys:
            return False
        keys.pop(provider_id)
        self._write(keys)
        logger.info("provider_key_cleared: provider=%s", provider_id)
        return True

    # ------------------------------------------------------------------
    def _read(self) -> dict:
        path = self._path
        try:
            if not path.exists():
                return {}
            info = path.stat()
            if info.st_size > _MAX_FILE_BYTES:
                logger.warning("credential file ignored: too large")
                return {}
            if os.name == "posix" and stat.S_IMODE(info.st_mode) & 0o077:
                # The file is readable by someone else: refuse its content
                # rather than use a key another account could have edited.
                logger.warning("credential file ignored: permissions too open")
                return {}
            raw = path.read_bytes()
        except OSError:
            logger.warning("credential file unreadable")
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            logger.warning("credential file is not valid JSON")
            return {}
        if not isinstance(data, dict) or data.get("version") != STORE_VERSION:
            logger.warning("credential file has an unknown shape")
            return {}
        return data

    def _write(self, keys: Dict[str, str]) -> None:
        payload = {"version": STORE_VERSION,
                   "keys": dict(sorted(keys.items()))}
        text = json.dumps(payload, ensure_ascii=True, indent=2) + "\n"
        path = self._path
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        descriptor = os.open(str(temporary), flags, 0o600)
        try:
            if os.name == "posix":
                os.fchmod(descriptor, 0o600)
            os.write(descriptor, text.encode("ascii"))
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        os.replace(str(temporary), str(path))
        if os.name == "posix":
            os.chmod(path, 0o600)


def usable_env_value(environ: Mapping[str, str],
                     env_name: Optional[str]) -> Optional[str]:
    """The environment key, if it carries a value; ``None`` otherwise.

    The one rule both :func:`effective_api_key` and :func:`api_key_status`
    apply, so what the app uses and what it says never disagree:

    * absent, empty, or whitespace-only (``" "``, ``"\\t"``, ``"\\n"``…) is
      **not configured** — a ``DEEPSEEK_API_KEY=`` line in ``.env``, or one
      that only holds a stray space, must never be reported as a key;
    * a value with surrounding whitespace is used stripped: whitespace is
      never a meaningful part of a key, and sending it in a header fails.
    """
    if not env_name:
        return None
    value = environ.get(env_name)
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def effective_api_key(provider_id: str, environ: Mapping[str, str],
                      env_name: Optional[str],
                      store: Optional[ProviderCredentialStore],
                      *, allow_saved: bool = True) -> Optional[str]:
    """The key the app will use: the environment first, then the store.

    Returns the value so the provider can be built; callers that face the
    user (pages, reports) use :func:`api_key_status` instead. ``allow_saved``
    is what the application sets once the user has made the saving keys
    decision; until then a stored key does not count. A blank environment
    value does not count as a key either, so a saved key is still used.
    """
    value = usable_env_value(environ, env_name)
    if value is not None:
        return value
    if store is None or not allow_saved:
        return None
    return store.stored_key(provider_id)


def api_key_status(provider_id: str, environ: Mapping[str, str],
                   env_name: Optional[str],
                   store: Optional[ProviderCredentialStore],
                   *, allow_saved: bool = True) -> str:
    """``env`` / ``saved`` / ``none`` — never the value.

    Uses the same :func:`usable_env_value` rule as :func:`effective_api_key`.
    """
    if usable_env_value(environ, env_name) is not None:
        return "env"
    if store is not None and allow_saved and store.has_key(provider_id):
        return "saved"
    return "none"


__all__ = [
    "CREDENTIALS_FILE", "CredentialError", "KeyRejected",
    "ProviderCredentialStore", "api_key_status", "effective_api_key",
    "usable_env_value", "STORE_VERSION",
]
