"""Validate Cognito access tokens for API requests."""
import os
from functools import lru_cache

import jwt
from jwt import PyJWKClient
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed


class CognitoPrincipal:
    def __init__(self, claims):
        self.pk = claims["sub"]
        self.username = claims.get("username", self.pk)
        self.email = claims.get("email", "")
        self.is_authenticated = True
        self.is_active = True


@lru_cache(maxsize=4)
def _jwks_client(issuer):
    return PyJWKClient(f"{issuer}/.well-known/jwks.json", cache_keys=True)


class CognitoAccessTokenAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return "Bearer"

    def authenticate(self, request):
        header = request.headers.get("Authorization", "")
        if not header:
            return None
        parts = header.split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise AuthenticationFailed("Use a Bearer access token.")
        region = os.environ.get("AWS_REGION", "ap-south-1")
        pool_id = os.environ.get("COGNITO_USER_POOL_ID")
        client_id = os.environ.get("COGNITO_APP_CLIENT_ID")
        if not pool_id or not client_id:
            raise AuthenticationFailed("Authentication is not configured.")
        issuer = f"https://cognito-idp.{region}.amazonaws.com/{pool_id}"
        try:
            key = _jwks_client(issuer).get_signing_key_from_jwt(parts[1]).key
            claims = jwt.decode(parts[1], key, algorithms=["RS256"], issuer=issuer,
                                options={"verify_aud": False, "require": ["exp", "iat", "sub", "token_use", "client_id"]})
        except Exception as exc:
            raise AuthenticationFailed("The access token is invalid or expired.") from exc
        if claims.get("token_use") != "access" or claims.get("client_id") != client_id:
            raise AuthenticationFailed("Use a valid Rakshak access token.")
        return CognitoPrincipal(claims), claims

