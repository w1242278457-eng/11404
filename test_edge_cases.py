"""Test edge cases for version handling."""

from pyvers.implement_for import (
    _Version, 
    _parse_version, 
    _version_in_range, 
    VersionParseError,
)

print("=" * 60)
print("问题1：3.10rc 格式是否能正常解析？")
print("=" * 60)
test_cases_rc = [
    '3.10rc',
    '3.10rc1',
    '3.10a',
    '3.10a1',
    '3.10b',
    '3.10b1',
]

for v_str in test_cases_rc:
    try:
        v = _Version(v_str)
        print(f"  {v_str!r} -> release: {v.release}, normalize: {v.normalize()}, is_prerelease: {v.is_prerelease}")
    except VersionParseError as e:
        print(f"  {v_str!r} -> ERROR: {e}")

print()
print("=" * 60)
print("问题2：3.10-dev2 和 3.10rc1 的比较顺序")
print("=" * 60)
try:
    v_dev2 = _Version('3.10-dev2')
    v_rc1 = _Version('3.10rc1')
    print(f"  3.10-dev2  -> release: {v_dev2.release}, normalize: {v_dev2.normalize()}, key: {v_dev2._key}")
    print(f"  3.10rc1   -> release: {v_rc1.release}, normalize: {v_rc1.normalize()}, key: {v_rc1._key}")
    print()
    print(f"  预期：dev2 < rc1")
    print(f"  实际：3.10-dev2 < 3.10rc1 = {v_dev2 < v_rc1}")
    print(f"  实际：3.10-dev2 == 3.10rc1 = {v_dev2 == v_rc1}")
    print(f"  实际：3.10-dev2 > 3.10rc1 = {v_dev2 > v_rc1}")
except Exception as e:
    print(f"  ERROR: {e}")

print()
print("=" * 60)
print("问题3：normalize 一致性测试 - 3.10 是否变成 3.10.0？")
print("=" * 60)
test_cases_normalize = [
    '3.10',
    '3.10.0',
    '3',
    '3.10rc1',
    '3.10-dev',
]

for v_str in test_cases_normalize:
    try:
        v = _Version(v_str)
        print(f"  {v_str!r} -> normalize: {v.normalize()!r}")
    except VersionParseError as e:
        print(f"  {v_str!r} -> ERROR: {e}")

print()
print("=" * 60)
print("问题4：dev、rc、正式版混合比较 - 完整排序测试")
print("=" * 60)
# 正确的顺序应该是（从小到大）：
# dev < alpha < beta < rc < release < post

all_versions = [
    '3.10-dev',
    '3.10-dev1',
    '3.10-dev2',
    '3.10a1',
    '3.10a2',
    '3.10b1',
    '3.10b2',
    '3.10rc1',
    '3.10rc2',
    '3.10.0',
    '3.10.0.post1',
    '3.10.1',
]

# 解析所有版本
parsed = []
for v_str in all_versions:
    try:
        v = _Version(v_str)
        parsed.append((v_str, v))
    except Exception as e:
        print(f"  ERROR parsing {v_str!r}: {e}")

print("  按从小到大排序的预期结果：")
print("    dev < alpha < beta < rc < release < post-release")
print()
print("  实际排序结果：")

# 手动比较并打印
for i, (str1, v1) in enumerate(parsed):
    for j, (str2, v2) in enumerate(parsed):
        if i < j:
            result = v1 < v2
            print(f"    {str1!r} < {str2!r} = {result}")
