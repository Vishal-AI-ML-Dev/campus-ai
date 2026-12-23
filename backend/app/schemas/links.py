"""Links typed by users. Addresses without a scheme ("github.com/me") stay valid;
schemes a browser would run or open locally are refused."""

import re
from typing import Annotated

from pydantic import AfterValidator

# Browsers ignore control characters and spaces when they read the scheme.
_IGNORED = re.compile(r"[\x00-\x20\x7f-\xa0]")
_UNSAFE = ("javascript:", "data:", "vbscript:", "file:", "blob:")


def is_unsafe_link(value: str | None) -> bool:
    return bool(value) and _IGNORED.sub("", value).lower().startswith(_UNSAFE)


def _check(value: str) -> str:
    if is_unsafe_link(value):
        raise ValueError("must be a web address")
    return value


SafeLink = Annotated[str, AfterValidator(_check)]
