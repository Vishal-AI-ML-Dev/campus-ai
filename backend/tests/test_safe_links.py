"""Milestone 2 (L2): links a browser would run are refused when they are saved."""

import pytest
from pydantic import ValidationError

from app import schemas

BAD = ["javascript:alert(1)", " JavaScript:alert(1)", "java\nscript:alert(1)", "data:text/html,x", "vbscript:x", "file:///c:/x"]
GOOD = ["https://x.dev/a", "http://x.dev", "github.com/me/project", "x.dev/?next=javascript:1", None]


@pytest.mark.parametrize("value", BAD)
def test_unsafe_links_are_refused(value):
    for model, field, extra in ((schemas.SkillCreate, "evidence_url", {"name": "Py"}),
                                (schemas.SubmissionCreate, "link", {}),
                                (schemas.ProjectCreate, "repo_url", {"title": "P"})):
        with pytest.raises(ValidationError):
            model(**extra, **{field: value})


@pytest.mark.parametrize("value", GOOD)
def test_ordinary_links_are_unchanged(value):
    assert schemas.SubmissionCreate(link=value).link == value
