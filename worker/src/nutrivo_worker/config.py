"""Worker settings, read once from the environment. Names follow config/secrets.yaml; values come from Infisical
(scripts/env/run.sh) or the platform, never from files in the repository. Secrets are SecretStr, so a repr or a log
line never shows them."""
from __future__ import annotations

import os
import urllib.parse
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

WORKER_ROOT = Path(__file__).resolve().parents[2]

Env = Literal["local", "dev", "ci", "staging", "prod"]
ModelsMode = Literal["live", "record", "replay"]
ModelClass = Literal["judgement", "triage", "extraction"]
EmailMode = Literal["ses", "mailpit"]
ScanMode = Literal["clamav", "eicar_only"]

DEPLOYED: tuple[Env, ...] = ("staging", "prod")


LANGFUSE_EU_HOST = "cloud.langfuse.com"


class ConfigError(ValueError):
    """The environment is incomplete or unsafe: the worker refuses to start."""


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    env: Env = "local"
    release: str = "dev"
    database_url: SecretStr | None = None

    # Job loop (docs/18): 5 attempts, a job running for over 15 min is stale, bounded concurrency per kind.
    max_attempts: int = Field(5, ge=1)
    stale_after_s: int = Field(15 * 60, ge=60)
    read_vt_s: int = Field(30, ge=5)
    poll_interval_s: float = Field(1.0, gt=0)
    backoff_base_s: int = Field(10, ge=1)
    backoff_cap_s: int = Field(15 * 60, ge=1)
    concurrency: int = Field(1, ge=1)
    heartbeat_every_s: int = 60
    reap_every_s: int = 300
    # Incident #667 (docs/18): a job queued for over lost_after_s with no message in its queue is re-sent by the
    # reaper pass, at most max_resends times; lost once more, it fails with the reason code job_lost.
    lost_after_s: int = Field(5 * 60, ge=60)
    max_resends: int = Field(3, ge=1)

    # Supabase Storage for the content tooling (the 'sources' bucket); service role, worker only.
    supabase_url: str | None = None
    supabase_service_role_key: SecretStr | None = None
    # O03: one archive per export, uploaded in one request; hosted Supabase's default object limit is 50 MB.
    export_max_bytes: int = Field(50 * 1024 * 1024, ge=1)

    # Sentry (docs/17)
    sentry_dsn: SecretStr | None = None

    # Langfuse EU (docs/17, D-17): OTLP export through the Langfuse Python SDK. Staging and prod refuse any other host.
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"
    # LANGFUSE_SAMPLE_RATE: the share of the job loop's traces kept (`nutrivo work` only; every other command keeps all),
    # decided per trace id, so a job's retries share the decision. Refused below 1.0 in prod.
    langfuse_sample_rate: float = Field(1.0, ge=0.0, le=1.0)

    # Models (docs/07, D-11). Ids live in configuration only.
    models_mode: ModelsMode = "live"
    cassette_dir: Path = WORKER_ROOT / "tests" / "cassettes"
    prompts_dir: Path = WORKER_ROOT / "prompts"
    aws_region: str | None = None
    bedrock_models: dict[ModelClass, str] = Field(default_factory=dict)
    anthropic_api_key: SecretStr | None = None
    anthropic_models: dict[ModelClass, str] = Field(default_factory=dict)
    model_timeout_s: float = 120.0
    model_max_retries: int = 2

    # Email (D-16): SES eu-central-1 in staging and prod, Mailpit everywhere else, so no other environment can reach
    # a real inbox. APP_BASE_URL builds the links in emails. What SES needs is checked when the mailer is built, so a
    # missing sender address fails the notify jobs visibly instead of stopping every other kind.
    email_mode_override: EmailMode | None = None
    ses_from_address: str | None = None
    mailpit_url: str = "http://127.0.0.1:54324"
    app_base_url: str | None = None

    # Stripe (D-18): billing_sync and billing_reconcile read subscriptions (T-702); recipe_overage sets the recipe add-on
    # and dunning retries an invoice (T-704), each with an Idempotency-Key. Nothing else is written to Stripe.
    # Test keys only until gate G8 (T-705): a live key is refused outside prod.
    stripe_secret_key: SecretStr | None = None

    # Malware scan of supplier uploads (H03, docs/09): ClamAV's clamscan in the worker image, no outside service.
    # 'eicar_only' flags only the EICAR test file and passes everything else; it exists for CI's end-to-end run, whose
    # worker has no ClamAV, and is refused in staging and prod. CI defaults to it, every other environment to clamav.
    scan_mode: ScanMode = "clamav"
    clamscan_path: str = "clamscan"
    scan_timeout_s: int = Field(300, ge=10)

    @model_validator(mode="after")
    def _real_scanner_when_deployed(self) -> Settings:
        if self.env in DEPLOYED and self.scan_mode != "clamav":
            raise ConfigError(f"SCAN_MODE={self.scan_mode} is refused in {self.env}: deployed workers scan with ClamAV")
        return self

    @model_validator(mode="after")
    def _email_matches_env(self) -> Settings:
        if self.email_mode_override and self.email_mode_override != self.email_mode_for_env:
            raise ConfigError(f"EMAIL_MODE={self.email_mode_override} is refused in {self.env}: "
                              f"staging and prod send through SES, every other environment through Mailpit")
        return self

    @model_validator(mode="after")
    def _no_anthropic_api_when_deployed(self) -> Settings:
        # D-11: the Anthropic API offers no EU processing, so its key and model ids stay in dev.
        if self.env in DEPLOYED and (self.anthropic_api_key or self.anthropic_models):
            raise ConfigError(f"the Anthropic API is refused in {self.env} (D-11): unset ANTHROPIC_API_KEY and "
                              f"ANTHROPIC_MODEL_*")
        return self

    @model_validator(mode="after")
    def _every_model_call_traced_in_prod(self) -> Settings:
        # docs/17: every production model call can be explained later, so prod never samples its Langfuse traces.
        if self.env == "prod" and self.langfuse_sample_rate < 1.0:
            raise ConfigError(f"LANGFUSE_SAMPLE_RATE={self.langfuse_sample_rate} is refused in prod: every production "
                              f"model call is traced (docs/17)")
        return self

    @model_validator(mode="after")
    def _langfuse_eu_cloud_when_deployed(self) -> Settings:
        # D-17: deployed workers trace only to Langfuse's EU cloud, never its US or another region.
        url = urllib.parse.urlparse(self.langfuse_base_url)
        if self.env in ("staging", "prod") and (url.scheme != "https" or url.hostname != LANGFUSE_EU_HOST):
            raise ConfigError(f"LANGFUSE_BASE_URL is refused in {self.env}: it must be https://{LANGFUSE_EU_HOST} "
                              f"(Langfuse EU cloud, D-17)")
        return self

    @model_validator(mode="after")
    def _stripe_test_mode_outside_prod(self) -> Settings:
        key = self.stripe_secret_key.get_secret_value() if self.stripe_secret_key else ""
        if self.env != "prod" and key.startswith(("sk_live_", "rk_live_")):
            raise ConfigError(f"a live Stripe key is refused in {self.env}: Stripe stays in test mode (gate G8)")
        return self

    @property
    def email_mode_for_env(self) -> EmailMode:
        return "ses" if self.env in DEPLOYED else "mailpit"

    @property
    def email_mode(self) -> EmailMode:
        return self.email_mode_override or self.email_mode_for_env

    @field_validator("bedrock_models")
    @classmethod
    def _eu_profiles_only(cls, v: dict[str, str]) -> dict[str, str]:
        # docs/14 §1: geo and global profiles route outside the EU; only eu.* profiles or in-Region ids are allowed.
        for cls_, model in v.items():
            if model.startswith(("global.", "us.", "apac.", "us-gov.")):
                raise ConfigError(f"BEDROCK_MODEL_{cls_.upper()} uses a non-EU inference profile")
        return v

    @property
    def langfuse_enabled(self) -> bool:
        return bool(self.langfuse_public_key and self.langfuse_secret_key)

    @property
    def traces_sample_rate(self) -> float:
        return 0.2 if self.env == "prod" else 1.0

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Settings:
        e = os.environ if environ is None else environ

        def get(name: str) -> str | None:
            value = (e.get(name) or "").strip()
            return value or None

        def secret(name: str) -> SecretStr | None:
            value = get(name)
            return SecretStr(value) if value else None

        def models(prefix: str) -> dict[str, str]:
            out = {c: get(f"{prefix}{c.upper()}") for c in ("judgement", "triage", "extraction")}
            return {k: v for k, v in out.items() if v}

        env = get("NUTRIVO_ENV") or "local"
        if env in DEPLOYED:
            # D-11: any ANTHROPIC_MODEL_* name, not only the three classes read below, and names only, never values.
            refused = sorted(n for n in e if (n == "ANTHROPIC_API_KEY" or n.startswith("ANTHROPIC_MODEL_")) and get(n))
            if refused:
                raise ConfigError(f"the Anthropic API is refused in {env} (D-11): unset {', '.join(refused)}")
        mode = get("MODELS_MODE") or ("replay" if env == "ci" else "live")
        values: dict = {
            "env": env,
            "release": get("NUTRIVO_RELEASE") or get("RENDER_GIT_COMMIT") or "dev",
            "database_url": secret("DATABASE_URL"),
            "supabase_url": get("SUPABASE_URL"),
            "supabase_service_role_key": secret("SUPABASE_SERVICE_ROLE_KEY"),
            "sentry_dsn": secret("SENTRY_DSN_WORKER"),
            "langfuse_public_key": secret("LANGFUSE_PUBLIC_KEY"),
            "langfuse_secret_key": secret("LANGFUSE_SECRET_KEY"),
            "models_mode": mode,
            "aws_region": get("AWS_REGION"),
            "bedrock_models": models("BEDROCK_MODEL_"),
            "anthropic_api_key": secret("ANTHROPIC_API_KEY"),
            "anthropic_models": models("ANTHROPIC_MODEL_"),
            "stripe_secret_key": secret("STRIPE_SECRET_KEY"),
        }
        values["email_mode_override"] = get("EMAIL_MODE")
        values["scan_mode"] = get("SCAN_MODE") or ("eicar_only" if env == "ci" else "clamav")
        if get("CLAMSCAN_PATH"):
            values["clamscan_path"] = get("CLAMSCAN_PATH")
        for field, name in (("ses_from_address", "SES_FROM_ADDRESS"), ("mailpit_url", "MAILPIT_URL"),
                            ("app_base_url", "APP_BASE_URL")):
            if get(name):
                values[field] = get(name)
        if get("LANGFUSE_BASE_URL"):
            values["langfuse_base_url"] = get("LANGFUSE_BASE_URL")
        if get("LANGFUSE_SAMPLE_RATE"):
            values["langfuse_sample_rate"] = get("LANGFUSE_SAMPLE_RATE")
        if get("MODELS_CASSETTE_DIR"):
            values["cassette_dir"] = Path(get("MODELS_CASSETTE_DIR"))
        for field, name in (("concurrency", "WORKER_CONCURRENCY"), ("max_attempts", "WORKER_MAX_ATTEMPTS")):
            if get(name):
                values[field] = int(get(name))
        try:
            return cls(**values)
        except ConfigError:
            raise
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc

    def require_app_base_url(self) -> str:
        url = (self.app_base_url or ("" if self.env in DEPLOYED else "http://localhost:3000")).rstrip("/")
        if not url:
            raise ConfigError("APP_BASE_URL is not set")
        if self.env in DEPLOYED and not url.startswith("https://"):
            raise ConfigError("APP_BASE_URL must be an https URL in staging and prod")
        return url

    def require_database(self) -> str:
        if not self.database_url:
            raise ConfigError("DATABASE_URL is not set")
        return self.database_url.get_secret_value()

    def require_stripe(self) -> str:
        if not self.stripe_secret_key:
            raise ConfigError("STRIPE_SECRET_KEY is not set")
        return self.stripe_secret_key.get_secret_value()

    def require_auth_admin(self) -> tuple[str, str]:
        if not (self.supabase_url and self.supabase_service_role_key):
            raise ConfigError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are needed for the Auth admin API")
        return self.supabase_url, self.supabase_service_role_key.get_secret_value()

    def require_storage(self) -> tuple[str, str]:
        if not (self.supabase_url and self.supabase_service_role_key):
            raise ConfigError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are needed to store sources")
        return self.supabase_url, self.supabase_service_role_key.get_secret_value()
