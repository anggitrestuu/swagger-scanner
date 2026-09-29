import time

from swagger_scanner.md_generator import (
    extract_schema_names,
    find_related_tags,
    generate_ai_context_block,
    schema_owned_by_tag,
    tag_required_match_terms,
)
from swagger_scanner.parser import Endpoint, Schema, SchemaProperty


def test_extract_schema_names_matches_identifiers_only():
    candidates = {
        "User",
        "Event",
        "RegistrationResponse",
        "UserProfile",
    }

    assert extract_schema_names(
        "User | RegistrationResponse | null",
        candidates,
    ) == {"User", "RegistrationResponse"}

    # Substrings inside longer identifiers must not match.
    assert extract_schema_names("UserProfile", candidates) == {"UserProfile"}
    assert "User" not in extract_schema_names("UserProfile", candidates)

    assert extract_schema_names("Array<Event>", candidates) == {"Event"}
    assert extract_schema_names("{ id: string; owner: User; }", candidates) == {"User"}
    assert extract_schema_names(None, candidates) == set()
    assert extract_schema_names("", candidates) == set()


def test_extract_schema_names_scales_with_many_candidates():
    """Regression: per-candidate regex search made docs sync take minutes."""
    candidates = {f"Schema{i:04d}" for i in range(600)}
    candidates.update({"User", "Event", "RegistrationResponse"})
    type_str = "string | number | User | Event | RegistrationResponse | null"

    started = time.perf_counter()
    for _ in range(1000):
        matches = extract_schema_names(type_str, candidates)
    elapsed = time.perf_counter() - started

    assert matches == {"User", "Event", "RegistrationResponse"}
    assert elapsed < 0.5, f"extract_schema_names too slow: {elapsed:.3f}s for 1000 calls"


def test_tag_required_match_terms_requires_every_part():
    assert tag_required_match_terms("Student Auth") == [
        {"student"},
        {"auth"},
    ]
    assert tag_required_match_terms("Assessments") == [{"assessments", "assessment"}]
    assert tag_required_match_terms("Classes") == [{"classes", "class"}]


def test_schema_owned_by_tag():
    assert schema_owned_by_tag("StudentResponse", "Students")
    assert schema_owned_by_tag("CreateStudentRequest", "Students")
    assert schema_owned_by_tag("StudentClassResponse", "Classes")
    assert schema_owned_by_tag("MediaObjectId", "Media")
    assert not schema_owned_by_tag("LoginRequest", "Students")
    assert not schema_owned_by_tag("LoginRequest", "Quests")
    assert not schema_owned_by_tag("ForgotPasswordRequest", "Quests")
    assert not schema_owned_by_tag("ApiError", "Assessments")


def _ep(
    *,
    method: str = "GET",
    path: str,
    tags: list[str],
    summary: str = "",
    operation_id: str = "op",
    request_body: str | None = None,
    response: str | None = None,
    parameters: str | None = None,
) -> Endpoint:
    return Endpoint(
        method=method,
        path=path,
        operation_id=operation_id,
        summary=summary,
        tags=tags,
        request_body=request_body,
        response=response,
        parameters=parameters,
    )


def test_find_related_tags_uses_path_and_owned_schemas_not_api_error_text():
    """ApiError descriptions must not make every module related to every domain."""
    endpoints = [
        _ep(
            path="/api/v1/auth/login",
            tags=["Auth"],
            request_body="LoginRequest",
            response="ApiResponse_LoginResponse",
        ),
        _ep(
            path="/api/v1/me",
            tags=["Auth"],
            response="ApiResponse_CurrentUserResponse",
        ),
        _ep(
            path="/api/v1/households/{id}/students",
            tags=["Students"],
            response="ApiResponse_Vec_StudentResponse",
        ),
        _ep(
            path="/api/v1/assessments/{id}",
            tags=["Assessments"],
            response="ApiResponse_AssessmentResponse",
        ),
        _ep(
            path="/api/v1/student-auth/login",
            tags=["Student Auth"],
            request_body="StudentLoginRequest",
            response="ApiResponse_StudentLoginResponse",
        ),
    ]
    all_schema_names = {
        "LoginRequest",
        "LoginResponse",
        "CurrentUserResponse",
        "StudentResponse",
        "AssessmentResponse",
        "StudentLoginRequest",
        "StudentLoginResponse",
        "ApiError",
        "ApiResponse_LoginResponse",
        "ApiResponse_CurrentUserResponse",
        "ApiResponse_Vec_StudentResponse",
        "ApiResponse_AssessmentResponse",
        "ApiResponse_StudentLoginResponse",
    }
    all_tags = ["Assessments", "Auth", "Student Auth", "Students"]

    # Shared ApiError text would previously link Auth -> Assessments/Students/etc.
    api_error = Schema(
        name="ApiError",
        properties=[
            SchemaProperty(
                name="code",
                type_str="string",
                required=True,
                description=(
                    "ASSESSMENT_NOT_READY STUDENT_PIN_LOCKED "
                    "Assessment content Student profile"
                ),
            )
        ],
    )
    assert api_error.name == "ApiError"

    related = find_related_tags("Auth", endpoints, all_schema_names, all_tags)
    assert "Assessments" not in related
    assert "Students" not in related
    assert "Student Auth" not in related


def test_find_related_tags_links_via_path_segments():
    endpoints = [
        _ep(
            path="/api/v1/households/{household_id}/students",
            tags=["Students"],
            response="ApiResponse_Vec_StudentResponse",
        ),
        _ep(
            path="/api/v1/students/{id}/classes",
            tags=["Students"],
            response="ApiResponse_Vec_StudentClassResponse",
        ),
        _ep(path="/api/v1/households", tags=["Households"], response="ApiResponse_NoData"),
        _ep(path="/api/v1/classes", tags=["Classes"], response="ApiResponse_NoData"),
        _ep(path="/api/v1/media", tags=["Media"], response="ApiResponse_NoData"),
    ]
    all_schema_names = {
        "StudentResponse",
        "StudentClassResponse",
        "ApiResponse_Vec_StudentResponse",
        "ApiResponse_Vec_StudentClassResponse",
        "ApiResponse_NoData",
    }
    all_tags = ["Classes", "Households", "Media", "Students"]

    related = find_related_tags("Students", endpoints, all_schema_names, all_tags)
    assert related == ["Classes", "Households"]


def test_find_related_tags_links_via_owned_schema_names():
    endpoints = [
        _ep(
            path="/api/v1/classwork/items",
            tags=["Classwork"],
            request_body="CreateClassworkItemRequest",
            response="ApiResponse_ClassworkItemResponse",
            parameters="MediaObjectId",
        ),
        _ep(
            path="/api/v1/media/objects",
            tags=["Media"],
            response="ApiResponse_MediaObjectResponse",
        ),
    ]
    all_schema_names = {
        "CreateClassworkItemRequest",
        "ClassworkItemResponse",
        "MediaObjectId",
        "MediaObjectResponse",
        "ApiResponse_ClassworkItemResponse",
        "ApiResponse_MediaObjectResponse",
    }
    all_tags = ["Classwork", "Media"]

    related = find_related_tags("Classwork", endpoints, all_schema_names, all_tags)
    assert related == ["Media"]


def test_find_related_tags_unwraps_api_response_payload_names():
    endpoints = [
        _ep(
            path="/api/v1/me",
            tags=["Auth"],
            response="ApiResponse_CurrentUserResponse",
        ),
        _ep(
            path="/api/v1/users",
            tags=["Users"],
            response="ApiResponse_Vec_UserResponse",
        ),
        _ep(
            path="/api/v1/quests",
            tags=["Quests"],
            response="ApiResponse_QuestResponse",
        ),
    ]
    all_schema_names = {
        "CurrentUserResponse",
        "UserResponse",
        "QuestResponse",
        "ApiResponse_CurrentUserResponse",
        "ApiResponse_Vec_UserResponse",
        "ApiResponse_QuestResponse",
    }
    related = find_related_tags(
        "Auth",
        endpoints,
        all_schema_names,
        ["Auth", "Quests", "Users"],
    )
    assert related == ["Users"]


def test_ai_context_block_omits_related_when_none():
    endpoints = [
        _ep(path="/api/v1/health", tags=["System"], response="ApiResponse_NoData"),
        _ep(path="/api/v1/media", tags=["Media"], response="ApiResponse_NoData"),
    ]
    block = generate_ai_context_block(
        "System",
        endpoints,
        {"ApiResponse_NoData"},
        ["Media", "System"],
    )
    assert "Potential related API files" not in block
    assert "index.md" in block


def test_adding_unrelated_tag_does_not_change_existing_related_list():
    endpoints = [
        _ep(
            path="/api/v1/auth/login",
            tags=["Auth"],
            request_body="LoginRequest",
            response="ApiResponse_LoginResponse",
        ),
        _ep(
            path="/api/v1/assessments/{id}",
            tags=["Assessments"],
            response="ApiResponse_AssessmentResponse",
        ),
    ]
    schema_names = {
        "LoginRequest",
        "ApiResponse_LoginResponse",
        "ApiResponse_AssessmentResponse",
    }

    before = find_related_tags(
        "Auth", endpoints, schema_names, ["Assessments", "Auth"]
    )

    endpoints_with_new = endpoints + [
        _ep(
            path="/api/v1/exam-packages",
            tags=["Exam Packages"],
            response="ApiResponse_ExamPackageResponse",
        )
    ]
    schema_names_with_new = schema_names | {"ApiResponse_ExamPackageResponse"}
    after = find_related_tags(
        "Auth",
        endpoints_with_new,
        schema_names_with_new,
        ["Assessments", "Auth", "Exam Packages"],
    )

    assert before == after == []
