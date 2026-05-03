"""Final validation tests for version handling.

This test suite verifies:
1. Normalize output consistency
2. Comparison order stability
3. All supported formats
"""

from pyvers.implement_for import (
    _Version,
    _parse_version,
    _version_in_range,
    VersionParseError,
    implement_for,
)


def test_normalize_consistency():
    """Test that semantically equivalent versions normalize to the same string.

    This is the most important test - 3.10 and 3.10.0 must be treated as identical.
    """
    equivalent_groups = [
        (["3.10", "3.10.0", "3.10.0.0", "v3.10", "v3.10.0"], "3.10.0"),
        (["3", "3.0", "3.0.0", "v3"], "3.0.0"),
        (["3.10rc1", "3.10.0rc1", "v3.10rc1"], "3.10.0rc1"),
        (["3.10rc", "3.10.0rc0"], "3.10.0rc0"),
        (["3.10-dev", "3.10.0-dev", "3.10.dev0", "3.10.0.dev0"], "3.10.0.dev0"),
        (["3.10.post1", "3.10.0.post1"], "3.10.0.post1"),
    ]

    all_passed = True
    for inputs, expected in equivalent_groups:
        normalized_values = set()
        for v_str in inputs:
            v = _Version(v_str)
            normalized = v.normalize()
            normalized_values.add(normalized)
            if normalized != expected:
                print(f"FAIL: {v_str!r}.normalize() = {normalized!r}, expected {expected!r}")
                all_passed = False

        if len(normalized_values) != 1:
            print(f"FAIL: Inconsistent normalization for group {inputs}: {normalized_values}")
            all_passed = False

    return all_passed


def test_comparison_order():
    """Test that comparison order is stable and intuitive.

    Expected order (from lowest to highest):
    dev < alpha < beta < rc < release < post-release
    """
    versions_in_order = [
        "3.10-dev",      # dev version
        "3.10a1",       # alpha
        "3.10a2",       # alpha 2
        "3.10b1",       # beta
        "3.10rc1",      # rc 1
        "3.10rc2",      # rc 2
        "3.10.post1",   # post-release
        "3.10.1",       # next patch
    ]

    all_passed = True
    for i in range(len(versions_in_order) - 1):
        v1 = _Version(versions_in_order[i])
        v2 = _Version(versions_in_order[i + 1])

        if not (v1 < v2):
            print(f"FAIL: Expected {versions_in_order[i]!r} < {versions_in_order[i + 1]!r}")
            print(f"      v1 key: {v1._key}")
            print(f"      v2 key: {v2._key}")
            all_passed = False

    v_3_10 = _Version("3.10")
    v_3_10_0 = _Version("3.10.0")
    if v_3_10 != v_3_10_0:
        print(f"FAIL: Expected '3.10' == '3.10.0'")
        all_passed = False

    return all_passed


def test_equality():
    """Test equality for semantically equivalent versions."""
    pairs = [
        ("3.10", "3.10.0"),
        ("3.10rc", "3.10rc0"),
        ("3.10-dev", "3.10.dev0"),
        ("v3.10", "3.10"),
        ("3.10.0", "3.10.0.0"),
    ]

    all_passed = True
    for v1_str, v2_str in pairs:
        v1 = _Version(v1_str)
        v2 = _Version(v2_str)
        if v1 != v2:
            print(f"FAIL: Expected {v1_str!r} == {v2_str!r}")
            print(f"      v1 normalize: {v1.normalize()}, key: {v1._key}")
            print(f"      v2 normalize: {v2.normalize()}, key: {v2._key}")
            all_passed = False

    return all_passed


def test_parse_version_consistency():
    """Test _parse_version returns consistent tuples."""
    test_cases = [
        ("3.10", (3, 10, 0)),
        ("3.10.0", (3, 10, 0)),
        ("3.10rc1", (3, 10, 0)),
        ("3.10-dev", (3, 10, 0)),
        ("3", (3, 0, 0)),
        ("2.0.0rc1", (2, 0, 0)),
    ]

    all_passed = True
    for v_str, expected in test_cases:
        result = _parse_version(v_str)
        if result != expected:
            print(f"FAIL: _parse_version({v_str!r}) = {result}, expected {expected}")
            all_passed = False

    return all_passed


def test_check_version_compatibility():
    """Test implement_for.check_version with existing behavior."""
    test_cases = [
        ("0.21.0", "0.21.0", None, True),
        ("0.21.0", None, "0.21.0", False),
        ("0.9.0", "0.11.0", "0.21.0", False),
        ("0.9.0", "0.1.0", "0.21.0", True),
        ("0.19.99", "0.19.9", "0.21.0", True),
        ("0.19.99", None, "0.19.0", False),
        ("0.99.0", "0.21.0", None, True),
        ("0.99.0", None, "0.21.0", False),
    ]

    all_passed = True
    for version, from_v, to_v, expected in test_cases:
        result = implement_for.check_version(version, from_v, to_v)
        if result != expected:
            print(f"FAIL: check_version({version!r}, {from_v!r}, {to_v!r}) = {result}, expected {expected}")
            all_passed = False

    return all_passed


def test_version_in_range_with_pre_releases():
    """Test version range checking with pre-release versions.

    Pre-release versions should be considered within ranges just like release versions.
    """
    test_cases = [
        ("3.10rc1", "3.9", "3.11", True),
        ("3.10-dev", "3.9", "3.11", True),
        ("3.10a1", "3.9", "3.11", True),
        ("3.10b1", "3.9", "3.11", True),
        ("3.10.0", "3.9", "3.11", True),
        ("3.11rc1", "3.9", "3.11", False),
        ("3.8.9", "3.9", "3.11", False),
    ]

    all_passed = True
    for version, from_v, to_v, expected in test_cases:
        result = _version_in_range(version, from_v, to_v)
        if result != expected:
            print(f"FAIL: _version_in_range({version!r}, {from_v!r}, {to_v!r}) = {result}, expected {expected}")
            all_passed = False

    return all_passed


def test_error_messages():
    """Test that error messages are clear and contain useful info."""
    test_cases = [
        "",
        "invalid!!!",
        "not-a-version",
    ]

    all_passed = True
    for bad_version in test_cases:
        try:
            _Version(bad_version)
            print(f"FAIL: Expected VersionParseError for {bad_version!r}")
            all_passed = False
        except VersionParseError as e:
            if bad_version not in str(e):
                print(f"FAIL: Error message should contain version: {e}")
                all_passed = False
            if "version" not in str(e).lower():
                print(f"FAIL: Error message should be clear: {e}")
                all_passed = False

    return all_passed


def run_all_tests():
    print("=" * 60)
    print("Running Final Validation Tests")
    print("=" * 60)

    tests = [
        ("Normalize consistency", test_normalize_consistency),
        ("Comparison order", test_comparison_order),
        ("Equality", test_equality),
        ("_parse_version consistency", test_parse_version_consistency),
        ("check_version compatibility", test_check_version_compatibility),
        ("Version in range (pre-releases)", test_version_in_range_with_pre_releases),
        ("Error messages", test_error_messages),
    ]

    all_passed = True
    for name, test_fn in tests:
        print(f"\n[{name}]")
        result = test_fn()
        status = "PASS" if result else "FAIL"
        print(f"  -> {status}")
        if not result:
            all_passed = False

    print("\n" + "=" * 60)
    if all_passed:
        print("All tests PASSED!")
    else:
        print("Some tests FAILED!")
    print("=" * 60)

    return all_passed


if __name__ == "__main__":
    import sys
    success = run_all_tests()
    sys.exit(0 if success else 1)
