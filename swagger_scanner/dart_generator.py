"""Generate Dart models, enums, and typedefs from parsed OpenAPI schemas."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from .parser import Schema, SchemaProperty

DEFAULT_DATA_ONLY_EXCLUDE_PATTERNS = (
    r"^ApiError$",
    r"^ApiErrorDetail$",
    r"^ApiMeta$",
    r"^ApiResponse_",
    r"^NoData$",
)

DART_KEYWORDS = {
    "abstract",
    "as",
    "assert",
    "async",
    "await",
    "base",
    "break",
    "case",
    "catch",
    "class",
    "const",
    "continue",
    "covariant",
    "default",
    "deferred",
    "do",
    "dynamic",
    "else",
    "enum",
    "export",
    "extends",
    "extension",
    "external",
    "factory",
    "false",
    "final",
    "finally",
    "for",
    "Function",
    "get",
    "hide",
    "if",
    "implements",
    "import",
    "in",
    "interface",
    "is",
    "late",
    "library",
    "mixin",
    "new",
    "null",
    "of",
    "on",
    "operator",
    "part",
    "required",
    "rethrow",
    "return",
    "sealed",
    "set",
    "show",
    "static",
    "super",
    "switch",
    "sync",
    "this",
    "throw",
    "true",
    "try",
    "typedef",
    "var",
    "void",
    "when",
    "while",
    "with",
    "yield",
}


def sanitize_dart_class_name(name: str) -> str:
    """Sanitize schema name for Dart class/enum/typedef identifier."""
    if not name:
        return "Model"

    # Replace hyphens/spaces with underscores
    sanitized = name.replace("-", "_").replace(" ", "_")

    # If already a valid PascalCase or identifier
    if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", sanitized):
        # Ensure it doesn't collide with keywords
        if sanitized in DART_KEYWORDS:
            return f"Model{sanitized.capitalize()}"
        return sanitized

    # Otherwise strip invalid characters and make PascalCase
    cleaned = re.sub(r"[^a-zA-Z0-9_]", " ", sanitized).strip()
    parts = cleaned.split()
    if not parts:
        return "Model"

    result = "".join(p.capitalize() for p in parts)
    if result[0].isdigit():
        result = f"Model{result}"

    if result in DART_KEYWORDS:
        result = f"Model{result}"

    return result


def sanitize_dart_identifier(name: str) -> str:
    """Sanitize property name for Dart field identifier (converting to camelCase)."""
    if not name:
        return "$value"

    cleaned = re.sub(r"[^a-zA-Z0-9_ -]", " ", name).strip()
    parts = re.split(r"[_ -]+", cleaned)
    parts = [p for p in parts if p]
    if not parts:
        return "$value"

    first = parts[0]
    if first.isupper() and len(first) > 1:
        first = first.lower()
    else:
        first = first[0].lower() + first[1:] if len(first) > 1 else first.lower()

    rest = "".join(p.capitalize() for p in parts[1:])
    name = first + rest

    # If it starts with a digit, prefix with $
    if name and name[0].isdigit():
        name = f"${name}"

    # If it is a Dart reserved keyword, prefix with $
    if name in DART_KEYWORDS:
        name = f"${name}"

    return name


def sanitize_enum_member_name(value: Any, index: int = 0) -> str:
    """Convert enum value into a valid Dart enum identifier."""
    val_str = str(value)
    if not val_str:
        return f"empty{index if index > 0 else ''}"

    # Replace non-alphanumeric with spaces, then camelCase
    cleaned = re.sub(r"[^a-zA-Z0-9_]", " ", val_str).strip()
    if not cleaned:
        return f"val{index}"

    parts = cleaned.split()
    if len(parts) == 1:
        name = parts[0]
        if "_" in name:
            subparts = [p for p in name.split("_") if p]
            if subparts:
                name = subparts[0].lower() + "".join(p.capitalize() for p in subparts[1:])
            else:
                name = f"val{index}"
        elif name.isupper() and len(name) > 1:
            name = name.lower()
        else:
            name = name[0].lower() + name[1:] if len(name) > 1 else name.lower()
    else:
        name = parts[0].lower() + "".join(p.capitalize() for p in parts[1:])

    if name and name[0].isdigit():
        name = f"val{name}"

    if name in DART_KEYWORDS:
        name = f"${name}"

    return name


def normalize_comment(value: str) -> str:
    """Collapse multiline OpenAPI descriptions into a clean string."""
    return " ".join(value.split())


def generate_property_doc(prop: SchemaProperty) -> list[str]:
    """Generate Dart doc comment lines for a property."""
    parts = []
    if prop.description:
        parts.append(normalize_comment(prop.description))
    if prop.constraints:
        parts.append(f"({', '.join(normalize_comment(c) for c in prop.constraints)})")

    if not parts:
        return []

    comment_text = " ".join(parts)
    return [f"  /// {comment_text}"]


def is_enum_schema(schema: Schema) -> bool:
    """Return True if schema represents an Enum."""
    if schema.raw_schema and isinstance(schema.raw_schema, dict) and "enum" in schema.raw_schema:
        return True
    return bool(
        schema.type_str and re.match(r'^\s*("[^"]*"\s*\|\s*)+"[^"]*"\s*$', schema.type_str)
    )


def get_enum_values(schema: Schema) -> list[Any]:
    """Extract list of enum values from schema."""
    if schema.raw_schema and isinstance(schema.raw_schema, dict) and "enum" in schema.raw_schema:
        return schema.raw_schema["enum"]
    if schema.type_str:
        return [v.strip().strip('"') for v in schema.type_str.split("|")]
    return []


def is_alias_schema(schema: Schema) -> bool:
    """Return True if schema is a type alias (typedef) instead of a class."""
    if is_enum_schema(schema):
        return False
    if schema.type_str is not None and not schema.properties:
        return True
    return bool(
        schema.raw_schema
        and isinstance(schema.raw_schema, dict)
        and schema.raw_schema.get("type") == "object"
        and not schema.raw_schema.get("properties")
        and schema.raw_schema.get("additionalProperties") is not None
        and schema.raw_schema.get("additionalProperties") is not False
    )


def ts_type_to_dart_type(ts_type: str) -> str:
    """Convert TypeScript type string to Dart type string."""
    cleaned = ts_type.strip()

    # Nullable union in TS: T | null
    is_nullable = False
    if " | null" in cleaned or "null | " in cleaned:
        is_nullable = True
        cleaned = re.sub(r"\s*\|\s*null\b", "", cleaned)
        cleaned = re.sub(r"\bnull\s*\|\s*", "", cleaned).strip()

    # Record / Map types
    if cleaned.startswith(("Record<string,", "Record<string ,")):
        inner = cleaned[cleaned.index(",") + 1 : -1].strip()
        dart_inner = ts_type_to_dart_type(inner)
        res = f"Map<String, {dart_inner}>"
        return f"{res}?" if is_nullable else res

    if cleaned == "object" or cleaned.startswith("{"):
        return "Map<String, dynamic>?" if is_nullable else "Map<String, dynamic>"

    # Arrays
    if cleaned.endswith("[]"):
        item_ts = cleaned[:-2].strip()
        item_dart = ts_type_to_dart_type(item_ts)
        res = f"List<{item_dart}>"
        return f"{res}?" if is_nullable else res

    # Primitive mappings
    if cleaned in ("string", "String"):
        res = "String"
    elif cleaned in ("number", "double"):
        res = "double"
    elif cleaned in ("integer", "int"):
        res = "int"
    elif cleaned in ("boolean", "bool"):
        res = "bool"
    elif cleaned in ("any", "unknown", "never", "dynamic"):
        res = "dynamic"
    else:
        # Custom class / schema name
        res = sanitize_dart_class_name(cleaned)

    return f"{res}?" if is_nullable and res != "dynamic" else res


def openapi_type_to_dart_type(
    prop_schema: dict | None,
    ts_fallback: str = "",
    prefix: str = "",
) -> str:
    """Resolve Dart type from raw OpenAPI property schema with TS fallback."""
    if not prop_schema or not isinstance(prop_schema, dict):
        if ts_fallback:
            return ts_type_to_dart_type(ts_fallback)
        return "dynamic"

    if "$ref" in prop_schema:
        ref_name = prop_schema["$ref"].split("/")[-1]
        return f"{prefix}{sanitize_dart_class_name(ref_name)}"

    if "allOf" in prop_schema:
        for sub in prop_schema["allOf"]:
            if isinstance(sub, dict) and "$ref" in sub:
                ref_name = sub["$ref"].split("/")[-1]
                return f"{prefix}{sanitize_dart_class_name(ref_name)}"
        return "Map<String, dynamic>"

    if "oneOf" in prop_schema or "anyOf" in prop_schema:
        variants = prop_schema.get("oneOf") or prop_schema.get("anyOf", [])
        non_null = [
            v for v in variants if isinstance(v, dict) and v.get("type") != "null"
        ]
        if len(non_null) == 1:
            return openapi_type_to_dart_type(non_null[0], prefix=prefix)
        return "dynamic"

    schema_type = prop_schema.get("type")
    if isinstance(schema_type, list):
        non_null_types = [t for t in schema_type if t != "null"]
        schema_type = non_null_types[0] if non_null_types else "dynamic"

    if "enum" in prop_schema:
        enum_values = prop_schema["enum"]
        if all(isinstance(v, int) and not isinstance(v, bool) for v in enum_values):
            return "int"
        return "String"

    if schema_type == "string":
        return "String"
    elif schema_type == "integer":
        return "int"
    elif schema_type == "number":
        return "double"
    elif schema_type == "boolean":
        return "bool"
    elif schema_type == "array":
        items = prop_schema.get("items", {})
        item_type = openapi_type_to_dart_type(items, prefix=prefix)
        return f"List<{item_type}>"
    elif schema_type == "object":
        additional = prop_schema.get("additionalProperties")
        if additional is not None and additional is not False:
            val_type = (
                openapi_type_to_dart_type(additional, prefix=prefix)
                if isinstance(additional, dict)
                else "dynamic"
            )
            return f"Map<String, {val_type}>"
        return "Map<String, dynamic>"

    if ts_fallback:
        return ts_type_to_dart_type(ts_fallback)

    return "dynamic"


def get_property_dart_type_info(
    prop: SchemaProperty,
    all_schemas: dict[str, Schema] | None = None,
    prefix: str = "",
) -> tuple[str, str, bool, str]:
    """Analyze property and return (dart_type, base_type, is_nullable, kind).

    kind can be: 'primitive', 'model', 'enum', 'map', 'list_primitive',
                 'list_model', 'list_enum', 'list_map', 'dynamic'.
    """
    base_type = openapi_type_to_dart_type(
        prop.raw_schema,
        ts_fallback=prop.type_str,
        prefix=prefix,
    )
    # Strip any trailing '?' from base_type
    base_type = base_type.rstrip("?")

    is_nullable = not prop.required
    if prop.raw_schema and isinstance(prop.raw_schema, dict):
        if prop.raw_schema.get("nullable", False):
            is_nullable = True
        schema_type = prop.raw_schema.get("type")
        if isinstance(schema_type, list) and "null" in schema_type:
            is_nullable = True
    elif "null" in prop.type_str:
        is_nullable = True

    if base_type == "dynamic":
        dart_type = "dynamic"
    else:
        dart_type = f"{base_type}?" if is_nullable else base_type

    # Determine kind
    kind = "primitive"
    if base_type in ("String", "int", "double", "num", "bool"):
        kind = "primitive"
    elif base_type == "dynamic":
        kind = "dynamic"
    elif base_type.startswith("Map<"):
        kind = "map"
    elif base_type.startswith("List<"):
        inner = base_type[5:-1].strip()
        if inner in ("String", "int", "double", "num", "bool") or inner == "dynamic":
            kind = "list_primitive"
        elif inner.startswith("Map<"):
            kind = "list_map"
        elif all_schemas and inner in all_schemas:
            inner_schema = all_schemas[inner]
            if is_enum_schema(inner_schema):
                kind = "list_enum"
            else:
                kind = "list_model"
        else:
            kind = "list_model"
    elif all_schemas and base_type in all_schemas:
        schema = all_schemas[base_type]
        if is_enum_schema(schema):
            kind = "enum"
        elif is_alias_schema(schema):
            kind = "map" if "Map<" in (schema.type_str or "") else "primitive"
        else:
            kind = "model"
    else:
        # Default assumption: if it starts with uppercase, treat as model
        if base_type and base_type[0].isupper() and base_type not in ("String", "List", "Map"):
            kind = "model"
        else:
            kind = "primitive"

    return dart_type, base_type, is_nullable, kind


def generate_from_json_expression(
    json_key: str,
    base_type: str,
    is_nullable: bool,
    kind: str,
) -> str:
    """Generate the expression for deserializing a field in fromJson."""
    key_access = f"json['{json_key}']"

    if kind == "primitive":
        if base_type == "String":
            return f"{key_access} as String?" if is_nullable else f"{key_access} as String"
        elif base_type == "int":
            return (
                f"({key_access} as num?)?.toInt()"
                if is_nullable
                else f"({key_access} as num).toInt()"
            )
        elif base_type == "double":
            return (
                f"({key_access} as num?)?.toDouble()"
                if is_nullable
                else f"({key_access} as num).toDouble()"
            )
        elif base_type == "num":
            return f"{key_access} as num?" if is_nullable else f"{key_access} as num"
        elif base_type == "bool":
            return f"{key_access} as bool?" if is_nullable else f"{key_access} as bool"
        return f"{key_access} as {base_type}?" if is_nullable else f"{key_access} as {base_type}"

    elif kind == "dynamic":
        return key_access

    elif kind == "map":
        if is_nullable:
            return (
                f"{key_access} != null ? Map<String, dynamic>.from({key_access} as Map) : null"
            )
        return f"Map<String, dynamic>.from({key_access} as Map)"

    elif kind == "model":
        if is_nullable:
            return (
                f"{key_access} != null "
                f"? {base_type}.fromJson({key_access} as Map<String, dynamic>) "
                f": null"
            )
        return f"{base_type}.fromJson({key_access} as Map<String, dynamic>)"

    elif kind == "enum":
        if is_nullable:
            return f"{base_type}.fromJson({key_access})"
        return f"{base_type}.fromJson({key_access})!"

    elif kind == "list_primitive":
        inner = base_type[5:-1].strip()
        if inner == "int":
            map_fn = "(e as num).toInt()"
        elif inner == "double":
            map_fn = "(e as num).toDouble()"
        elif inner == "String":
            map_fn = "e as String"
        elif inner == "bool":
            map_fn = "e as bool"
        else:
            map_fn = None

        if map_fn:
            if is_nullable:
                return f"({key_access} as List<dynamic>?)?.map((e) => {map_fn}).toList()"
            return f"({key_access} as List<dynamic>).map((e) => {map_fn}).toList()"
        else:
            if is_nullable:
                return f"({key_access} as List<dynamic>?)?.toList()"
            return f"({key_access} as List<dynamic>).toList()"

    elif kind == "list_model":
        inner = base_type[5:-1].strip()
        if is_nullable:
            return (
                f"({key_access} as List<dynamic>?)?"
                f".map((e) => {inner}.fromJson(e as Map<String, dynamic>)).toList()"
            )
        return (
            f"({key_access} as List<dynamic>)"
            f".map((e) => {inner}.fromJson(e as Map<String, dynamic>)).toList()"
        )

    elif kind == "list_enum":
        inner = base_type[5:-1].strip()
        if is_nullable:
            return (
                f"({key_access} as List<dynamic>?)?"
                f".map((e) => {inner}.fromJson(e)).whereType<{inner}>().toList()"
            )
        return (
            f"({key_access} as List<dynamic>)"
            f".map((e) => {inner}.fromJson(e)).whereType<{inner}>().toList()"
        )

    elif kind == "list_map":
        if is_nullable:
            return (
                f"({key_access} as List<dynamic>?)?"
                f".map((e) => Map<String, dynamic>.from(e as Map)).toList()"
            )
        return (
            f"({key_access} as List<dynamic>)"
            f".map((e) => Map<String, dynamic>.from(e as Map)).toList()"
        )

    return f"{key_access} as {base_type}?" if is_nullable else f"{key_access} as {base_type}"


def generate_to_json_entry(
    json_key: str,
    dart_name: str,
    is_nullable: bool,
    kind: str,
) -> str:
    """Generate a single key-value entry for toJson map."""
    if not is_nullable:
        if kind in ("model", "enum"):
            return f"'{json_key}': {dart_name}.toJson(),"
        elif kind in ("list_model", "list_enum"):
            return f"'{json_key}': {dart_name}.map((e) => e.toJson()).toList(),"
        else:
            return f"'{json_key}': {dart_name},"
    else:
        if kind in ("model", "enum"):
            return f"if ({dart_name} != null) '{json_key}': {dart_name}!.toJson(),"
        elif kind in ("list_model", "list_enum"):
            return (
                f"if ({dart_name} != null) '{json_key}': "
                f"{dart_name}!.map((e) => e.toJson()).toList(),"
            )
        else:
            return f"if ({dart_name} != null) '{json_key}': {dart_name},"


def generate_dart_enum(schema: Schema, prefix: str = "") -> str:
    """Generate Dart enum definition with serialization methods."""
    class_name = f"{prefix}{sanitize_dart_class_name(schema.name)}"
    values = get_enum_values(schema)

    lines = [f"enum {class_name} {{"]

    member_lines = []
    used_names = set()
    for i, val in enumerate(values):
        member_name = sanitize_enum_member_name(val, i)
        if member_name in used_names:
            member_name = f"{member_name}_{i}"
        used_names.add(member_name)

        val_escaped = str(val).replace("\\", "\\\\").replace("'", "\\'")
        member_lines.append(f"  {member_name}('{val_escaped}')")

    lines.append(",\n".join(member_lines) + ";")
    lines.append("")
    lines.append("  final String value;")
    lines.append(f"  const {class_name}(this.value);")
    lines.append("")
    lines.append(f"  static {class_name}? fromJson(dynamic json) {{")
    lines.append("    if (json == null) return null;")
    lines.append("    final str = json.toString();")
    lines.append(f"    for (final val in {class_name}.values) {{")
    lines.append("      if (val.value == str) return val;")
    lines.append("    }")
    lines.append("    return null;")
    lines.append("  }")
    lines.append("")
    lines.append("  String toJson() => value;")
    lines.append("")
    lines.append("  @override")
    lines.append("  String toString() => value;")
    lines.append("}")

    return "\n".join(lines)


def generate_dart_typedef(schema: Schema, prefix: str = "") -> str:
    """Generate Dart typedef for alias schemas."""
    class_name = f"{prefix}{sanitize_dart_class_name(schema.name)}"

    # Convert type_str / raw_schema to Dart type
    dart_type = openapi_type_to_dart_type(
        schema.raw_schema,
        ts_fallback=schema.type_str or "",
        prefix=prefix,
    )
    return f"typedef {class_name} = {dart_type};"


def generate_dart_class(
    schema: Schema,
    prefix: str = "",
    all_schemas: dict[str, Schema] | None = None,
) -> str:
    """Generate Dart class from schema."""
    if is_enum_schema(schema):
        return generate_dart_enum(schema, prefix)

    if is_alias_schema(schema):
        return generate_dart_typedef(schema, prefix)

    class_name = f"{prefix}{sanitize_dart_class_name(schema.name)}"

    if not schema.properties:
        # Empty class
        return (
            f"class {class_name} {{\n"
            f"  const {class_name}();\n\n"
            f"  factory {class_name}.fromJson(Map<String, dynamic> json) => const {class_name}();\n\n"
            f"  Map<String, dynamic> toJson() => {{}};\n"
            f"}}"
        )

    field_lines = []
    ctor_params = []
    from_json_lines = []
    to_json_lines = []
    copy_with_params = []
    copy_with_args = []

    for prop in schema.properties:
        json_key = prop.name
        dart_name = sanitize_dart_identifier(prop.name)

        dart_type, base_type, is_nullable, kind = get_property_dart_type_info(
            prop, all_schemas=all_schemas, prefix=prefix
        )

        # Doc comments
        doc = generate_property_doc(prop)
        if doc:
            field_lines.extend(doc)
        field_lines.append(f"  final {dart_type} {dart_name};")

        # Constructor param
        if is_nullable:
            ctor_params.append(f"    this.{dart_name},")
        else:
            ctor_params.append(f"    required this.{dart_name},")

        # fromJson line
        from_json_expr = generate_from_json_expression(
            json_key, base_type, is_nullable, kind
        )
        from_json_lines.append(f"      {dart_name}: {from_json_expr},")

        # toJson line
        to_json_entry = generate_to_json_entry(json_key, dart_name, is_nullable, kind)
        to_json_lines.append(f"      {to_json_entry}")

        # copyWith param & arg
        cp_type = "dynamic" if base_type == "dynamic" else f"{base_type}?"
        copy_with_params.append(f"    {cp_type} {dart_name},")
        copy_with_args.append(f"      {dart_name}: {dart_name} ?? this.{dart_name},")

    lines = [f"class {class_name} {{"]
    lines.extend(field_lines)
    lines.append("")

    # Constructor
    lines.append(f"  const {class_name}({{")
    lines.extend(ctor_params)
    lines.append("  });")
    lines.append("")

    # fromJson
    lines.append(f"  factory {class_name}.fromJson(Map<String, dynamic> json) {{")
    lines.append(f"    return {class_name}(")
    lines.extend(from_json_lines)
    lines.append("    );")
    lines.append("  }")
    lines.append("")

    # toJson
    lines.append("  Map<String, dynamic> toJson() {")
    lines.append("    return {")
    lines.extend(to_json_lines)
    lines.append("    };")
    lines.append("  }")
    lines.append("")

    # copyWith
    lines.append(f"  {class_name} copyWith({{")
    lines.extend(copy_with_params)
    lines.append("  }) {")
    lines.append(f"    return {class_name}(")
    lines.extend(copy_with_args)
    lines.append("    );")
    lines.append("  }")

    lines.append("}")

    return "\n".join(lines)


def generate_all_dart_classes(
    schemas: dict[str, Schema],
    prefix: str = "",
    all_schemas: dict[str, Schema] | None = None,
) -> str:
    """Generate Dart classes and enums for all provided schemas."""
    classes = []
    effective_all = all_schemas if all_schemas is not None else schemas

    for schema in schemas.values():
        classes.append(
            generate_dart_class(schema, prefix=prefix, all_schemas=effective_all)
        )

    return "\n\n".join(classes)


def generate_dart_file(
    schemas: dict[str, Schema],
    prefix: str = "",
    header: str | None = None,
    data_only: bool = False,
    all_schemas: dict[str, Schema] | None = None,
) -> str:
    """Generate a complete Dart module file from schemas."""
    sections = []

    if header:
        sections.append(header.strip())

    body_schemas = filter_data_only_schemas(schemas) if data_only else schemas
    body = generate_all_dart_classes(
        dict(sorted(body_schemas.items())),
        prefix=prefix,
        all_schemas=all_schemas,
    )
    if body:
        sections.append(body)

    return "\n\n".join(sections).rstrip() + "\n"


def is_data_only_excluded_schema_name(name: str) -> bool:
    """Return true for common envelope/error schemas omitted from data-only files."""
    return any(
        re.search(pattern, name) for pattern in DEFAULT_DATA_ONLY_EXCLUDE_PATTERNS
    )


def filter_data_only_schemas(schemas: dict[str, Schema]) -> dict[str, Schema]:
    """Remove response envelopes and shared API metadata/error schemas."""
    return {
        name: schema
        for name, schema in schemas.items()
        if not is_data_only_excluded_schema_name(name)
    }


def singularize_stem(stem: str) -> str:
    """Singularize common English plural filename stems."""
    if stem == "classes" or stem.endswith(("-classes", "_classes", "sses")):
        return stem
    if stem.endswith("ies") and len(stem) > 3:
        return f"{stem[:-3]}y"
    if stem.endswith("s") and not stem.endswith("ss") and len(stem) > 1:
        return stem[:-1]
    return stem


def dart_filename_for_tag(tag: str, filename_style: str = "tag") -> str:
    """Convert an OpenAPI tag into a Dart filename."""
    from .md_generator import tag_to_filename

    stem = tag_to_filename(tag)
    if filename_style == "singular":
        stem = singularize_stem(stem)
    stem = stem.replace("-", "_").replace(" ", "_")
    return f"{stem}.dart"


def generate_per_tag_dart(
    endpoints,
    schemas: dict[str, Schema],
    prefix: str = "",
    filename_style: str = "tag",
    header: str | None = None,
    data_only: bool = False,
) -> dict[str, str]:
    """Generate Dart modules per OpenAPI tag."""
    from .md_generator import get_related_schemas

    tags = defaultdict(list)
    for ep in endpoints:
        for tag in ep.tags:
            tags[tag].append(ep)

    result = {}
    for tag in sorted(tags.keys()):
        related_schemas = get_related_schemas(endpoints, tag, schemas)
        if not related_schemas:
            continue
        filename = dart_filename_for_tag(tag, filename_style)
        result[filename] = generate_dart_file(
            related_schemas,
            prefix=prefix,
            header=header,
            data_only=data_only,
            all_schemas=schemas,
        )

    return result
