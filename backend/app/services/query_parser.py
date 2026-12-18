"""Pull exact identifiers out of a free-text question: payer, plan type, state, group code,
CARC, RARCs, procedure codes and a labelled date of service. Nothing is inferred beyond what
the text says (and a state implied by the payer name itself, e.g. BCBS of Texas)."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any

import yaml

from app.config import PROJECT_ROOT

_GROUP_CARC = re.compile(r"\b(CO|PR|OA|PI|CR)[\s\-]*(\d{1,3}|[A-Z]\d{1,2})\b", re.I)
_BARE_CARC = re.compile(r"\b(?:CARC|reason code|denial code|adjustment code|denied for|denial)\s*#?\s*(\d{1,3}|[A-Z]\d{1,2})\b", re.I)
_RARC = re.compile(r"\b(MA\d{2,3}|N\d{1,3}|M\d{1,3})\b", re.I)
# Five-character procedure codes. Amounts ($12500, 12,500.00) and decimals are not codes.
_PROC = re.compile(r"(?<![$\d.,])\b(\d{4}[0-9FTU]|[A-V]\d{4})\b(?![.,]?\d)")
_DOS = re.compile(r"\b(?:DOS|date of service|service date)\s*(?:of|was|is|on|:|-)?\s*(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})", re.I)
# Two-letter codes that are also RCM abbreviations are not read as states: CO (group code), MA (Medicare
# Advantage), PA (prior auth), ID, MD, AR (accounts receivable), NC (non-covered), VA, GA (modifier), OR, IN, OK, ME, HI.
_STATES = {"AL", "AK", "AZ", "CA", "CT", "DE", "FL", "IL", "IA", "KS", "KY", "LA", "MI", "MN", "MS", "MO", "MT", "NE", "NV",
           "NH", "NJ", "NM", "NY", "ND", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "WA", "WV", "WI", "WY", "DC"}
_STATE_NAMES = {"texas": "TX", "california": "CA", "florida": "FL", "new york": "NY", "louisiana": "LA", "oklahoma": "OK",
                "new mexico": "NM", "arizona": "AZ", "georgia": "GA", "illinois": "IL"}


@lru_cache
def _payer_config() -> dict[str, Any]:
    with (PROJECT_ROOT / "config" / "payers.yaml").open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _alias_pattern(alias: str, plan: bool = False) -> re.Pattern[str]:
    body = r"\s+".join(re.escape(p) for p in alias.split())
    # A plan alias followed by a number is something else ("POS 11" is a place of service).
    tail = r"(?!\s*\d)" if plan else ""
    return re.compile(rf"(?<![\w+]){body}(?![\w+]){tail}", re.I)


@lru_cache
def _payer_patterns() -> list[tuple[re.Pattern[str], str, str | None, int]]:
    out = []
    for p in _payer_config().get("payers", []):
        for a in {p["name"], *p.get("aliases", [])}:
            out.append((_alias_pattern(a), p["name"], p.get("state"), len(a)))
    return sorted(out, key=lambda x: -x[3])


@lru_cache
def _plan_patterns() -> list[tuple[re.Pattern[str], str, int]]:
    out = []
    for value, aliases in (_payer_config().get("plan_types") or {}).items():
        for a in {value, *aliases}:
            out.append((_alias_pattern(a, plan=True), value, len(a)))
    return sorted(out, key=lambda x: -x[2])


def canonical_payer(name: str | None) -> str | None:
    """Exact alias lookup (case-insensitive). Returns None when the name is not a known alias."""
    if not name:
        return None
    key = " ".join(name.split()).lower()
    for p in _payer_config().get("payers", []):
        if key in {p["name"].lower(), *(a.lower() for a in p.get("aliases", []))}:
            return p["name"]
    return None


def known_payers() -> list[str]:
    return [p["name"] for p in _payer_config().get("payers", [])]


@dataclass
class QueryContext:
    payer: str | None = None
    plan_type: str | None = None
    state: str | None = None
    group_code: str | None = None
    carc: str | None = None
    rarcs: list[str] = field(default_factory=list)
    procedure_codes: list[str] = field(default_factory=list)
    service_date: dt.date | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["service_date"] = self.service_date.isoformat() if self.service_date else None
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> QueryContext:
        d = dict(d or {})
        sd = d.get("service_date")
        d["service_date"] = dt.date.fromisoformat(sd) if sd else None
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    @property
    def code_label(self) -> str | None:
        if not self.carc and not self.rarcs:
            return None
        base = f"{self.group_code}-{self.carc}" if self.group_code and self.carc else (f"CARC {self.carc}" if self.carc else "")
        return " ".join(x for x in [base, *self.rarcs] if x)

    def merged_onto(self, prev: QueryContext) -> QueryContext:
        """Values from this turn win. A new denial code replaces the previous code set; a new payer
        clears the previous plan and state unless this turn states them too."""
        out = QueryContext(**{**asdict(prev), "rarcs": list(prev.rarcs), "procedure_codes": list(prev.procedure_codes)})
        if self.payer and self.payer != prev.payer:
            out.payer, out.plan_type, out.state = self.payer, None, None
        if self.plan_type:
            out.plan_type = self.plan_type
        if self.state:
            out.state = self.state
        if self.carc and self.carc != prev.carc:
            out.carc, out.group_code, out.rarcs = self.carc, self.group_code, list(self.rarcs)
        else:
            if self.group_code:
                out.group_code = self.group_code
            if self.rarcs:
                out.rarcs = list(self.rarcs)
        if self.procedure_codes:
            out.procedure_codes = list(self.procedure_codes)
        if self.service_date:
            out.service_date = self.service_date
        return out


def _parse_date(s: str) -> dt.date | None:
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def parse_query(text: str) -> QueryContext:
    ctx = QueryContext()
    masked = text

    for pat, value, _ in _plan_patterns():
        m = pat.search(masked)
        if m:
            ctx.plan_type = value
            masked = masked[: m.start()] + " " * (m.end() - m.start()) + masked[m.end():]
            break

    found: list[tuple[str, str | None]] = []
    for pat, name, state, _ in _payer_patterns():
        m = pat.search(masked)
        if m and name not in [f[0] for f in found]:
            found.append((name, state))
            masked = masked[: m.start()] + " " * (m.end() - m.start()) + masked[m.end():]
    if len(found) > 1:
        found = [f for f in found if f[0] != "Medicare"] or found
    if found:
        ctx.payer, ctx.state = found[0]

    for name, code in _STATE_NAMES.items():
        if re.search(rf"\b{name}\b", masked, re.I):
            ctx.state = code
            break
    else:
        for tok in re.findall(r"\b[A-Z]{2}\b", masked):
            if tok in _STATES:
                ctx.state = tok
                break

    pairs = list(dict.fromkeys((g.upper(), c.upper()) for g, c in _GROUP_CARC.findall(text)))
    if pairs:
        ctx.group_code, ctx.carc = pairs[0]
    else:
        bare = _BARE_CARC.findall(text)
        if bare:
            ctx.carc = bare[0].upper()
    ctx.rarcs = [r.upper() for r in dict.fromkeys(_RARC.findall(text)) if r.upper() != ctx.carc]
    ctx.procedure_codes = list(dict.fromkeys(_PROC.findall(text)))
    m = _DOS.search(text)
    if m:
        ctx.service_date = _parse_date(m.group(1))
    return ctx
