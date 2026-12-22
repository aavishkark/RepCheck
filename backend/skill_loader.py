import hashlib
import re
from pathlib import Path
from typing import Any

from config import SKILL_PATH


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.DOTALL)
    if not match:
        return {}, text
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, match.group(2)


def _parse_rules(body: str) -> list[dict[str, Any]]:
    # Split on ### RULE_ID headings
    parts = re.split(r"^###\s+([A-Z0-9_-]+)\s*$", body, flags=re.MULTILINE)
    rules: list[dict[str, Any]] = []
    for i in range(1, len(parts), 2):
        rule_id = parts[i].strip()
        block = parts[i + 1]
        # Stop before next top-level ## heading if any
        block = re.split(r"^##\s+", block, flags=re.MULTILINE)[0]
        fields: dict[str, Any] = {"id": rule_id}
        current_key: str | None = None
        for raw_line in block.splitlines():
            m = re.match(r"^-\s+([a-z_]+):\s*(.*)$", raw_line)
            if m:
                current_key = m.group(1).strip()
                fields[current_key] = m.group(2).strip()
            elif current_key and raw_line.strip():
                fields[current_key] = f"{fields[current_key]} {raw_line.strip()}"

        active_raw = str(fields.get("active", "true")).lower()
        fields["active"] = active_raw in ("true", "yes", "1", "on")
        fields["required_evidence"] = [
            x.strip()
            for x in str(fields.get("required_evidence", "")).split(",")
            if x.strip()
        ]
        # Extract explicit page numbers cited (Ref p. X / Ref pp. X-Y) for validator
        source_str = str(fields.get("source", ""))
        valid_pages: set[int] = set()
        for p_start, p_end in re.findall(r"Ref\s+pp?\.\s*(\d+)(?:\s*-\s*(\d+))?", source_str):
            s = int(p_start)
            e = int(p_end) if p_end else s
            valid_pages.update(range(s, e + 1))
        fields["cited_pages"] = sorted(valid_pages)
        rules.append(fields)
    return rules


def load_skill(path: Path = SKILL_PATH) -> dict[str, Any]:
    """Load and parse the skill markdown fresh from disk on every call."""
    raw_text = path.read_text(encoding="utf-8")
    meta, body = _parse_frontmatter(raw_text)
    rules = _parse_rules(body)
    skill_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()[:10]
    all_pages: set[int] = set()
    for r in rules:
        all_pages.update(r.get("cited_pages", []))
    return {
        "path": str(path),
        "skill_hash": skill_hash,
        "meta": meta,
        "raw_markdown": raw_text,
        "rules": rules,
        "active_rules": [r for r in rules if r["active"]],
        "valid_cited_pages": sorted(all_pages),
    }


def save_skill(raw_markdown: str, path: Path = SKILL_PATH) -> dict[str, Any]:
    """Persist edits strictly to the single configured skill file."""
    if not raw_markdown.strip():
        raise ValueError("Skill markdown cannot be empty.")
    _, parsed_test_body = _parse_frontmatter(raw_markdown)
    test_rules = _parse_rules(parsed_test_body)
    if not test_rules:
        raise ValueError(
            "Skill file must contain at least one rule section (e.g. '### DEPTH-01')."
        )
    path.write_text(raw_markdown, encoding="utf-8")
    return load_skill(path)
