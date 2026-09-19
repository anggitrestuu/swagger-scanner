import time

from swagger_scanner.md_generator import extract_schema_names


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
