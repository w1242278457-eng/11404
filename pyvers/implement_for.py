# Dynamic dispatch implementation based on module versions.
from __future__ import annotations

import collections
import inspect
import logging
import re
import sys
import warnings
from collections.abc import Callable
from copy import copy
from functools import partial, update_wrapper, wraps
from importlib import import_module
from typing import TYPE_CHECKING, Any, TypeVar


class VersionError(Exception):
    """Base exception for version-related errors."""

    def __init__(self, message: str, version: str | None = None) -> None:
        self.version = version
        super().__init__(message)

    def __str__(self) -> str:
        if self.version is not None:
            return f"{self.args[0]} (version: {self.version!r})"
        return self.args[0]


class VersionParseError(VersionError):
    """Raised when a version string cannot be parsed."""

    def __init__(self, message: str, version: str | None = None) -> None:
        super().__init__(message, version)


class VersionComparisonError(VersionError):
    """Raised when version comparison fails."""

    pass


_PRE_RELEASE_ORDER = {"a": 0, "b": 1, "rc": 2, "alpha": 0, "beta": 1}

_VERSION_PATTERN = re.compile(
    r"""
    ^
    v?
    (?P<release>\d+(?:\.\d+)*)
    (?:
        (?P<pre_l>a|b|rc|alpha|beta)
        (?P<pre_n>\d+)?
    )?
    (?:
        [.-]?post
        (?P<post_n>\d+)
    )?
    (?:
        [.-]?dev
        (?P<dev_n>\d+)?
    )?
    (?:
        \+
        (?P<local_part>[a-zA-Z0-9._-]+)
    )?
    $
    """,
    re.VERBOSE | re.IGNORECASE,
)


class _Version:
    """Unified version parser and comparator following PEP 440.

    This class provides consistent parsing, comparison, and normalization
    for version strings. It handles:

    - Basic release versions: "3.10", "3.10.0", "3.10.0.0"
    - Pre-release versions: "3.10a1", "3.10b2", "3.10rc1"
    - Development versions: "3.10-dev", "3.10.dev0"
    - Post-release versions: "3.10.post1", "3.10-post2"
    - Local versions: "3.10+local.1"

    Comparison rules (PEP 440):
    - Release versions > pre-release versions > development versions
    - Pre-release order: alpha < beta < rc
    - Post-release versions > base versions
    - Local versions are ignored in comparison for compatibility
    """

    __slots__ = (
        "_original",
        "_release",
        "_pre",
        "_pre_num",
        "_post",
        "_dev",
        "_local",
        "_key",
    )

    def __init__(self, version: str) -> None:
        if not isinstance(version, str):
            raise VersionParseError(
                "Version must be a string",
                version=str(version) if version is not None else None,
            )

        self._original = version.strip()

        if not self._original:
            raise VersionParseError("Version string cannot be empty", version=version)

        self._parse(self._original)
        self._key = self._make_comparison_key()

    def _parse(self, version: str) -> None:
        """Parse the version string into its components."""
        version_lower = version.lower()
        match = _VERSION_PATTERN.match(version_lower)

        if not match:
            raise VersionParseError(
                f"Cannot parse version string. Expected format like '3.10', '3.10.0', '3.10rc1', '3.10-dev'",
                version=self._original,
            )

        release_str = match.group("release")
        pre_l = match.group("pre_l")
        pre_n = match.group("pre_n")
        post_n = match.group("post_n")
        dev_n = match.group("dev_n")
        local_part = match.group("local_part")

        dev_match = dev_n is not None or (
            "-dev" in version_lower
            or ".dev" in version_lower
            or version_lower.endswith("dev")
        )

        release_parts = tuple(int(p) for p in release_str.split("."))
        while len(release_parts) > 1 and release_parts[-1] == 0:
            release_parts = release_parts[:-1]
        while len(release_parts) < 3:
            release_parts = (*release_parts, 0)
        self._release = release_parts

        if pre_l:
            pre_l = pre_l.lower()
            if pre_l in ("alpha", "a"):
                self._pre = "a"
            elif pre_l in ("beta", "b"):
                self._pre = "b"
            elif pre_l == "rc":
                self._pre = "rc"
            else:
                self._pre = None

            self._pre_num = int(pre_n) if pre_n is not None else 0
        else:
            self._pre = None
            self._pre_num = None

        self._post = int(post_n) if post_n is not None else None

        if dev_n is not None:
            self._dev = int(dev_n)
        elif dev_match:
            self._dev = 0
        else:
            self._dev = None

        self._local = local_part

    def _make_comparison_key(self) -> tuple:
        """Create a tuple key for comparison operations.

        Key structure:
        - release tuple (normalized to at least 3 parts)
        - is_release (0 for pre/dev, 1 for release/post)
        - pre_release_order (-inf for release, 0-2 for pre, -inf for dev)
        - pre_num
        - post (0 for none, >0 for post-release)
        - dev_num (-inf for non-dev, >=0 for dev)
        """
        release_key = self._release

        if self._dev is not None:
            is_release = 0
            pre_order = float("-inf")
            pre_num = 0
        elif self._pre is not None:
            is_release = 0
            pre_order = _PRE_RELEASE_ORDER.get(self._pre, -1)
            pre_num = self._pre_num or 0
        else:
            is_release = 1
            pre_order = float("inf")
            pre_num = 0

        post_key = self._post if self._post is not None else -1

        dev_key = self._dev if self._dev is not None else float("-inf")

        return (release_key, is_release, pre_order, pre_num, post_key, dev_key)

    @property
    def release(self) -> tuple[int, ...]:
        """The release segment as a tuple of integers.
        Always normalized to at least 3 components.
        """
        return self._release

    @property
    def major(self) -> int:
        """Major version number (first component)."""
        return self._release[0]

    @property
    def minor(self) -> int:
        """Minor version number (second component)."""
        return self._release[1]

    @property
    def micro(self) -> int:
        """Micro/patch version number (third component)."""
        return self._release[2]

    @property
    def is_prerelease(self) -> bool:
        """True if this is a pre-release version (alpha, beta, rc)."""
        return self._pre is not None

    @property
    def is_devrelease(self) -> bool:
        """True if this is a development version."""
        return self._dev is not None

    @property
    def is_postrelease(self) -> bool:
        """True if this is a post-release version."""
        return self._post is not None

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, (_Version, str)):
            return NotImplemented
        if isinstance(other, str):
            try:
                other = _Version(other)
            except VersionParseError:
                return False
        return self._key == other._key

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, (_Version, str)):
            return NotImplemented
        if isinstance(other, str):
            other = _Version(other)
        return self._key < other._key

    def __le__(self, other: object) -> bool:
        return self < other or self == other

    def __gt__(self, other: object) -> bool:
        return not (self <= other)

    def __ge__(self, other: object) -> bool:
        return not (self < other)

    def __hash__(self) -> int:
        return hash(self._key)

    def __repr__(self) -> str:
        return f"_Version({self._original!r})"

    def __str__(self) -> str:
        return self.normalize()

    def normalize(self) -> str:
        """Return a normalized string representation of the version.

        Examples:
            - "3.10" -> "3.10.0"
            - "3.10.0" -> "3.10.0"
            - "3.10rc1" -> "3.10.0rc1"
            - "3.10-dev" -> "3.10.0.dev0"
            - "v3.10.0.post1" -> "3.10.0.post1"
        """
        parts = [".".join(str(p) for p in self._release)]

        if self._pre is not None:
            pre_str = self._pre
            if self._pre_num is not None:
                pre_str += str(self._pre_num)
            parts.append(pre_str)

        if self._post is not None:
            parts.append(f".post{self._post}")

        if self._dev is not None:
            parts.append(f".dev{self._dev}")

        if self._local is not None:
            parts.append(f"+{self._local}")

        return "".join(parts)

    def to_tuple(self) -> tuple[int, ...]:
        """Return the release segment as a tuple for backward compatibility.

        This is equivalent to the old _parse_version() output but with
        consistent normalization.

        Examples:
            - "3.10" -> (3, 10, 0)
            - "3.10.0" -> (3, 10, 0)
            - "3.10rc1" -> (3, 10, 0)
        """
        return self._release


def _parse_version(version: str) -> tuple[int, ...]:
    """Parse a version string into a tuple of integers for comparison.

    Handles PEP 440 versions by extracting the release segment (numeric parts).
    This function is kept for backward compatibility.

    Examples:
        - "1.2.3" -> (1, 2, 3)
        - "2.0.0rc1" -> (2, 0, 0)
        - "3.10" -> (3, 10, 0)
        - "3.10-dev" -> (3, 10, 0)
    """
    try:
        v = _Version(version)
        return v.to_tuple()
    except VersionParseError:
        parts = re.split(r"[^0-9]+", version)
        result = tuple(int(p) for p in parts if p)
        while len(result) < 3:
            result = (*result, 0)
        return result


def _version_ge(version: str, other: str) -> bool:
    """Check if version is greater than or equal to other.

    Args:
        version: The version to check.
        other: The version to compare against.

    Returns:
        True if version >= other, following PEP 440 rules.

    Raises:
        VersionParseError: If either version string cannot be parsed.
    """
    v = _Version(version)
    o = _Version(other)
    return v >= o


def _version_lt(version: str, other: str) -> bool:
    """Check if version is less than other.

    Args:
        version: The version to check.
        other: The version to compare against.

    Returns:
        True if version < other, following PEP 440 rules.

    Raises:
        VersionParseError: If either version string cannot be parsed.
    """
    v = _Version(version)
    o = _Version(other)
    return v < o


def _version_in_range(
    version: str, from_version: str | None, to_version: str | None
) -> bool:
    """Check if a version falls within a range [from_version, to_version).

    This uses proper PEP 440 comparison rules with a practical twist for
    pre-release versions at the upper bound:

    - For from_version: Pre-release versions are compared normally (PEP 440)
    - For to_version: If the actual version is a pre-release/dev version AND
      its release tuple matches to_version's release tuple, it is considered
      out of range. This means "3.11rc1" is NOT in [3.9, 3.11) because
      it belongs to the 3.11 series.

    Args:
        version: The version to check.
        from_version: Lower bound (inclusive). None means no lower bound.
        to_version: Upper bound (exclusive). None means no upper bound.

    Returns:
        True if version is in [from_version, to_version).

    Raises:
        VersionParseError: If any version string cannot be parsed.
    """
    v = _Version(version)

    if from_version is not None:
        f = _Version(from_version)
        if v < f:
            return False

    if to_version is not None:
        t = _Version(to_version)
        if (v.is_prerelease or v.is_devrelease) and v.release == t.release:
            return False
        if v >= t:
            return False

    return True


if TYPE_CHECKING:
    from typing import Self

logger = logging.getLogger(__name__)

# Global flag for verbose output
VERBOSE = False

T = TypeVar("T", bound=Callable)


class _RegisterableFunction:
    """Wrapper that provides .register() for version-specific implementations.

    This class wraps a function decorated with @implement_for and provides a
    .register() method similar to functools.singledispatch, allowing users to
    register additional implementations for different version ranges without
    triggering linter warnings about function redefinition.

    Example:
        >>> @implement_for("numpy")
        ... def process_array(arr):
        ...     raise NotImplementedError("No matching implementation")
        ...
        >>> @process_array.register(from_version=None, to_version="2.0.0")
        ... def _(arr):
        ...     # numpy < 2.0 implementation
        ...     return arr * 2
        ...
        >>> @process_array.register(from_version="2.0.0")
        ... def _(arr):
        ...     # numpy >= 2.0 implementation
        ...     return arr * 3
    """

    def __init__(self, fn: Callable, implement_for_instance: implement_for) -> None:
        self._impl = implement_for_instance
        self._fn = fn
        update_wrapper(self, fn)

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self._fn(*args, **kwargs)

    def __get__(self, obj: Any, objtype: type | None = None) -> Any:
        """Implement the descriptor protocol to bind self for instance methods."""
        if obj is None:
            return self
        # Return a bound method-like callable that passes obj as first argument
        return partial(self, obj)

    def register(
        self, from_version: str | None = None, to_version: str | None = None
    ) -> Callable[[T], Self]:
        """Register an implementation for a specific version range.

        This method provides a singledispatch-style API for registering
        version-specific implementations. Use ``_`` as the function name
        to avoid linter warnings about redefinition.

        Args:
            from_version: Version from which this implementation is compatible.
                Can be None for open lower bound.
            to_version: Version from which this implementation is no longer
                compatible. Can be None for open upper bound.

        Returns:
            A decorator that registers the implementation and returns self.

        Example:
            >>> @my_function.register(from_version="1.0.0", to_version="2.0.0")
            ... def _(x):
            ...     return x + 1
        """

        def decorator(impl_fn: T) -> Self:
            setter = implement_for(
                self._impl.module_name,
                from_version,
                to_version,
                class_method=self._impl.class_method,
                compilable=self._impl._compilable,
            )
            # Use the original function name for registration
            setter.func_name = self._impl.func_name
            setter.fn = impl_fn
            implement_for._lazy_impl[self._impl.func_name].append(setter._call)
            return self

        return decorator

    def __repr__(self) -> str:
        return f"<RegisterableFunction {self._impl.func_name}>"


class implement_for:  # noqa: N801
    """A version decorator that checks version compatibility and implements functions.

    If specified module is missing or there is no fitting implementation, call of
    the decorated function will lead to the explicit error.
    In case of intersected ranges, last fitting implementation is used.

    This wrapper also works to implement different backends for a same function
    (eg. gym vs gymnasium, numpy vs jax-numpy etc).

    Args:
        module_name (str or callable): version is checked for the module with this
            name (e.g. "gym"). If a callable is provided, it should return the
            module.
        from_version: version from which implementation is compatible.
            Can be open (None).
        to_version: version from which implementation is no longer compatible.
            Can be open (None).

    Keyword Args:
        class_method (bool, optional): if ``True``, the function will be written
            as a class method. Defaults to ``False``.
        compilable (bool, optional): If ``False``, the module import happens
            only on the first call to the wrapped function. If ``True``, the
            module import happens when the wrapped function is initialized.
            Defaults to ``False``.

    Examples:
        Traditional API (requires ``# noqa: F811`` on redefinitions):

        >>> @implement_for("gym", "0.13", "0.14")
        ... def fun(self, x):
        ...     # Older gym versions will return x + 1
        ...     return x + 1
        ...
        >>> @implement_for("gym", "0.14", "0.23")
        ... def fun(self, x):  # noqa: F811
        ...     # More recent gym versions will return x + 2
        ...     return x + 2

        This indicates that the function is compatible with gym 0.13+,
        but doesn't with gym 0.14+.

        Register API (recommended, no ``# noqa`` needed):

        The decorated function has a ``.register()`` method similar to
        ``functools.singledispatch``. Use ``_`` as the function name for
        registered implementations to avoid linter warnings:

        >>> @implement_for("numpy")
        ... def process_array(arr):
        ...     '''Process array with version-specific implementation.'''
        ...     raise NotImplementedError("No matching implementation")
        ...
        >>> @process_array.register(from_version=None, to_version="2.0.0")
        ... def _(arr):
        ...     # numpy < 2.0 implementation
        ...     return arr * 2
        ...
        >>> @process_array.register(from_version="2.0.0")
        ... def _(arr):
        ...     # numpy >= 2.0 implementation
        ...     return arr * 3
    """

    # Stores pointers to fitting implementations: dict[func_name] = func_pointer
    _implementations: dict[str, implement_for] = {}
    _setters: list[implement_for] = []
    _cache_modules: dict[str, Any] = {}

    def __init__(
        self,
        module_name: str | Callable[[], Any],
        from_version: str | None = None,
        to_version: str | None = None,
        *,
        class_method: bool = False,
        compilable: bool = False,
    ):
        self.module_name = module_name
        self.from_version = from_version
        self.to_version = to_version
        self.class_method = class_method
        self._compilable = compilable
        self.fn: Callable | None = None
        self.func_name: str | None = None
        self.do_set: bool = False
        implement_for._setters.append(self)

    @staticmethod
    def check_version(
        version: str, from_version: str | None, to_version: str | None
    ) -> bool:
        """Check if a version falls within a range [from_version, to_version).

        This method uses PEP 440 compliant version comparison with proper
        handling of pre-release, development, and post-release versions.

        Args:
            version: The version string to check (e.g., "3.10", "3.10rc1", "3.10-dev").
            from_version: Lower bound (inclusive). None means no lower bound.
            to_version: Upper bound (exclusive). None means no upper bound.

        Returns:
            True if version is in the range [from_version, to_version).

        Note:
            For backward compatibility, if a version string cannot be parsed
            by the PEP 440 parser, it falls back to simple numeric extraction.
        """
        try:
            return _version_in_range(version, from_version, to_version)
        except VersionParseError:
            version_tuple = _parse_version(version)
            return (
                from_version is None or version_tuple >= _parse_version(from_version)
            ) and (to_version is None or version_tuple < _parse_version(to_version))

    @staticmethod
    def get_class_that_defined_method(f: Callable) -> Any | None:
        """Returns the class of a method, if it is defined, and None otherwise."""
        out = f.__globals__.get(f.__qualname__.split(".")[0], None)
        return out

    @classmethod
    def get_func_name(cls, fn: Callable) -> str:
        # Unwrap _RegisterableFunction to get the underlying function
        if isinstance(fn, _RegisterableFunction):
            # Use the stored func_name from the implement_for instance
            return fn._impl.func_name

        # produces a name like module.Class.method or module.function
        fn_str = str(fn).split(".")
        if fn_str[0].startswith("<bound method "):
            first = fn_str[0][len("<bound method ") :]
        elif fn_str[0].startswith("<function "):
            first = fn_str[0][len("<function ") :]
        else:
            raise RuntimeError(f"Unknown func representation {fn}")
        last = fn_str[1:]
        if last:
            first = [first]
            last[-1] = last[-1].split(" ")[0]
        else:
            last = [first.split(" ")[0]]
            first = []
        return ".".join([fn.__module__] + first + last)

    def _get_cls(self, fn: Callable) -> Any | None:
        cls = self.get_class_that_defined_method(fn)
        if cls is None:
            # class not yet defined
            return None
        if cls.__class__.__name__ == "function":
            cls = inspect.getmodule(fn)
        return cls

    def module_set(self) -> None:
        """Sets the function in its module, if it exists already."""
        if self.fn is None:
            return
        # Use self.func_name if set (for registered implementations),
        # otherwise compute from fn
        func_name = self.func_name or self.get_func_name(self.fn)
        prev_setter = type(self)._implementations.get(func_name, None)
        if prev_setter is not None:
            prev_setter.do_set = False
        type(self)._implementations[func_name] = self
        cls = self.get_class_that_defined_method(self.fn)
        if cls is not None:
            # If cls is not a class (it's a function, _RegisterableFunction, or other
            # callable), use the module instead
            if not isinstance(cls, type):
                cls = inspect.getmodule(self.fn)
        else:
            # class not yet defined
            return
        try:
            existing = getattr(cls, self.fn.__name__, None)
            delattr(cls, self.fn.__name__)
        except AttributeError:
            existing = None

        name = self.fn.__name__
        if self.class_method:
            fn = classmethod(self.fn)
        else:
            fn = self.fn

        setattr(cls, name, fn)

    @classmethod
    def import_module(cls, module_name: str | Callable[[], Any]) -> str:
        """Imports module and returns its version."""
        if not callable(module_name):
            module = cls._cache_modules.get(module_name, None)
            if module is None:
                if module_name in sys.modules:
                    sys.modules[module_name] = module = import_module(module_name)
                else:
                    cls._cache_modules[module_name] = module = import_module(
                        module_name
                    )
        else:
            module = module_name()
        return module.__version__

    _lazy_impl = collections.defaultdict(list)

    def _delazify(self, func_name: str) -> Callable | None:
        out = None
        for local_call in implement_for._lazy_impl[func_name]:
            out = local_call()
        return out

    def __call__(self, fn: T) -> T | _RegisterableFunction:
        # function names are unique
        self.func_name = self.get_func_name(fn)
        self.fn = fn
        implement_for._lazy_impl[self.func_name].append(self._call)

        if self._compilable:
            _call_fn = self._delazify(self.func_name)

            if self.class_method and _call_fn is not None:
                return classmethod(_call_fn)  # type: ignore

            result_fn = _call_fn if _call_fn is not None else fn
            return _RegisterableFunction(result_fn, self)

        @wraps(fn)
        def _lazy_call_fn(*args: Any, **kwargs: Any) -> Any:
            # first time we call the function, we also do the replacement.
            # This will cause the imports to occur only during the first call to fn
            result = self._delazify(self.func_name)
            if result is not None:
                return result(*args, **kwargs)
            return fn(*args, **kwargs)

        if self.class_method:
            return classmethod(_lazy_call_fn)  # type: ignore

        return _RegisterableFunction(_lazy_call_fn, self)

    def _check_backend_conflict(self, version: str, func_name: str) -> bool:
        """Check if there's a backend conflict and handle it."""
        if self.check_version(version, self.from_version, self.to_version):
            if VERBOSE:
                module = (
                    import_module(self.module_name)
                    if isinstance(self.module_name, str)
                    else self.module_name()
                )
                msg = (
                    f"Got multiple backends for {func_name}. "
                    f"Using last queried ({module}, version {version})."
                )
                warnings.warn(msg, stacklevel=2)
            return True
        return False

    def _handle_existing_implementation(
        self, func_name: str, implementations: dict[str, implement_for]
    ) -> Callable | None:
        """Handle the case where an implementation already exists."""
        try:
            version = self.import_module(self.module_name)
            if self._check_backend_conflict(version, func_name):
                self.do_set = True
            if not self.do_set:
                return implementations[func_name].fn
        except ModuleNotFoundError:
            return implementations[func_name].fn
        return None

    def _handle_new_implementation(self) -> bool:
        """Handle the case where this is a new implementation."""
        try:
            version = self.import_module(self.module_name)
            return self.check_version(version, self.from_version, self.to_version)
        except ModuleNotFoundError:
            return False

    def _call(self) -> Callable:
        """Handle the function call and return appropriate implementation."""
        if self.fn is None:
            raise RuntimeError("Function not set")

        fn = self.fn
        func_name = self.func_name
        if func_name is None:
            raise RuntimeError("Function name not set")

        implementations = implement_for._implementations

        @wraps(fn)
        def unsupported(*args: Any, **kwargs: Any) -> Any:
            raise ModuleNotFoundError(
                f"Supported version of '{func_name}' has not been found."
            )

        self.do_set = False
        if func_name in implementations:
            result = self._handle_existing_implementation(func_name, implementations)
            if result is not None:
                return result
        else:
            self.do_set = self._handle_new_implementation()
            if not self.do_set:
                return unsupported

        if self.do_set:
            self.module_set()
            return fn
        return unsupported

    @classmethod
    def reset(cls, setters_dict: dict[str, implement_for] | None = None) -> None:
        """Resets the setters in setter_dict.

        Args:
            setters_dict: A copy of implementations. We iterate through its values
                and call :meth:`module_set` for each.
        """
        if VERBOSE:
            logger.info("resetting implement_for")
        if setters_dict is None:
            setters_dict = copy(cls._implementations)
        for setter in setters_dict.values():
            setter.module_set()

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}(module_name={self.module_name}, "
            f"from_version={self.from_version}, to_version={self.to_version})"
        )
