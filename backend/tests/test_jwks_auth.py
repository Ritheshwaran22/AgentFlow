from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.api.agent import get_agent_service
from app.core.auth import _get_jwk_client
from app.core.config import settings
from app.db.session import get_db
from app.main import app
from app.models.customer import Customer
from app.models.order import Order, OrderStatus
from app.services.agent_service import AgentOrchestrationService


def _generate_rsa_key_and_jwk(kid: str) -> tuple[Any, dict[str, Any], str]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk_dict = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    jwk_dict["kid"] = kid
    jwk_dict["use"] = "sig"
    jwk_dict["alg"] = "RS256"
    pub_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return private_key, jwk_dict, pub_pem


class _LocalJWKSState:
    def __init__(self, initial_keys: list[dict[str, Any]]) -> None:
        self.lock = threading.Lock()
        self.keys = list(initial_keys)
        self.request_count = 0

    def set_keys(self, new_keys: list[dict[str, Any]]) -> None:
        with self.lock:
            self.keys = list(new_keys)


def _start_jwks_server(state: _LocalJWKSState) -> tuple[HTTPServer, str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/.well-known/jwks.json":
                self.send_response(404)
                self.end_headers()
                return
            with state.lock:
                state.request_count += 1
                payload = json.dumps({"keys": state.keys}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}/.well-known/jwks.json"


def _sign_token(
    private_key: Any,
    *,
    kid: str,
    sub: str,
    roles: list[str],
    customer_id: str | None = None,
    issuer: str = "https://mock-idp.agentcore.local",
    audience: str = "agentcore-api",
    exp_offset: int = 300,
    nbf_offset: int | None = None,
) -> str:
    now_ts = int(time.time())
    payload: dict[str, Any] = {
        "sub": sub,
        "roles": roles,
        "iss": issuer,
        "aud": audience,
        "iat": now_ts,
        "exp": now_ts + exp_offset,
    }
    if nbf_offset is not None:
        payload["nbf"] = now_ts + nbf_offset
    if customer_id is not None:
        payload["customer_id"] = customer_id
    return jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": kid})


@pytest.fixture()
def jwks_env(db_session_factory, tmp_path: Path, monkeypatch):
    _get_jwk_client.cache_clear()
    priv_1, jwk_1, pub_pem_1 = _generate_rsa_key_and_jwk("kid-1")
    priv_2, jwk_2, _ = _generate_rsa_key_and_jwk("kid-2")
    priv_rogue, _, _ = _generate_rsa_key_and_jwk("kid-rogue")

    jwks_state = _LocalJWKSState([jwk_1])
    server, jwks_url = _start_jwks_server(jwks_state)

    issuer = "https://mock-idp.agentcore.local"
    audience = "agentcore-api"
    monkeypatch.setattr(settings, "auth_mode", "oidc_jwt")
    monkeypatch.setattr(settings, "oidc_issuer", issuer)
    monkeypatch.setattr(settings, "oidc_audience", audience)
    monkeypatch.setattr(settings, "oidc_jwks_url", jwks_url)
    monkeypatch.setattr(settings, "oidc_public_key_pem", None)
    monkeypatch.setattr(settings, "oidc_jwt_secret", None)
    monkeypatch.setattr(settings, "oidc_algorithms", "RS256,ES256,HS256")
    monkeypatch.setattr(
        settings, "checkpoint_db_path", str(tmp_path / "jwks_lifespan.sqlite")
    )

    service = AgentOrchestrationService(
        session_factory=db_session_factory,
        checkpoint_db_path=str(tmp_path / "jwks_agent.sqlite"),
        app_settings=settings,
    )

    def override_get_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_agent_service] = lambda: service

    now = datetime.now(timezone.utc)
    with db_session_factory() as db:
        c1 = Customer(email="alice.jwks@example.com", full_name="Alice JWKS")
        c2 = Customer(email="bob.jwks@example.com", full_name="Bob JWKS")
        db.add_all([c1, c2])
        db.flush()
        o1 = Order(
            order_number="AC-JWKS-1",
            customer_id=c1.id,
            item_name="Keyboard",
            amount=Decimal("800.00"),
            currency="INR",
            status=OrderStatus.DELIVERED,
            delivered_at=now - timedelta(days=1),
        )
        o2 = Order(
            order_number="AC-JWKS-2",
            customer_id=c2.id,
            item_name="Mouse",
            amount=Decimal("600.00"),
            currency="INR",
            status=OrderStatus.DELIVERED,
            delivered_at=now - timedelta(days=1),
        )
        db.add_all([o1, o2])
        db.commit()
        cust_ids = (c1.id, c2.id)

    try:
        with TestClient(app) as test_client:
            yield {
                "client": test_client,
                "state": jwks_state,
                "priv_1": priv_1,
                "priv_2": priv_2,
                "jwk_1": jwk_1,
                "jwk_2": jwk_2,
                "pub_pem_1": pub_pem_1,
                "priv_rogue": priv_rogue,
                "c1_id": cust_ids[0],
                "c2_id": cust_ids[1],
                "issuer": issuer,
                "audience": audience,
            }
    finally:
        app.dependency_overrides.clear()
        service.close()
        server.shutdown()
        server.server_close()
        _get_jwk_client.cache_clear()


def test_jwks_validation_rotation_and_rejection_controls(jwks_env):
    client: TestClient = jwks_env["client"]
    c1_id = jwks_env["c1_id"]
    c2_id = jwks_env["c2_id"]

    # 1. Valid customer token signed with kid-1 succeeds and scopes ownership
    tok_c1_k1 = _sign_token(
        jwks_env["priv_1"],
        kid="kid-1",
        sub=c1_id,
        roles=["customer"],
        customer_id=c1_id,
    )
    assert (
        client.get(
            f"/api/v1/orders?customer_id={c1_id}",
            headers={"Authorization": f"Bearer {tok_c1_k1}"},
        ).status_code
        == 200
    )
    # Cross-customer order access rejected
    assert (
        client.get(
            f"/api/v1/orders?customer_id={c2_id}",
            headers={"Authorization": f"Bearer {tok_c1_k1}"},
        ).status_code
        == 403
    )
    # Reviewer operations rejected for customer role
    assert (
        client.get(
            "/api/v1/agent/reviewer/me",
            headers={"Authorization": f"Bearer {tok_c1_k1}"},
        ).status_code
        == 403
    )

    # 2. Reviewer role claim verified via JWKS
    tok_rev_k1 = _sign_token(
        jwks_env["priv_1"],
        kid="kid-1",
        sub="ops-jwks-1",
        roles=["reviewer"],
    )
    rev_res = client.get(
        "/api/v1/agent/reviewer/me",
        headers={"Authorization": f"Bearer {tok_rev_k1}"},
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["reviewer_id"] == "ops-jwks-1"

    # 3. JWKS key rotation: publish kid-2 alongside kid-1 while cache is warm
    jwks_env["state"].set_keys([jwks_env["jwk_1"], jwks_env["jwk_2"]])
    tok_c1_k2 = _sign_token(
        jwks_env["priv_2"],
        kid="kid-2",
        sub=c1_id,
        roles=["customer"],
        customer_id=c1_id,
    )
    rotated_res = client.get(
        f"/api/v1/customers/{c1_id}",
        headers={"Authorization": f"Bearer {tok_c1_k2}"},
    )
    assert rotated_res.status_code == 200
    assert jwks_env["state"].request_count >= 2

    # 4. Retire kid-1 completely -> old key must now fail verification after refresh
    jwks_env["state"].set_keys([jwks_env["jwk_2"]])
    _get_jwk_client.cache_clear()
    retired_res = client.get(
        f"/api/v1/customers/{c1_id}",
        headers={"Authorization": f"Bearer {tok_c1_k1}"},
    )
    assert retired_res.status_code == 401

    # 5. Unknown kid rejected
    tok_rogue = _sign_token(
        jwks_env["priv_rogue"],
        kid="kid-rogue",
        sub=c1_id,
        roles=["customer"],
        customer_id=c1_id,
    )
    assert (
        client.get(
            f"/api/v1/customers/{c1_id}",
            headers={"Authorization": f"Bearer {tok_rogue}"},
        ).status_code
        == 401
    )

    # 6. Immature nbf (in future) rejected
    tok_future_nbf = _sign_token(
        jwks_env["priv_2"],
        kid="kid-2",
        sub=c1_id,
        roles=["customer"],
        customer_id=c1_id,
        nbf_offset=120,
    )
    assert (
        client.get(
            f"/api/v1/customers/{c1_id}",
            headers={"Authorization": f"Bearer {tok_future_nbf}"},
        ).status_code
        == 401
    )

    # 7. Algorithm confusion attack (raw HS256 signed with RSA public PEM against JWKS) rejected
    import base64
    import hashlib
    import hmac as stdlib_hmac

    b64u = lambda raw: base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    h_part = b64u(json.dumps({"alg": "HS256", "typ": "JWT", "kid": "kid-1"}).encode("utf-8"))
    p_part = b64u(
        json.dumps(
            {
                "sub": c1_id,
                "roles": ["reviewer"],
                "iss": jwks_env["issuer"],
                "aud": jwks_env["audience"],
                "exp": int(time.time()) + 300,
            }
        ).encode("utf-8")
    )
    signing_input = f"{h_part}.{p_part}".encode("ascii")
    sig_part = b64u(
        stdlib_hmac.new(
            jwks_env["pub_pem_1"].encode("utf-8"), signing_input, hashlib.sha256
        ).digest()
    )
    tok_alg_confusion = f"{h_part}.{p_part}.{sig_part}"
    assert (
        client.get(
            "/api/v1/agent/reviewer/me",
            headers={"Authorization": f"Bearer {tok_alg_confusion}"},
        ).status_code
        == 401
    )

    # 8. Expired token rejected via JWKS
    tok_expired = _sign_token(
        jwks_env["priv_2"],
        kid="kid-2",
        sub=c1_id,
        roles=["customer"],
        customer_id=c1_id,
        exp_offset=-60,
    )
    assert (
        client.get(
            f"/api/v1/customers/{c1_id}",
            headers={"Authorization": f"Bearer {tok_expired}"},
        ).status_code
        == 401
    )
