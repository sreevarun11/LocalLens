import re
import logging
from typing import Any
from backend.app.schemas.base import EvidenceItem, EvidenceGap
from backend.app.evidence.personalization import VERIFY_ON_SITE_BANK

logger = logging.getLogger(__name__)

BANNED_PHRASES = [
    r"\bwinner\b",
    r"\bbest\b",
    r"\bsafe\b",
    r"\bideal\b",
    r"\bperfect\b",
    r"\brecommended\b",
    r"\bexcellent\b",
    r"\bdangerous\b",
    r"\bscore\b",
    r"\brating\b",
    r"\blivability\b",
    r"\bcrime-free\b"
]

class ClaimValidator:
    @staticmethod
    def validate_statement(
        statement: dict[str, Any],
        evidence_map: dict[str, EvidenceItem],
        gap_ids: set[str],
        allowed_names: set[str]
    ) -> tuple[bool, str | None]:
        if not isinstance(statement, dict):
            return False, "Malformed statement"
        text = statement.get("text", "")
        evidence_ids = statement.get("evidence_ids", [])
        kind = statement.get("kind", "observation")

        if not isinstance(text, str) or not text.strip() or kind not in ("observation", "interpretation", "gap"):
            return False, "Empty statement text"

        # 1. Banned Phrases Check (Section 2.3)
        for pattern in BANNED_PHRASES:
            if re.search(pattern, text, re.IGNORECASE):
                return False, f"Contains forbidden promotional or scoring token matching '{pattern}'"

        # 2. Evidence ID verification
        if not evidence_ids or not isinstance(evidence_ids, list):
            return False, "Statement lacks evidence_ids citation"

        for eid in evidence_ids:
            if not isinstance(eid, str) or (eid not in evidence_map and eid not in gap_ids):
                return False, f"References non-existent evidence_id '{eid}'"

        # 3. Numeric verification
        # Match exact measurements, including compact suffixes like 450m.
        # Survey radii are distance evidence only, never amenity counts.
        facts = [evidence_map[e] for e in evidence_ids if e in evidence_map]
        if kind == "gap" and not all(e in gap_ids for e in evidence_ids):
            return False, "Gap citation required"
        if kind != "gap" and not any(it.value is not None for it in facts):
            return False, "Observation requires a measured or listed fact"
        normalized = re.sub(r"\bPM(?:2\.5|10)\b", "particulate", text, flags=re.I)
        for match in re.finditer(r"(?<![\w.])[-+]?\d+(?:\.\d+)?", normalized):
            value = float(match.group())
            suffix = normalized[match.end():].lower()
            unit = re.match(r"[\s-]*(km|kilomet(?:re|er)s?|m|met(?:re|er)s?|minutes?|mins?|%|°c)(?![a-z])", suffix)
            token = unit[1] if unit else ""
            distance = token.startswith(("km", "kilo", "met")) or token == "m"
            if token.startswith("k"):
                value *= 1000
            matches = []
            for item in facts:
                measure = (item.unit or "").lower()
                if distance and re.search(r"(?:within|radius|survey|inside)\b", normalized[:match.start()], re.I):
                    matches.append(item.radius_m)
                try:
                    number = float(str(item.value).lstrip("≥ "))
                except ValueError:
                    continue
                if distance:
                    if measure in ("m", "meters", "metres", "km"):
                        matches.append(number * (1000 if measure == "km" else 1))
                elif token.startswith("min"):
                    if measure in ("min", "minutes"):
                        matches.append(number)
                elif token in ("%", "°c"):
                    if measure == token:
                        matches.append(number)
                elif measure not in ("m", "km", "meters", "metres"):
                    matches.append(number)
            if not any(n is not None and abs(n - value) < 1e-8 for n in matches):
                return False, "Invented number or unsupported unit"

        # 4. Proper noun check: Reject capitalized words that are not allowed locality/provider names
        words = re.findall(r"\b[A-Z][a-zA-Z]+\b", text)
        common_words = {
            "The", "This", "There", "LocalLens", "Data", "Available", "Limited",
            "Modeled", "Notice", "Nearest", "Air", "Quality", "Education", "Healthcare",
            "Transport", "Hospital", "School", "Schools", "Metro", "Copernicus",
            "OpenStreetMap", "Google", "Observation", "Interpretation", "Gap",
            "US", "AQI", "PM10", "PM2", "Police", "Fire", "District"
        }
        for w in words:
            if w in common_words or w in allowed_names:
                continue
            if w not in {"Found", "Water", "No", "Nearby", "Crime", "Building", "Locality", "Places", "Environment",
                          "Commute", "Safety", "Listings", "Mapped", "Daily", "Weather", "Open", "Groundwater"}:
                return False, "Unapproved proper noun"

        return True, None

    @classmethod
    def validate_response(
        cls,
        response_json: dict[str, Any],
        evidence_items: list[EvidenceItem],
        gaps: list[EvidenceGap],
        locality_names: list[str]
    ) -> tuple[dict[str, Any], bool]:
        if not isinstance(response_json, dict) or not isinstance(response_json.get("sections"), list):
            return {}, False
        headline = response_json.get("headline")
        allowed_headlines = {"Available Evidence Summary", "Evidence Summary", "Local evidence overview"}
        allowed_headlines.update(f"Evidence Summary for {loc}" for loc in locality_names)
        if not isinstance(headline, str) or headline not in allowed_headlines:
            return {}, False
        evidence_map = {it.id: it for it in evidence_items}
        gap_ids = {f"gap:{g.module}" for g in gaps}

        allowed_names = set()
        for loc in locality_names:
            for part in loc.replace(",", " ").split():
                if part.strip():
                    allowed_names.add(part.strip())

        sections = response_json.get("sections", [])
        validated_sections = []
        total_statements = 0
        failed_statements = 0

        for sec in sections:
            if not isinstance(sec, dict) or not isinstance(sec.get("statements"), list):
                return {}, False
            prio = sec.get("priority")
            if not isinstance(prio, str) or prio not in {it.module for it in evidence_items} | {"data_coverage_gaps"}:
                return {}, False
            valid_stmts = []
            for stmt in sec.get("statements", []):
                total_statements += 1
                is_valid, reason = cls.validate_statement(
                    stmt, evidence_map, gap_ids, allowed_names
                )
                if is_valid and all(
                    (eid in gap_ids and prio == "data_coverage_gaps") or
                    (eid in evidence_map and evidence_map[eid].module == prio)
                    for eid in stmt["evidence_ids"]
                ):
                    valid_stmts.append(stmt)
                else:
                    failed_statements += 1
                    logger.warning("Discarded unsupported model statement.")

            if valid_stmts:
                validated_sections.append({
                    "priority": prio,
                    "statements": valid_stmts
                })

        # Validate Verify-On-Site suggestion IDs
        valid_bank_ids = {q.id for q in VERIFY_ON_SITE_BANK}
        raw_vos = response_json.get("verify_on_site", [])
        valid_vos = []
        for v in raw_vos if isinstance(raw_vos, list) else []:
            if not isinstance(v, dict) or not isinstance(v.get("suggestion_id"), str):
                continue
            sid = v.get("suggestion_id")
            if sid in valid_bank_ids:
                valid_vos.append({"suggestion_id": sid})

        failure_rate = (failed_statements / total_statements) if total_statements > 0 else 0
        is_acceptable = failure_rate == 0 and len(validated_sections) > 0

        cleaned_json = {
            "headline": response_json.get("headline", "Available Evidence Summary"),
            "sections": validated_sections,
            "verify_on_site": valid_vos
        }

        return cleaned_json, is_acceptable
