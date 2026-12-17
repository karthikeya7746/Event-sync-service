"""Application settings.

Settings are read once from environment variables, with documented defaults.
Invalid settings raise ConfigError so the service fails fast at startup
instead of running with a broken configuration.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# backend/app/config.py -> parents[2] is the repository root (local development).
REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_DATA_DIR = REPO_ROOT / "data"
DEFAULT_STATIC_DIR = REPO_ROOT / "frontend" / "dist"
# Working assumption: naive timestamps are interpreted in America/New_York.
# The supplied dataset suggests Eastern US offices, but that does not prove every
# naive timestamp was recorded in that zone. Override with DEFAULT_TIMEZONE.
DEFAULT_TIMEZONE = "America/New_York"
# Assumption: inferred from the calendar organizers' email addresses.
DEFAULT_INTERNAL_DOMAINS = ("firma.com",)

# Placeholder vocabularies for CRM client identity. Kept separate on purpose:
# "Multiple" means several parties; "TBD" means the identity is unknown.
MULTI_PARTY_PLACEHOLDERS = frozenset({"multiple", "various", "several"})
UNKNOWN_IDENTITY_PLACEHOLDERS = frozenset({"tbd", "tba", "n/a", "na", "unknown", "none"})

# Personal / free email providers. Their domain says nothing about which company a
# person belongs to, so it must never count as organization (company) evidence.
# The person's own address can still identify the person (name <-> local part).
PERSONAL_EMAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "msn.com",
    "yahoo.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "gmx.com",
})


class ConfigError(ValueError):
    """Raised when a setting is invalid."""


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    static_dir: Path
    default_timezone: str
    internal_domains: tuple[str, ...]


def _parse_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ConfigError(f"DEFAULT_TIMEZONE '{name}' is not a valid IANA timezone") from exc
    return name


def _parse_domains(raw: str) -> tuple[str, ...]:
    domains = tuple(sorted({d.strip().lower() for d in raw.split(",") if d.strip()}))
    if not domains:
        raise ConfigError("INTERNAL_DOMAINS must contain at least one domain")
    return domains


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    """Build Settings from environment variables (or any mapping, for tests)."""
    return Settings(
        data_dir=Path(env.get("DATA_DIR", str(DEFAULT_DATA_DIR))),
        static_dir=Path(env.get("STATIC_DIR", str(DEFAULT_STATIC_DIR))),
        default_timezone=_parse_timezone(env.get("DEFAULT_TIMEZONE", DEFAULT_TIMEZONE)),
        internal_domains=_parse_domains(
            env.get("INTERNAL_DOMAINS", ",".join(DEFAULT_INTERNAL_DOMAINS))
        ),
    )
