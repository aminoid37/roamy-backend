"""
Provider Adapter Abstraction for External AI Receptionist (Callzen).
IMPORTANT:
- Contains ZERO guessed Callzen endpoints, headers, or payload schemas.
- Actual HTTP/WebSocket transport and HMAC signature headers will be wired
  once official Callzen API & Webhook documentation is provided.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class ProviderHealthResult:
    ok: bool
    status: str
    message: str
    missing_materials: list[str]


class ProviderNotConfiguredError(RuntimeError):
    """Raised when attempting an external provider call before official API docs/credentials."""


class AIReceptionistProviderAdapter(ABC):
    provider_name: str = "base"

    @abstractmethod
    def get_required_documentation_checklist(self) -> list[str]:
        """List official materials still required from the provider team."""

    @abstractmethod
    def test_connection(
        self,
        *,
        enabled: bool,
        api_base_url: str | None,
        auth_type: str,
        has_credentials: bool,
        has_webhook_secret: bool,
    ) -> ProviderHealthResult:
        """Validate configuration readiness without fabricating external connectivity."""

    @abstractmethod
    def create_voice_session(self, *, config_summary: dict, session_token: str) -> dict:
        """Initialize a remote voice session once provider protocol is implemented."""

    @abstractmethod
    def send_conversation_turn(
        self,
        *,
        config_summary: dict,
        session_token: str,
        external_session_id: str | None,
        user_message: str,
        context_summary: dict,
        turn_id: str | None = None,
    ) -> dict:
        """Relay a user turn to the external provider when configured & documented."""

    @abstractmethod
    def receive_provider_response(self, *, raw_payload: dict) -> dict:
        """Normalize an external provider response/event into Roamy Vibes format."""

    @abstractmethod
    def end_session(
        self,
        *,
        config_summary: dict,
        session_token: str,
        external_session_id: str | None = None,
    ) -> dict:
        """Terminate an external provider session cleanly when supported."""

    @abstractmethod
    def verify_webhook_signature(
        self, *, raw_body: bytes, headers: dict[str, str], webhook_secret: str | None
    ) -> tuple[bool, str]:
        """Verify provider webhook authenticity per official provider spec."""


class CallzenPlaceholderAdapter(AIReceptionistProviderAdapter):
    provider_name = "callzen"

    def get_required_documentation_checklist(self) -> list[str]:
        return [
            "Callzen API documentation & base URL",
            "API authentication scheme & header specification",
            "API credentials (key / token)",
            "Webhook event schemas & supported event types",
            "Webhook signature header name, signing algorithm, and signing secret",
            "Real-time voice protocol documentation (WebRTC / WebSocket / SIP)",
        ]

    def test_connection(
        self,
        *,
        enabled: bool,
        api_base_url: str | None,
        auth_type: str,
        has_credentials: bool,
        has_webhook_secret: bool,
    ) -> ProviderHealthResult:
        missing = []
        if not api_base_url:
            missing.append("API Base URL")
        if not auth_type or auth_type == "unconfigured":
            missing.append("API Authentication Type")
        if not has_credentials:
            missing.append("API Credentials")
        if not has_webhook_secret:
            missing.append("Webhook Signing Secret")

        if not enabled:
            return ProviderHealthResult(
                ok=False,
                status="DISABLED",
                message="Integration is currently disabled. Enable it after saving Callzen credentials.",
                missing_materials=missing,
            )

        if missing:
            return ProviderHealthResult(
                ok=False,
                status="NOT_CONFIGURED",
                message=f"Configuration incomplete: missing {', '.join(missing)}.",
                missing_materials=missing,
            )

        return ProviderHealthResult(
            ok=False,
            status="AWAITING_PROVIDER_DOCS",
            message=(
                "Credentials and endpoint fields are saved securely, but live connectivity cannot be tested "
                "until official Callzen health/API documentation is applied to the adapter."
            ),
            missing_materials=[
                "Official Callzen health/API endpoint specification",
                "Official Callzen authentication header contract",
            ],
        )

    def create_voice_session(self, *, config_summary: dict, session_token: str) -> dict:
        raise ProviderNotConfiguredError(
            "Callzen real-time voice protocol is not configured yet (awaiting official documentation)."
        )

    def send_conversation_turn(
        self,
        *,
        config_summary: dict,
        session_token: str,
        external_session_id: str | None,
        user_message: str,
        context_summary: dict,
        turn_id: str | None = None,
    ) -> dict:
        raise ProviderNotConfiguredError(
            "Callzen conversation turn API is not configured yet (awaiting official endpoint documentation)."
        )

    def receive_provider_response(self, *, raw_payload: dict) -> dict:
        raise ProviderNotConfiguredError(
            "Callzen response schema parser is not configured yet (awaiting official response specification)."
        )

    def end_session(
        self,
        *,
        config_summary: dict,
        session_token: str,
        external_session_id: str | None = None,
    ) -> dict:
        return {
            "ended_externally": False,
            "reason": "Provider session termination awaits official Callzen endpoint specification.",
        }

    def verify_webhook_signature(
        self,
        *,
        raw_body: bytes,
        headers: dict[str, str],
        webhook_secret: str | None,
    ) -> tuple[bool, str]:
        if not webhook_secret:
            return False, "Webhook signing secret is not configured in Super Admin settings."
        return (
            False,
            "Webhook signature verification rule is not active yet: awaiting official Callzen webhook signature header and algorithm documentation.",
        )
