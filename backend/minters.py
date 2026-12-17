"""Real credential minters (behind CredentialMinter), with fakes for tests. No network happens in this module
except in the two classes marked `pragma: no cover`, which are exercised by hand against test accounts.

Design: /home/claude research report "giving the desktop app short-lived provider credentials".

Notes for the app (the client):
- Deepgram: send the token as `Authorization: Bearer <token>`; open at most ONE listen socket and ONE speak
  socket per lease; always add `mip_opt_out=true` to every request (zero retention). The socket outlives the token.
- Anthropic: exchange the JWT yourself at the Anthropic token endpoint (grant type jwt-bearer) with the
  federation_rule_id, organization_id and workspace_id returned here, then call Claude directly. Our server never
  sees Claude traffic. The assertion can be exchanged once.
- Renew the lease about a minute before it ends, only while the session is live.
"""

import json
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Protocol

from .config import ConfigError, Settings
from .credentials import CredentialMinter, LeaseRequest, ProviderCredentials
from .jwt_signer import JwtSigner, LocalKeySigner

DEEPGRAM_NOTES = {"auth_header": "Bearer", "mip_opt_out": True, "max_sockets": {"listen": 1, "speak": 1}}
BEDROCK_MODEL_IDS = ("anthropic.claude-opus-5-5", "anthropic.claude-haiku-5-5")
BEDROCK_SESSION_SECONDS = 900  # the AWS minimum


# ---- Deepgram ---------------------------------------------------------------------------------------------

class DeepgramGrants(Protocol):
    def grant(self, ttl_seconds: int) -> str:
        """A temporary Deepgram token that lives ttl_seconds."""
        ...


class FakeDeepgramGrants:
    def __init__(self):
        self.calls: list[int] = []

    def grant(self, ttl_seconds: int) -> str:
        self.calls.append(ttl_seconds)
        return f"dg-temp-{len(self.calls)}"


class HttpDeepgramGrants:  # pragma: no cover - needs a Deepgram account
    def __init__(self, member_key: str):
        if not member_key:
            raise ConfigError("Set DEEPGRAM_MEMBER_KEY (a Deepgram key with Member permissions).")
        self._key = member_key

    def grant(self, ttl_seconds: int) -> str:
        import requests
        r = requests.post("https://api.deepgram.com/v1/auth/grant", json={"ttl_seconds": ttl_seconds},
                          headers={"Authorization": f"Token {self._key}"}, timeout=10)
        r.raise_for_status()
        return r.json()["access_token"]


def _deepgram_part(grants: DeepgramGrants, req: LeaseRequest) -> ProviderCredentials:
    ttl = req.deepgram_ttl_seconds
    return ProviderCredentials("deepgram", grants.grant(ttl), ttl, dict(DEEPGRAM_NOTES))


# ---- Anthropic: Workload Identity Federation, with us as the OIDC issuer ------------------------------------

@dataclass(frozen=True)
class Workspace:
    rule_id: str         # the federation rule for this workspace (fdrl_...)
    workspace_id: str


def parse_workspaces(spec: str) -> list[Workspace]:
    out = []
    for item in filter(None, (x.strip() for x in spec.split(","))):
        rule, _, ws = item.partition(":")
        if not rule or not ws:
            raise ConfigError("TRUEAI_ANTHROPIC_WORKSPACES must look like rule_id:workspace_id,rule_id:workspace_id")
        out.append(Workspace(rule, ws))
    if not out:
        raise ConfigError("Set TRUEAI_ANTHROPIC_WORKSPACES (at least one rule_id:workspace_id).")
    return out


@dataclass
class WifMinter:
    """JWT for Anthropic + a Deepgram grant. The JWT is the only thing Anthropic needs from us."""
    signer: JwtSigner
    deepgram: DeepgramGrants
    issuer: str
    audience: str
    organization_id: str
    workspaces: list[Workspace]
    shards: int = field(init=False)

    def __post_init__(self):
        self.shards = len(self.workspaces)

    def mint(self, req: LeaseRequest) -> list[ProviderCredentials]:
        ws = self.workspaces[req.shard % self.shards]
        claims = {"iss": self.issuer, "aud": self.audience, "sub": f"user:{req.account_id}",
                  "iat": int(req.now.timestamp()),
                  "exp": int((req.now + timedelta(seconds=req.lease_seconds)).timestamp()),
                  "jti": uuid.uuid4().hex, "shard": f"{req.shard % self.shards:02d}"}
        anthropic = ProviderCredentials("anthropic", self.signer.sign(claims), req.lease_seconds, {
            "mechanism": "workload_identity_federation", "federation_rule_id": ws.rule_id,
            "organization_id": self.organization_id, "workspace_id": ws.workspace_id,
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer"})
        return [_deepgram_part(self.deepgram, req), anthropic]


# ---- Amazon Bedrock: fallback if Anthropic does not approve on-device WIF ----------------------------------------

class StsClient(Protocol):
    def assume_role(self, *, role_arn: str, session_name: str, policy: str, duration_seconds: int,
                    tags: dict[str, str], source_identity: str) -> dict:
        """Returns {"access_key_id", "secret_access_key", "session_token"}."""
        ...


class FakeStsClient:
    def __init__(self):
        self.calls: list[dict] = []

    def assume_role(self, **kw) -> dict:
        self.calls.append(kw)
        return {"access_key_id": "ASIAFAKE", "secret_access_key": "fake-secret", "session_token": "fake-session"}


def bedrock_policy(model_ids=BEDROCK_MODEL_IDS, account_id: str = "*") -> str:
    """Inline session policy: streaming invoke on the two models and nothing else (AWS caps it at 2,048 chars).
    Resources are foundation models in any region plus the inference profiles that front them, in our own
    account only (the account of the role being assumed)."""
    resources = [f"arn:aws:bedrock:*::foundation-model/{m}" for m in model_ids]
    resources += [f"arn:aws:bedrock:*:{account_id}:inference-profile/*{m}" for m in model_ids]
    return json.dumps({"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Action": ["bedrock:InvokeModelWithResponseStream"], "Resource": resources}]},
        separators=(",", ":"))


@dataclass
class BedrockMinter:
    sts: StsClient
    deepgram: DeepgramGrants
    role_arn: str
    shards: int = 1

    def mint(self, req: LeaseRequest) -> list[ProviderCredentials]:
        # SourceIdentity and RoleSessionName allow only [\w+=,.@-]: "user:<id>" would be refused by STS.
        account = self.role_arn.split(":")[4] if self.role_arn.count(":") >= 5 else "*"
        c = self.sts.assume_role(role_arn=self.role_arn, session_name=f"u-{req.account_id}"[:64],
                                 policy=bedrock_policy(account_id=account or "*"),
                                 duration_seconds=BEDROCK_SESSION_SECONDS,
                                 tags={"user_id": req.account_id}, source_identity=f"user-{req.account_id}")
        bedrock = ProviderCredentials("bedrock", c["session_token"], BEDROCK_SESSION_SECONDS, {
            "mechanism": "aws_sts", "access_key_id": c["access_key_id"], "secret_access_key": c["secret_access_key"],
            "models": list(BEDROCK_MODEL_IDS)})
        return [_deepgram_part(self.deepgram, req), bedrock]


# TODO(human): a Boto3StsClient implementing StsClient (boto3 is Apache-2.0) once the fallback is needed.


def build_minter(s: Settings) -> tuple[CredentialMinter, JwtSigner | None]:  # pragma: no cover - wiring from env
    deepgram = HttpDeepgramGrants(s.deepgram_member_key)
    if s.credential_mode == "wif":
        if not (s.oidc_issuer and s.oidc_audience and s.anthropic_org_id and s.oidc_signing_key_pem):
            raise ConfigError("WIF needs TRUEAI_OIDC_ISSUER, TRUEAI_OIDC_AUDIENCE, TRUEAI_ANTHROPIC_ORG_ID and "
                              "TRUEAI_OIDC_SIGNING_KEY_PEM (a KMS signer replaces the PEM in production).")
        signer = LocalKeySigner.from_pem(s.oidc_signing_key_pem)
        return WifMinter(signer, deepgram, s.oidc_issuer, s.oidc_audience, s.anthropic_org_id,
                         parse_workspaces(s.anthropic_workspaces)), signer
    raise ConfigError("Set TRUEAI_CREDENTIAL_MODE to wif. (bedrock needs a Boto3StsClient first.)")
