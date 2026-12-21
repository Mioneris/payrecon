"""Client secrets of payments."""

import secrets
from typing import Final

# 32 random bytes: 43 characters of URL-safe base64, under the column's 64.
_SECRET_BYTES: Final = 32


class TokenClientSecrets:
    def new(self) -> str:
        return secrets.token_urlsafe(_SECRET_BYTES)
