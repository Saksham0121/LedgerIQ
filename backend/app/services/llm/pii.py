"""Names and IDs of employees and vendors become stable tokens (EMP_3F09A1, VEN_77C2D0) before
anything is sent to an LLM, and are swapped back for display.

Tokens come from an HMAC of the entity's ID, so the same person always gets the same token
(which keeps LLM cache keys stable) and the token alone doesn't reveal who it is.
"""

import hashlib
import hmac
import re
from pathlib import Path

import polars as pl

from app.core.config import get_settings

MIN_LENGTH = 3  # shorter strings would match inside ordinary words
TOKEN = re.compile(r"\b(?:EMP|VEN)_[0-9A-F]{6}\b")


def token(kind: str, ident: str) -> str:
    secret = get_settings().jwt_secret.get_secret_value().encode()
    digest = hmac.new(secret, f"pii:{kind}:{ident}".encode(), hashlib.sha256).hexdigest()
    return f"{kind}_{digest[:6].upper()}"


class Masker:
    def __init__(self, people: list[tuple[str, str, str | None]]):
        """`people` is (kind, id, display name or None) for every employee and vendor."""
        self.to_token: dict[str, str] = {}
        self.to_display: dict[str, str] = {}
        self.to_ident: dict[str, str] = {}
        for kind, ident, name in people:
            if not ident:
                continue
            tok = token(kind, ident)
            self.to_display[tok] = name or ident
            self.to_ident[tok] = ident
            for text in (ident, name):
                if text and len(text.strip()) >= MIN_LENGTH:
                    self.to_token[text.strip().lower()] = tok
        known = sorted(
            self.to_token, key=len, reverse=True
        )  # longest first: "Ann Lee" before "Ann"
        self._real = (
            re.compile(r"(?<!\w)(" + "|".join(map(re.escape, known)) + r")(?!\w)", re.IGNORECASE)
            if known
            else None
        )
        self._tokens = TOKEN

    @classmethod
    def for_dataset(cls, folder: Path) -> "Masker":
        """Everyone the dataset names: employees, vendors, and the people on ledger lines."""
        sources = {
            "employees.parquet": [("EMP", "employee_id", "name")],
            "vendors.parquet": [("VEN", "vendor_id", "name")],
            "expenses.parquet": [
                ("EMP", "employee_id", "employee_name"),
                ("EMP", "approver_id", None),
            ],
            "gl_lines.parquet": [
                ("VEN", "vendor_id", "vendor_name"),
                ("EMP", "created_by", None),
                ("EMP", "approved_by", None),
            ],
        }
        people: list[tuple[str, str, str | None]] = []
        for file, columns in sources.items():
            if not (folder / file).exists():
                continue
            frame = pl.scan_parquet(folder / file)
            present = set(frame.collect_schema())
            for kind, ident, name in columns:
                if ident not in present:
                    continue
                name = name if name in present else None
                pairs = frame.select(
                    pl.col(ident).cast(pl.String), pl.col(name) if name else pl.lit(None)
                ).unique()
                people += [(kind, i, n) for i, n in pairs.collect().iter_rows() if i]
        # a named row wins over an id-only row for the same token's display name
        people.sort(key=lambda p: p[2] is not None)
        return cls(people)

    def mask(self, value):
        """Every known name or ID inside `value` (str, list or dict, recursively) -> its token."""
        if isinstance(value, str):
            if self._real is None:
                return value
            return self._real.sub(lambda m: self.to_token[m.group(0).lower()], value)
        if isinstance(value, dict):
            return {k: self.mask(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.mask(v) for v in value]
        return value

    def unmask(self, value):
        """Tokens -> real names, for display inside LedgerIQ."""
        if isinstance(value, str):
            return self._tokens.sub(lambda m: self.to_display.get(m.group(0), m.group(0)), value)
        if isinstance(value, dict):
            return {k: self.unmask(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.unmask(v) for v in value]
        return value
