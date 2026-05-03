"""Test more edge cases."""

from pyvers.implement_for import (
    _Version, 
    _parse_version, 
    VersionParseError,
)

print("=" * 60)
print("测试更复杂的边缘情况")
print("=" * 60)

# 测试 3.10rc 与 3.10rc0 的等价性
print("\n1. 3.10rc 与 3.10rc0 是否等价？")
v_rc = _Version('3.10rc')
v_rc0 = _Version('3.10rc0')
print(f"   3.10rc   -> normalize: {v_rc.normalize()}, key: {v_rc._key}")
print(f"   3.10rc0  -> normalize: {v_rc0.normalize()}, key: {v_rc0._key}")
print(f"   3.10rc == 3.10rc0? {v_rc == v_rc0}")

# 测试 3.10-dev 与 3.10.dev0 的等价性
print("\n2. 3.10-dev 与 3.10.dev0 是否等价？")
v_dev = _Version('3.10-dev')
v_dev0 = _Version('3.10.dev0')
print(f"   3.10-dev   -> normalize: {v_dev.normalize()}, key: {v_dev._key}")
print(f"   3.10.dev0  -> normalize: {v_dev0.normalize()}, key: {v_dev0._key}")
print(f"   3.10-dev == 3.10.dev0? {v_dev == v_dev0}")

# 测试更复杂的组合：pre + dev
print("\n3. 测试 pre + dev 组合（如 3.10rc1.dev0）- 这在某些版本系统中会出现")
test_cases_complex = [
    '3.10.0rc1.dev0',  # PEP 440 格式
    '3.10rc1.dev0',     # 简写
    '3.10a1.dev2',
]

for v_str in test_cases_complex:
    try:
        v = _Version(v_str)
        print(f"   {v_str!r} -> normalize: {v.normalize()}, is_prerelease: {v.is_prerelease}, is_devrelease: {v.is_devrelease}")
    except VersionParseError as e:
        print(f"   {v_str!r} -> ERROR: {e}")

# 测试同一层级的不同版本号比较
print("\n4. 同一层级不同版本号的比较")
comparisons = [
    ('3.10.0', '3.10.1'),      # 应该 3.10.0 < 3.10.1
    ('3.10rc1', '3.10rc2'),     # 应该 3.10rc1 < 3.10rc2
    ('3.10.dev0', '3.10.dev1'), # 应该 3.10.dev0 < 3.10.dev1
    ('3.10a1', '3.10a2'),       # 应该 3.10a1 < 3.10a2
    ('3.10b1', '3.10b2'),       # 应该 3.10b1 < 3.10b2
]

for v1_str, v2_str in comparisons:
    v1 = _Version(v1_str)
    v2 = _Version(v2_str)
    result = v1 < v2
    print(f"   {v1_str!r} < {v2_str!r} = {result} (expected True)")
    if not result:
        print(f"      WARNING: 这个比较有问题！")
        print(f"      v1 key: {v1._key}")
        print(f"      v2 key: {v2._key}")

# 测试 _parse_version 的一致性
print("\n5. _parse_version 的一致性测试")
parse_tests = [
    ('3.10', (3, 10, 0)),
    ('3.10.0', (3, 10, 0)),
    ('3.10rc1', (3, 10, 0)),
    ('3.10-dev', (3, 10, 0)),
    ('3', (3, 0, 0)),
]

for v_str, expected in parse_tests:
    result = _parse_version(v_str)
    status = "PASS" if result == expected else "FAIL"
    print(f"   _parse_version({v_str!r}) = {result} (expected {expected}) [{status}]")

# 测试 normalize 输出是否总是带 3 段
print("\n6. normalize 是否总是输出 3 段版本号？")
normalize_tests = [
    ('3', '3.0.0'),
    ('3.10', '3.10.0'),
    ('3.10.0', '3.10.0'),
    ('3.10.1', '3.10.1'),
    ('3.10rc1', '3.10.0rc1'),
    ('3.10-dev', '3.10.0.dev0'),
    ('3.10.0.post1', '3.10.0.post1'),
]

for v_str, expected in normalize_tests:
    v = _Version(v_str)
    result = v.normalize()
    status = "PASS" if result == expected else "FAIL"
    print(f"   {v_str!r}.normalize() = {result!r} (expected {expected!r}) [{status}]")
