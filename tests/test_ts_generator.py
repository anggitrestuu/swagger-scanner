from swagger_scanner.parser import Schema, SchemaProperty
from swagger_scanner.ts_generator import generate_interface


def test_generate_interface_quotes_non_identifier_property_names():
    schema = Schema(
        name="StreamChatRunParams",
        properties=[
            SchemaProperty("Last-Event-ID", "string | null", False, "Id of the last event received"),
            SchemaProperty("id", "string", True, "Run id"),
            SchemaProperty("$ref_ok", "string", True, ""),
        ],
    )

    output = generate_interface(schema, export=True)

    assert '  "Last-Event-ID"?: string | null;' in output
    assert "  id: string;" in output
    assert "  $ref_ok: string;" in output
