from swagger_scanner.parser import openapi_type_to_ts, parse_schemas
from swagger_scanner.ts_generator import generate_typescript_file


def test_additional_properties_empty_schema_generates_record_alias():
    openapi = {
        "components": {
            "schemas": {
                "DynamicPayload": {
                    "type": "object",
                    "additionalProperties": {},
                }
            }
        }
    }

    schemas = parse_schemas(openapi)

    assert schemas["DynamicPayload"].type_str == "Record<string, any>"
    assert (
        generate_typescript_file(schemas)
        == "export type DynamicPayload = Record<string, unknown>;\n"
    )


def test_additional_properties_true_generates_record_type():
    schema = {
        "type": "object",
        "additionalProperties": True,
    }

    assert openapi_type_to_ts(schema, {}) == "Record<string, any>"


def test_additional_properties_false_remains_object_interface():
    openapi = {
        "components": {
            "schemas": {
                "ClosedPayload": {
                    "type": "object",
                    "additionalProperties": False,
                }
            }
        }
    }

    schemas = parse_schemas(openapi)

    assert schemas["ClosedPayload"].type_str is None
    assert generate_typescript_file(schemas) == "export interface ClosedPayload {\n}\n"


def _components_with_shared_property_names():
    item_ref = {"$ref": "#/components/schemas/StockItem"}
    need_ref = {"$ref": "#/components/schemas/NeedsItem"}
    leaf = {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}
    return {
        "components": {
            "schemas": {
                "NeedsItem": leaf,
                "NeedsResponse": {
                    "description": "The needs recap.",
                    "type": "object",
                    "properties": {"items": {"type": "array", "items": need_ref}},
                    "required": ["items"],
                },
                "StockItem": {**leaf, "properties": {"left": {"type": "integer"}}},
                "StockSummaryResponse": {
                    "description": "Stock of every tracked item.",
                    "type": "object",
                    "properties": {"items": {"type": "array", "items": item_ref}},
                    "required": ["items"],
                },
            }
        }
    }


def test_inline_schema_matches_component_by_nested_refs_not_property_names():
    from swagger_scanner.parser import find_matching_schema

    openapi = _components_with_shared_property_names()
    inline = dict(openapi["components"]["schemas"]["StockSummaryResponse"])

    assert find_matching_schema(inline, openapi) == "StockSummaryResponse"


def test_inline_schema_matches_component_ignoring_descriptions():
    from swagger_scanner.parser import find_matching_schema

    openapi = _components_with_shared_property_names()
    inline = {
        **openapi["components"]["schemas"]["StockSummaryResponse"],
        "description": "Wrapper field text.",
    }

    assert find_matching_schema(inline, openapi) == "StockSummaryResponse"


def test_ambiguous_property_names_without_a_shape_match_keep_the_first_by_name():
    from swagger_scanner.parser import find_matching_schema

    openapi = _components_with_shared_property_names()
    inline = {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {"type": "string"}}},
        "required": ["items"],
    }

    assert find_matching_schema(inline, openapi) == "NeedsResponse"


def test_single_property_name_match_is_still_used():
    from swagger_scanner.parser import find_matching_schema

    openapi = {
        "components": {
            "schemas": {
                "User": {
                    "type": "object",
                    "properties": {"id": {"type": "string"}, "name": {"type": "string"}},
                    "required": ["id"],
                }
            }
        }
    }
    inline = {
        "type": "object",
        "properties": {"id": {"type": "string", "format": "uuid"}, "name": {"type": "string"}},
        "required": ["id"],
    }

    assert find_matching_schema(inline, openapi) == "User"


def test_api_response_wrapper_data_uses_its_own_component():
    openapi = _components_with_shared_property_names()
    summary = openapi["components"]["schemas"]["StockSummaryResponse"]
    openapi["components"]["schemas"]["ApiResponse_StockSummaryResponse"] = {
        "type": "object",
        "properties": {"data": dict(summary), "success": {"type": "boolean"}},
        "required": ["success"],
    }

    schemas = parse_schemas(openapi)
    data = next(
        p for p in schemas["ApiResponse_StockSummaryResponse"].properties if p.name == "data"
    )

    assert data.type_str == "StockSummaryResponse"


def test_parse_endpoints_reads_a_202_response_body():
    from swagger_scanner.parser import parse_endpoints

    openapi = {
        "paths": {
            "/sends": {
                "post": {
                    "operationId": "create_send",
                    "tags": ["Sends"],
                    "responses": {
                        "202": {
                            "description": "Queued",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/Send"}
                                }
                            },
                        }
                    },
                }
            }
        },
        "components": {"schemas": {"Send": {"type": "object", "properties": {}}}},
    }

    endpoints, _ = parse_endpoints(openapi)

    assert endpoints[0].response == "Send"
