from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Policy Rule Engine"
    app_env: str = "local"
    app_debug: bool = False
    api_v1_prefix: str = "/api/v1"
    database_url: str = Field(
        default="postgresql+asyncpg://policy:policy@localhost:5432/policy_rules"
    )
    authority_config_key: str = "enterprise-policy-v1"

    semantic_provider: Literal["disabled", "google_adk"] = "disabled"
    adk_model: str = "gemini-flash-latest"
    adk_app_name: str = "policy_rule_semantic_evaluation"
    adk_temperature: float = Field(default=0.0, ge=0, le=2)
    adk_max_output_tokens: int = Field(default=2048, ge=128, le=65536)
    adk_persist_sessions: bool = False
    adk_session_database_url: str | None = None
    adk_max_tool_argument_chars: int = Field(default=12000, ge=1000)
    adk_max_tool_result_chars: int = Field(default=16000, ge=1000)

    writer_provider: Literal["disabled", "google_adk"] = "disabled"
    writer_adk_app_name: str = "policy_document_writer"
    writer_max_repair_iterations: int = Field(default=2, ge=0, le=5)
    writer_max_research_queries: int = Field(default=8, ge=1, le=30)
    writer_max_search_results_per_query: int = Field(default=8, ge=1, le=30)
    writer_max_total_source_chunks: int = Field(default=40, ge=1, le=200)
    writer_revision_max_changed_ratio: float = Field(default=0.25, ge=0.01, le=1.0)

    assistance_provider: Literal["disabled", "google_adk"] = "disabled"
    assistance_adk_app_name: str = "policy_authoring_assistance"
    autocomplete_max_source_chunks: int = Field(default=5, ge=0, le=20)
    autocomplete_max_definition_candidates: int = Field(default=6, ge=0, le=20)
    autocomplete_context_characters: int = Field(default=4000, ge=500, le=20000)
    autocomplete_temperature: float = Field(default=0.1, ge=0, le=2)
    remediation_max_repair_iterations: int = Field(default=2, ge=0, le=5)
    remediation_max_changed_ratio: float = Field(default=0.25, ge=0.01, le=1.0)
    remediation_max_findings: int = Field(default=50, ge=1, le=500)

    knowledge_embedding_provider: Literal["disabled", "google_genai"] = "disabled"
    knowledge_embedding_model: str = "gemini-embedding-2"
    knowledge_embedding_dimensions: int = Field(default=768, ge=128, le=3072)
    knowledge_lexical_weight: float = Field(default=1.0, ge=0)
    knowledge_semantic_weight: float = Field(default=1.0, ge=0)
    knowledge_authority_weight: float = Field(default=0.35, ge=0)
    knowledge_rrf_k: int = Field(default=60, ge=1, le=500)


@lru_cache
def get_settings() -> Settings:
    return Settings()
