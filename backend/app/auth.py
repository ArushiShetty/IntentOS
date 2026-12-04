"""Authentication, local JWKS JWT verification, and workspace membership checks."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from fastapi import Header, HTTPException, status

DEV_AUTH_SECRET_DEFAULT = 'intentos-local-dev-secret-change-in-prod'

_AUTH_CLIENT = httpx.Client(
    timeout=5.0,
    limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
)
_JWKS_CLIENTS: dict[str, jwt.PyJWKClient] = {}


@dataclass(frozen=True)
class ActorContext:
    user_id: str
    email: str
    name: str
    workspace_id: str
    workspace_name: str
    role: str
    auth_mode: str


def is_production_mode() -> bool:
    return os.getenv('APP_ENV', 'development').strip().lower() == 'production'


def is_dev_auth_enabled() -> bool:
    if is_production_mode():
        return False
    supabase_configured = bool(
        (os.getenv('SUPABASE_URL') or '').strip() and (os.getenv('SUPABASE_PUBLISHABLE_KEY') or '').strip()
    )
    flag = os.getenv('DEV_AUTH_MODE', 'true').strip().lower() == 'true'
    return flag and not supabase_configured


def _dev_secret() -> bytes:
    return (os.getenv('DEV_AUTH_SECRET') or DEV_AUTH_SECRET_DEFAULT).encode('utf-8')


def issue_dev_token(user_id: str, workspace_id: str, ttl_seconds: int = 86400) -> str:
    """Issue a signed HMAC-SHA256 token for local dev-mode authentication."""
    payload = {
        'sub': user_id,
        'workspace_id': workspace_id,
        'exp': int(time.time()) + ttl_seconds,
    }
    encoded = base64.urlsafe_b64encode(json.dumps(payload, separators=(',', ':')).encode('utf-8')).decode('ascii')
    sig = hmac.new(_dev_secret(), encoded.encode('ascii'), hashlib.sha256).hexdigest()
    return f'dev.{encoded}.{sig}'


def _verify_dev_token(token: str) -> tuple[str, str | None]:
    parts = token.split('.')
    if len(parts) != 3 or parts[0] != 'dev':
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Invalid dev token format.')
    _, encoded, sig = parts
    expected_sig = hmac.new(_dev_secret(), encoded.encode('ascii'), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Invalid token signature.')
    try:
        padded = encoded + '=' * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode('ascii')).decode('utf-8'))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Malformed token payload.') from exc
    if int(payload.get('exp', 0)) < int(time.time()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Session token expired.')
    user_id = payload.get('sub')
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Token missing subject.')
    return str(user_id), payload.get('workspace_id')


def _get_jwks_client(supabase_url: str) -> jwt.PyJWKClient:
    client = _JWKS_CLIENTS.get(supabase_url)
    if client is None:
        client = jwt.PyJWKClient(
            f'{supabase_url}/auth/v1/.well-known/jwks.json',
            cache_jwk_set=True,
            lifespan=3600,
            timeout=5,
        )
        _JWKS_CLIENTS[supabase_url] = client
    return client


def _verify_supabase_token(token: str) -> tuple[str, str, str]:
    """Verify Supabase JWT locally via cached JWKS; fallback to pooled /auth/v1/user if needed."""
    supabase_url = (os.getenv('SUPABASE_URL') or '').strip().rstrip('/')
    anon_key = (os.getenv('SUPABASE_PUBLISHABLE_KEY') or '').strip()
    if not supabase_url or not anon_key:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail='Supabase auth not configured.')

    try:
        header = jwt.get_unverified_header(token)
        alg = str(header.get('alg') or 'ES256')
        if alg in ('ES256', 'RS256', 'EdDSA'):
            signing_key = _get_jwks_client(supabase_url).get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                audience='authenticated',
                issuer=f'{supabase_url}/auth/v1',
                leeway=30,
            )
            user_id = str(claims.get('sub') or '')
            if not user_id:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Token missing subject.')
            email = str(claims.get('email') or '')
            meta = claims.get('user_metadata') or {}
            name = str(meta.get('name') or email or user_id)
            return user_id, email, name
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Session expired. Please sign in again.') from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Invalid authentication token.') from exc
    except HTTPException:
        raise
    except Exception:
        # Fall back to pooled /auth/v1/user only if JWKS lookup itself failed
        pass

    try:
        resp = _AUTH_CLIENT.get(
            f'{supabase_url}/auth/v1/user',
            headers={'Authorization': f'Bearer {token}', 'apikey': anon_key},
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail='Auth provider unreachable.') from exc
    if resp.status_code != 200:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Invalid or expired Supabase token.')
    data = resp.json()
    user_id = data.get('id')
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Supabase user missing ID.')
    email = str(data.get('email') or '')
    meta = data.get('user_metadata') or {}
    name = str(meta.get('name') or email or user_id)
    return str(user_id), email, name


def authenticate_request(
    repo: Any,
    authorization: str | None = Header(default=None),
    x_workspace_id: str | None = Header(default=None),
) -> ActorContext:
    """Verify bearer token and resolve fresh workspace membership + role from DB."""
    if not authorization or not authorization.lower().startswith('bearer '):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Authentication required.')
    token = authorization.split(' ', 1)[1].strip()
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Empty bearer token.')

    token_email = ''
    token_name = ''
    if token.startswith('dev.'):
        if not is_dev_auth_enabled():
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Dev tokens disabled.')
        user_id, token_workspace = _verify_dev_token(token)
        requested_ws = x_workspace_id or token_workspace
        auth_mode = 'dev_fallback'
    else:
        user_id, token_email, token_name = _verify_supabase_token(token)
        requested_ws = x_workspace_id
        auth_mode = 'supabase_jwt'

    membership = repo.get_user_membership(user_id, requested_ws)
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Forbidden: user is not a member of the requested workspace.',
        )

    return ActorContext(
        user_id=membership['id'],
        email=membership['email'] or token_email,
        name=membership['name'] or token_name,
        workspace_id=membership['workspace_id'],
        workspace_name=membership['workspace_name'],
        role=membership['role'],
        auth_mode=auth_mode,
    )


def require_write_role(actor: ActorContext) -> None:
    """Deny mutations for viewer role."""
    if actor.role not in ('operator', 'admin'):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f'Role "{actor.role}" is read-only and cannot perform ticket or workflow write actions.',
        )
