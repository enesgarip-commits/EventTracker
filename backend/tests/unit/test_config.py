"""Settings refuse to load with a missing, short or publicly known JWT secret."""

import pytest
from pydantic import ValidationError

from app.config import Settings

GOOD_SECRET = "x" * 32


@pytest.mark.parametrize(
    "secret",
    [
        "",
        "x" * 31,
        "dev-only-secret-change-me-in-your-env-file",
        "change-me-to-a-long-random-string",
    ],
    ids=["empty", "short", "old-default", "env-example-placeholder"],
)
def test_rejects_insecure_secret(secret):
    with pytest.raises(ValidationError, match="JWT_SECRET is missing or insecure"):
        Settings(_env_file=None, jwt_secret=secret)


def test_accepts_long_random_secret():
    assert Settings(_env_file=None, jwt_secret=GOOD_SECRET).jwt_secret == GOOD_SECRET
