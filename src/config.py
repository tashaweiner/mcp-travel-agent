"""Configuration for MCP server and LLM (Bedrock or Ollama)."""

import os
from typing import Literal, Optional

from dotenv import load_dotenv

load_dotenv()

LLMProvider = Literal["bedrock", "ollama"]


class Config:
    """Config for client: MCP URL and LLM provider (Bedrock or Ollama)."""

    def __init__(self) -> None:
        self.mcp_server_url: str = (
            os.getenv("MCP_SERVER_URL") or "http://localhost:8000"
        ).rstrip("/")
        self.llm_provider: LLMProvider = (
            os.getenv("LLM_PROVIDER", "bedrock").lower() or "bedrock"
        )
        if self.llm_provider not in ("bedrock", "ollama"):
            self.llm_provider = "bedrock"

        # Bedrock
        self.aws_region: str = os.getenv("AWS_REGION", "us-east-1")
        self.aws_profile: Optional[str] = os.getenv("AWS_PROFILE", "dev")
        self.bedrock_model_id: str = os.getenv(
            "BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0"
        )

        # Ollama
        self.ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        self.ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.2")

    def validate(self) -> bool:
        """Validate MCP URL and LLM provider config. Return True if ok."""
        if not self.mcp_server_url:
            print("MCP_SERVER_URL is not set.")
            return False
        if self.llm_provider == "bedrock":
            return self._validate_bedrock()
        return self._validate_ollama()

    def _validate_bedrock(self) -> bool:
        try:
            import boto3
            from botocore.exceptions import ClientError, NoCredentialsError
            session = boto3.Session(
                profile_name=self.aws_profile if self.aws_profile else None,
                region_name=self.aws_region,
            )
            client = session.client("bedrock-runtime")
            client.meta.region_name
            return True
        except (NoCredentialsError, ClientError) as e:
            print(f"AWS Bedrock validation failed: {e}")
            return False
        except Exception as e:
            print(f"Bedrock validation error: {e}")
            return False

    def _validate_ollama(self) -> bool:
        try:
            import httpx
            r = httpx.get(f"{self.ollama_base_url.rstrip('/')}/api/tags", timeout=5.0)
            if r.status_code == 200:
                return True
            print(f"Ollama not reachable at {self.ollama_base_url}: HTTP {r.status_code}")
            return False
        except Exception as e:
            print(f"Ollama validation failed: {e}. Is Ollama running?")
            print("  To use AWS Bedrock instead, set: export LLM_PROVIDER=bedrock")
            return False


config = Config()
