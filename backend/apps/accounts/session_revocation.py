"""Sign a user out everywhere: blacklist their outstanding refresh tokens (SimpleJWT token_blacklist app)."""
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken


def revoke_refresh_tokens(user, keep_refresh: str | None = None) -> int:
    """
    Blacklist every outstanding refresh token of `user`, except the one in `keep_refresh` (that user's own current
    session, if it belongs to them). Existing access tokens stay valid until they expire (15 minutes).
    Returns how many tokens were newly blacklisted.
    """
    keep_jti = None
    if keep_refresh:
        try:
            token = RefreshToken(keep_refresh)
            if str(token.get("user_id")) == str(user.pk):
                keep_jti = token.get("jti")
        except TokenError:
            keep_jti = None
    outstanding = OutstandingToken.objects.filter(user=user)
    if keep_jti:
        outstanding = outstanding.exclude(jti=keep_jti)
    count = 0
    for row in outstanding:
        _, created = BlacklistedToken.objects.get_or_create(token=row)
        count += int(created)
    return count
