from unittest.mock import patch

from click.testing import CliRunner

from swagger_scanner.dart_generator import (
    dart_filename_for_tag,
    generate_dart_class,
)
from swagger_scanner.main import main
from swagger_scanner.parser import parse_endpoints, parse_schemas
from swagger_scanner.ts_generator import typescript_filename_for_tag


def test_dart_primitive_and_nullable_fields():
    openapi = {
        "components": {
            "schemas": {
                "User": {
                    "type": "object",
                    "required": ["id", "username"],
                    "properties": {
                        "id": {"type": "string", "description": "Unique user identifier"},
                        "username": {"type": "string"},
                        "age": {"type": "integer", "minimum": 0},
                        "rating": {"type": "number"},
                        "is_active": {"type": "boolean"},
                        "bio": {"type": "string", "nullable": True},
                    },
                }
            }
        }
    }

    schemas = parse_schemas(openapi)
    dart_code = generate_dart_class(schemas["User"])

    assert "class User {" in dart_code
    assert "/// Unique user identifier" in dart_code
    assert "final String id;" in dart_code
    assert "final String username;" in dart_code
    assert "final int? age;" in dart_code
    assert "final double? rating;" in dart_code
    assert "final bool? isActive;" in dart_code
    assert "final String? bio;" in dart_code

    # Constructor check
    assert "required this.id," in dart_code
    assert "required this.username," in dart_code
    assert "this.age," in dart_code

    # fromJson check
    assert "id: json['id'] as String," in dart_code
    assert "username: json['username'] as String," in dart_code
    assert "age: (json['age'] as num?)?.toInt()," in dart_code
    assert "rating: (json['rating'] as num?)?.toDouble()," in dart_code
    assert "isActive: json['is_active'] as bool?," in dart_code
    assert "bio: json['bio'] as String?," in dart_code

    # toJson check
    assert "'id': id," in dart_code
    assert "'username': username," in dart_code
    assert "if (age != null) 'age': age," in dart_code
    assert "if (rating != null) 'rating': rating," in dart_code
    assert "if (isActive != null) 'is_active': isActive," in dart_code
    assert "if (bio != null) 'bio': bio," in dart_code

    # copyWith check
    assert "User copyWith({" in dart_code
    assert "String? id," in dart_code
    assert "id: id ?? this.id," in dart_code


def test_dart_enum_generation_and_non_nullable_assignment():
    openapi = {
        "components": {
            "schemas": {
                "OrderStatus": {
                    "type": "string",
                    "enum": ["PENDING", "IN_PROGRESS", "COMPLETED", "FAILED"],
                },
                "Order": {
                    "type": "object",
                    "required": ["status"],
                    "properties": {
                        "status": {"$ref": "#/components/schemas/OrderStatus"},
                        "optional_status": {"$ref": "#/components/schemas/OrderStatus"},
                    },
                },
            }
        }
    }

    schemas = parse_schemas(openapi)
    enum_code = generate_dart_class(schemas["OrderStatus"])
    order_code = generate_dart_class(schemas["Order"], all_schemas=schemas)

    assert "enum OrderStatus {" in enum_code
    assert "pending('PENDING')" in enum_code
    assert "inProgress('IN_PROGRESS')" in enum_code
    assert "completed('COMPLETED')" in enum_code
    assert "failed('FAILED')" in enum_code
    assert "static OrderStatus? fromJson(dynamic json)" in enum_code
    assert "String toJson() => value;" in enum_code

    # Non-nullable enum field in Order model must have bang operator !
    assert "status: OrderStatus.fromJson(json['status'])!," in order_code
    # Nullable enum field must NOT have bang operator !
    assert "optionalStatus: OrderStatus.fromJson(json['optional_status'])," in order_code


def test_dart_nested_models_and_lists():
    openapi = {
        "components": {
            "schemas": {
                "Address": {
                    "type": "object",
                    "required": ["city"],
                    "properties": {
                        "city": {"type": "string"},
                        "zip_code": {"type": "string"},
                    },
                },
                "Company": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "main_address": {"$ref": "#/components/schemas/Address"},
                        "branches": {
                            "type": "array",
                            "items": {"$ref": "#/components/schemas/Address"},
                        },
                        "tags": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "metadata": {
                            "type": "object",
                            "additionalProperties": True,
                        },
                    },
                },
            }
        }
    }

    schemas = parse_schemas(openapi)
    company_code = generate_dart_class(schemas["Company"], all_schemas=schemas)

    assert "final Address? mainAddress;" in company_code
    assert "final List<Address>? branches;" in company_code
    assert "final List<String>? tags;" in company_code
    assert "final Map<String, dynamic>? metadata;" in company_code

    assert (
        "mainAddress: json['main_address'] != null ? Address.fromJson(json['main_address'] as Map<String, dynamic>) : null,"
        in company_code
    )
    assert (
        "branches: (json['branches'] as List<dynamic>?)?.map((e) => Address.fromJson(e as Map<String, dynamic>)).toList(),"
        in company_code
    )
    assert (
        "tags: (json['tags'] as List<dynamic>?)?.map((e) => e as String).toList(),"
        in company_code
    )
    assert (
        "metadata: json['metadata'] != null ? Map<String, dynamic>.from(json['metadata'] as Map) : null,"
        in company_code
    )

    # toJson with !. to prevent null-safety analyzer issues on instance fields
    assert "if (mainAddress != null) 'main_address': mainAddress!.toJson()," in company_code
    assert (
        "if (branches != null) 'branches': branches!.map((e) => e.toJson()).toList(),"
        in company_code
    )
    assert "if (tags != null) 'tags': tags," in company_code
    assert "if (metadata != null) 'metadata': metadata," in company_code


def test_dart_keywords_and_special_characters():
    openapi = {
        "components": {
            "schemas": {
                "SpecialPayload": {
                    "type": "object",
                    "properties": {
                        "default": {"type": "string"},
                        "class": {"type": "string"},
                        "is": {"type": "boolean"},
                        "first-name": {"type": "string"},
                        "123code": {"type": "string"},
                    },
                }
            }
        }
    }

    schemas = parse_schemas(openapi)
    code = generate_dart_class(schemas["SpecialPayload"])

    assert "final String? $default;" in code
    assert "final String? $class;" in code
    assert "final bool? $is;" in code
    assert "final String? firstName;" in code
    assert "final String? $123code;" in code

    assert "$default: json['default'] as String?," in code
    assert "$class: json['class'] as String?," in code
    assert "$is: json['is'] as bool?," in code
    assert "firstName: json['first-name'] as String?," in code
    assert "$123code: json['123code'] as String?," in code

    assert "if ($default != null) 'default': $default," in code
    assert "if ($class != null) 'class': $class," in code
    assert "if ($is != null) 'is': $is," in code
    assert "if (firstName != null) 'first-name': firstName," in code
    assert "if ($123code != null) '123code': $123code," in code


def test_dart_dynamic_field_no_redundant_question_mark():
    openapi = {
        "components": {
            "schemas": {
                "AuditLog": {
                    "type": "object",
                    "properties": {
                        "changes": {},
                        "metadata": {"type": "object", "additionalProperties": {}},
                    },
                }
            }
        }
    }

    schemas = parse_schemas(openapi)
    code = generate_dart_class(schemas["AuditLog"])

    assert "final dynamic changes;" in code
    assert "dynamic? changes" not in code
    assert "dynamic changes," in code


def test_dart_typedef_alias():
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
    code = generate_dart_class(schemas["DynamicPayload"])

    assert code == "typedef DynamicPayload = Map<String, dynamic>;"


def test_classes_singularization_and_filenames():
    assert dart_filename_for_tag("classes", "singular") == "classes.dart"
    assert typescript_filename_for_tag("classes", "singular") == "classes.ts"
    assert dart_filename_for_tag("user-accounts", "singular") == "user_account.dart"
    assert dart_filename_for_tag("categories", "singular") == "category.dart"


def test_pascal_case_parameter_and_request_schemas():
    openapi = {
        "paths": {
            "/classes/{id}": {
                "get": {
                    "operationId": "get_class",
                    "tags": ["classes"],
                    "parameters": [
                        {
                            "name": "id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {"name": {"type": "string"}},
                                    }
                                }
                            }
                        }
                    },
                }
            }
        }
    }

    endpoints, inline = parse_endpoints(openapi)
    assert endpoints[0].parameters == "GetClassParams"
    assert "GetClassParams" in inline
    assert endpoints[0].response == "GetClassResponse"
    assert "GetClassResponse" in inline


def test_cli_dart_generation(tmp_path):
    mock_openapi = {
        "openapi": "3.0.0",
        "info": {"title": "Test API", "version": "1.0.0"},
        "paths": {
            "/products": {
                "get": {
                    "tags": ["products"],
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "$ref": "#/components/schemas/Product"
                                    }
                                }
                            }
                        }
                    },
                }
            }
        },
        "components": {
            "schemas": {
                "Product": {
                    "type": "object",
                    "required": ["id", "title"],
                    "properties": {
                        "id": {"type": "string"},
                        "title": {"type": "string"},
                        "price": {"type": "number"},
                    },
                }
            }
        },
    }

    output_docs = tmp_path / "docs"
    types_output = tmp_path / "lib" / "models"

    runner = CliRunner()
    with patch("swagger_scanner.main.fetch_openapi", return_value=mock_openapi):
        result = runner.invoke(
            main,
            [
                "http://mock.test/openapi.json",
                "-o",
                str(output_docs),
                "--types-output",
                str(types_output),
                "--types-lang",
                "dart",
                "--types-filename-style",
                "singular",
                "--types-data-only",
            ],
        )

    assert result.exit_code == 0
    assert "Dart models written to" in result.output

    product_file = types_output / "product.dart"
    assert product_file.exists()
    content = product_file.read_text(encoding="utf-8")
    assert "// Auto-generated by swagger-scanner. Do not edit manually." in content
    assert "class Product {" in content
    assert "final String id;" in content
    assert "final String title;" in content
    assert "final double? price;" in content
