"""Generate Markdown documentation from parsed OpenAPI."""

from __future__ import annotations

import re
from collections import defaultdict

from .parser import Endpoint, Schema
from .ts_generator import generate_interface


def generate_endpoints_table(endpoints: list[Endpoint], tag: str) -> str:
    """Generate Markdown table for endpoints.

    Args:
        endpoints: List of Endpoint objects
        tag: Tag to filter endpoints

    Returns:
        Markdown table string
    """
    tag_endpoints = [e for e in endpoints if tag in e.tags]

    if not tag_endpoints:
        return ""

    # Sort by path, then by method for consistent ordering
    tag_endpoints.sort(key=lambda e: (e.path, e.method))

    lines = [
        "| Method | Endpoint | Description | Parameters | Request Body | Response |",
        "|--------|----------|-------------|------------|--------------|----------|",
    ]

    for ep in tag_endpoints:
        params = f"`{ep.parameters}`" if ep.parameters else "-"
        request = f"`{ep.request_body}`" if ep.request_body else "-"
        response = f"`{ep.response}`" if ep.response else "-"
        summary = ep.summary.replace("|", "\\|").replace("\n", " ") if ep.summary else "-"

        lines.append(
            f"| {ep.method} | `{ep.path}` | {summary} | {params} | {request} | {response} |"
        )

    return "\n".join(lines)


def format_tag_name(tag: str) -> str:
    """Format tag name for display.

    Args:
        tag: Raw tag string

    Returns:
        Formatted tag name
    """
    return tag.replace("-", " ").replace("_", " ").title()


def tag_to_filename(tag: str) -> str:
    """Convert tag to filename.

    Args:
        tag: Raw tag string

    Returns:
        Filename-safe string
    """
    return tag.lower().replace(" ", "-").replace("_", "-")


def tag_part_forms(part: str) -> set[str]:
    """Build acceptable word forms for one tag name part."""
    part = part.lower()
    forms = {part}
    if part == "classes":
        forms.add("class")
    elif part.endswith("ies") and len(part) > 4:
        forms.add(f"{part[:-3]}y")
    elif part.endswith("s") and not part.endswith("ss") and len(part) > 4:
        forms.add(part[:-1])
    return forms


def tag_required_match_terms(tag: str) -> list[set[str]]:
    """Return per-part word forms; every part must match for a tag hit.

    Multi-word tags like ``Student Auth`` require *all* parts (``student`` and
    ``auth``), which avoids false links from generic words alone.
    """
    parts = [
        part
        for part in re.split(r"[^A-Za-z0-9]+", tag)
        if len(part) >= 4
    ]
    return [tag_part_forms(part) for part in parts]


def collect_endpoint_match_text(tag: str, endpoints: list[Endpoint]) -> str:
    """Collect endpoint-only text used for cross-tag name matching.

    Schema property descriptions are intentionally excluded: shared schemas such
    as ``ApiError`` mention many domains and previously dirtied every module's
    related-file list whenever any domain error code changed.
    """
    parts = []
    for ep in endpoints:
        if tag not in ep.tags:
            continue
        parts.extend(
            [
                ep.path,
                ep.summary,
                ep.operation_id,
                ep.parameters or "",
                ep.request_body or "",
                ep.response or "",
            ]
        )
    return " ".join(part for part in parts if part).lower()


def endpoint_mentions_tag(context: str, candidate: str) -> bool:
    """True when endpoint text contains every distinctive part of ``candidate``."""
    required = tag_required_match_terms(candidate)
    if not required:
        return False
    return all(
        any(re.search(rf"\b{re.escape(form)}\b", context) for form in forms)
        for forms in required
    )


def schema_name_tokens(schema_name: str) -> set[str]:
    """Split a schema identifier into lowercase PascalCase / snake_case tokens."""
    tokens: set[str] = set()
    for part in re.split(r"[^A-Za-z0-9]+", schema_name):
        if not part:
            continue
        pieces = re.findall(
            r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+",
            part,
        )
        tokens.update(piece.lower() for piece in pieces if piece)
    return tokens


def schema_owned_by_tag(schema_name: str, tag: str) -> bool:
    """True when a schema name appears owned by ``tag`` (e.g. StudentResponse).

    Matching is token-based so short stems like ``quest`` do not falsely match
    inside words such as ``Request``.
    """
    required = tag_required_match_terms(tag)
    if not required:
        return False
    tokens = schema_name_tokens(schema_name)
    return all(any(form in tokens for form in forms) for forms in required)


def unwrap_response_schema_name(name: str) -> set[str]:
    """Expand response envelope names to their inner payload type names."""
    names = {name}
    for prefix in ("ApiResponse_Vec_", "ApiResponse_"):
        if name.startswith(prefix):
            inner = name[len(prefix) :]
            if inner:
                names.add(inner)
    return names


def tag_endpoint_schema_refs(
    tag: str, endpoints: list[Endpoint], all_schema_names: set[str]
) -> set[str]:
    """Schema names referenced by a tag's endpoints, excluding shared wrappers."""
    from .ts_generator import is_data_only_excluded_schema_name

    refs: set[str] = set()
    for ep in endpoints:
        if tag not in ep.tags:
            continue
        for field in (ep.parameters, ep.request_body, ep.response):
            for name in extract_schema_names(field, all_schema_names):
                refs.update(unwrap_response_schema_name(name))
    return {name for name in refs if not is_data_only_excluded_schema_name(name)}


def find_related_tags(
    tag: str,
    endpoints: list[Endpoint],
    all_schema_names: set[str],
    all_tags: list[str],
) -> list[str]:
    """Find tags related via endpoint mentions or owned schema references.

    Relatedness is structural and local to this tag's endpoints so adding or
    changing an unrelated module does not rewrite every Markdown file.
    """
    my_refs = tag_endpoint_schema_refs(tag, endpoints, all_schema_names)
    my_text = collect_endpoint_match_text(tag, endpoints)
    related = []

    for candidate in sorted(all_tags):
        if candidate == tag:
            continue

        owns_referenced_schema = any(
            schema_owned_by_tag(name, candidate) for name in my_refs
        )
        if owns_referenced_schema or endpoint_mentions_tag(my_text, candidate):
            related.append(candidate)

    return related


def generate_ai_context_block(
    tag: str,
    endpoints: list[Endpoint],
    all_schema_names: set[str],
    all_tags: list[str],
) -> str:
    """Generate a short context note for AI-assisted coding."""
    lines = [
        "## AI Coding Context",
        "",
        (
            f"This file only documents the `{format_tag_name(tag)}` API module. "
            "For the full API map and other available modules, start from "
            "[index.md](./index.md)."
        ),
        "",
    ]

    related_tags = find_related_tags(tag, endpoints, all_schema_names, all_tags)
    if related_tags:
        links = [
            f"[{format_tag_name(related)}](./{tag_to_filename(related)}.md)"
            for related in related_tags
        ]
        lines.extend([
            f"Potential related API files: {', '.join(links)}.",
            "",
        ])

    return "\n".join(lines)


_TS_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def extract_schema_names(
    type_str: str | None, candidate_names: set[str]
) -> set[str]:
    """Extract referenced schema names from a TypeScript type string.

    Args:
        type_str: TypeScript type string
        candidate_names: Schema names to search for

    Returns:
        Set of matching schema names
    """
    if not type_str:
        return set()

    # Tokenize once and intersect with candidates. Scanning every candidate name
    # with a regex was O(candidates × type_str) and made large OpenAPI syncs
    # take minutes (hundreds of candidates × thousands of property type strings).
    tokens = set(_TS_IDENTIFIER_RE.findall(type_str))
    return tokens & candidate_names


def get_nested_schema_names(schema: Schema, candidate_names: set[str]) -> set[str]:
    """Extract all schema names referenced in a schema's properties.

    Args:
        schema: Schema object to analyze

    Returns:
        Set of referenced schema names
    """
    names = extract_schema_names(schema.type_str, candidate_names)
    for prop in schema.properties:
        names.update(extract_schema_names(prop.type_str, candidate_names))
    return names


def get_related_schemas(
    endpoints: list[Endpoint], tag: str, all_schemas: dict[str, Schema]
) -> dict[str, Schema]:
    """Get schemas related to endpoints in a tag (including nested references).

    Args:
        endpoints: All endpoints
        tag: Tag to filter
        all_schemas: All available schemas

    Returns:
        Dictionary of related schemas
    """
    tag_endpoints = [e for e in endpoints if tag in e.tags]
    candidate_names = set(all_schemas.keys())

    # Initial schema names from endpoints
    to_process = set()
    for ep in tag_endpoints:
        to_process.update(extract_schema_names(ep.parameters, candidate_names))
        to_process.update(extract_schema_names(ep.request_body, candidate_names))
        to_process.update(extract_schema_names(ep.response, candidate_names))

    # Recursively find all nested schemas
    processed = set()
    related = {}

    while to_process:
        # Process in sorted order for deterministic output
        name = min(to_process)
        to_process.remove(name)
        if name in processed:
            continue
        processed.add(name)

        if name in all_schemas:
            schema = all_schemas[name]
            related[name] = schema
            # Add nested schema references to process queue
            nested = get_nested_schema_names(schema, candidate_names)
            to_process.update(nested - processed)

    return related


def generate_tag_markdown(
    tag: str,
    endpoints: list[Endpoint],
    schemas: dict[str, Schema],
    all_tags: list[str],
    prefix: str = "",
    all_schema_names: set[str] | None = None,
) -> str:
    """Generate Markdown for a single tag.

    Args:
        tag: Tag name
        endpoints: All endpoints
        schemas: Related schemas for this tag
        all_tags: All tag names in the OpenAPI spec
        prefix: Prefix for TypeScript interfaces
        all_schema_names: All schema names in the OpenAPI spec (for related-tag detection)

    Returns:
        Markdown content for this tag
    """
    formatted_tag = format_tag_name(tag)
    schema_names = all_schema_names if all_schema_names is not None else set(schemas)

    lines = [
        f"# {formatted_tag} API",
        "",
        generate_ai_context_block(tag, endpoints, schema_names, all_tags),
        "---",
        "",
        "## API Endpoints",
        "",
        generate_endpoints_table(endpoints, tag),
        "",
    ]

    if schemas:
        lines.extend([
            "---",
            "",
            "## TypeScript Interfaces",
            "",
            "```typescript",
        ])

        for schema_name in sorted(schemas.keys()):
            lines.append(generate_interface(schemas[schema_name], prefix))
            lines.append("")

        lines.append("```")

    return "\n".join(lines)


def generate_per_tag_markdown(
    openapi: dict,
    endpoints: list[Endpoint],
    schemas: dict[str, Schema],
    prefix: str = "",
) -> dict[str, str]:
    """Generate Markdown files per tag.

    Args:
        openapi: Original OpenAPI specification
        endpoints: List of parsed endpoints
        schemas: Dictionary of parsed schemas
        prefix: Prefix for TypeScript interfaces

    Returns:
        Dictionary mapping filename to markdown content
    """
    tags = defaultdict(list)
    for ep in endpoints:
        for tag in ep.tags:
            tags[tag].append(ep)

    result = {}

    all_schema_names = set(schemas)
    all_tags = sorted(tags.keys())

    for tag in all_tags:
        filename = f"{tag_to_filename(tag)}.md"
        related_schemas = get_related_schemas(endpoints, tag, schemas)
        content = generate_tag_markdown(
            tag,
            endpoints,
            related_schemas,
            all_tags,
            prefix,
            all_schema_names=all_schema_names,
        )
        result[filename] = content

    return result


def generate_index_markdown(
    openapi: dict,
    endpoints: list[Endpoint],
) -> str:
    """Generate index/README markdown.

    Args:
        openapi: Original OpenAPI specification
        endpoints: List of parsed endpoints

    Returns:
        Index markdown content
    """
    info = openapi.get("info", {})
    title = info.get("title", "API Documentation")
    description = info.get("description", "")
    version = info.get("version", "")

    tags = defaultdict(list)
    for ep in endpoints:
        for tag in ep.tags:
            tags[tag].append(ep)

    lines = [
        f"# {title}",
        "",
    ]

    if version:
        lines.append(f"**Version:** {version}")
        lines.append("")

    if description:
        lines.append(description)
        lines.append("")

    lines.extend([
        "## AI Coding Context",
        "",
        (
            "Use this index as the starting point when giving API docs to an AI coding "
            "assistant. Individual module files only document one API area, so include "
            "this file when a feature may need endpoints from another module."
        ),
        "",
        "---",
        "",
        "## API Documentation",
        "",
        "| Module | Endpoints | File |",
        "|--------|-----------|------|",
    ])

    for tag in sorted(tags.keys()):
        formatted_tag = format_tag_name(tag)
        filename = f"{tag_to_filename(tag)}.md"
        count = len(tags[tag])
        lines.append(f"| {formatted_tag} | {count} | [{filename}](./{filename}) |")

    lines.extend([
        "",
        "---",
        "",
        f"*Total: {len(endpoints)} endpoints across {len(tags)} modules*",
    ])

    return "\n".join(lines)
