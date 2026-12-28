"""Local configuration and profile loading/saving (no network, no receipt data persisted)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

SETTINGS_FILE = Path.home() / ".receipt_renamer.json"
APP_DIR = Path(__file__).resolve().parent.parent
# Your own profiles.json (kept off GitHub by .gitignore) wins; the example ships with the app.
USER_PROFILES_FILE = APP_DIR / "profiles.json"
EXAMPLE_PROFILES_FILE = APP_DIR / "profiles.example.json"


def default_profiles_file() -> Path:
    return USER_PROFILES_FILE if USER_PROFILES_FILE.is_file() else EXAMPLE_PROFILES_FILE

FALLBACK_PROFILES: dict = {
    "default_profile": "Corporate",
    "accounts": [],
    "account_hints": {},
    "profiles": {
        "Corporate": {"types": []},
    },
}


@dataclass
class ProfilesConfig:
    default_profile: str
    accounts: list[str]
    account_hints: dict[str, str]
    profiles: dict[str, list[str]]  # profile_name -> ordered list of transaction types

    def profile_names(self) -> list[str]:
        return list(self.profiles.keys())

    def types_for(self, profile: str, custom_types: list[str] | None = None) -> list[str]:
        base = list(self.profiles.get(profile) or next(iter(self.profiles.values()), []))
        seen = {t.casefold() for t in base}
        for t in custom_types or []:
            if t and t.casefold() not in seen:
                base.append(t)
                seen.add(t.casefold())
        return base

    def accounts_with_custom(self, custom_accounts: list[str] | None = None) -> list[str]:
        base = list(self.accounts)
        seen = {a.casefold() for a in base}
        for a in custom_accounts or []:
            if a and a.casefold() not in seen:
                base.append(a)
                seen.add(a.casefold())
        return base


def load_profiles(path: Path | None = None) -> ProfilesConfig:
    path = path or default_profiles_file()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        raw = FALLBACK_PROFILES

    profiles_raw = raw.get("profiles") or FALLBACK_PROFILES["profiles"]
    profiles = {
        name: list(cfg.get("types", [])) if isinstance(cfg, dict) else list(cfg)
        for name, cfg in profiles_raw.items()
    }
    if not profiles:
        profiles = {"Corporate": []}

    default_profile = raw.get("default_profile", "")
    if default_profile not in profiles:
        default_profile = next(iter(profiles))

    return ProfilesConfig(
        default_profile=default_profile,
        accounts=list(raw.get("accounts", [])),
        account_hints={str(k): str(v) for k, v in (raw.get("account_hints") or {}).items()},
        profiles=profiles,
    )


@dataclass
class AppSettings:
    day_first: bool = False
    ext: str = ".PDF"
    spaces: str = " "
    use_ocr: bool = True
    include_header: bool = False
    profile: str = "Corporate"
    last_dir: str = field(default_factory=lambda: str(Path.home()))
    custom_types_by_profile: dict[str, list[str]] = field(default_factory=dict)
    custom_accounts: list[str] = field(default_factory=list)
    text_size: str = "Normal"  # Small | Normal | Large | Extra large

    def custom_types_for(self, profile: str) -> list[str]:
        return self.custom_types_by_profile.setdefault(profile, [])


def load_settings(path: Path = SETTINGS_FILE, default_profile: str = "Corporate") -> AppSettings:
    settings = AppSettings(profile=default_profile)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return settings

    if not isinstance(raw, dict):
        return settings

    # Migrate legacy flat custom_types list into the default profile
    legacy_custom = raw.get("custom_types")
    by_profile = raw.get("custom_types_by_profile")
    if isinstance(by_profile, dict):
        settings.custom_types_by_profile = {
            str(k): [str(x) for x in v if x]
            for k, v in by_profile.items()
            if isinstance(v, list)
        }
    elif isinstance(legacy_custom, list) and legacy_custom:
        settings.custom_types_by_profile[default_profile] = [str(x) for x in legacy_custom if x]

    for key in (
        "day_first",
        "ext",
        "spaces",
        "use_ocr",
        "include_header",
        "profile",
        "last_dir",
        "text_size",
    ):
        if key in raw:
            setattr(settings, key, raw[key])

    if isinstance(raw.get("custom_accounts"), list):
        settings.custom_accounts = [str(x) for x in raw["custom_accounts"] if x]

    return settings


def save_settings(settings: AppSettings, path: Path = SETTINGS_FILE) -> None:
    try:
        payload = json.dumps(asdict(settings), indent=2)
        path.write_text(payload, encoding="utf-8")
        if os.name == "posix":
            os.chmod(path, 0o600)
    except Exception:
        pass
