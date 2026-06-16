import os

from crewai import Agent, Crew, LLM, Process, Task
from crewai.project import CrewBase, agent, crew, task

from production_document_field_extractor.tools.document_compressor import (
    DocumentCompressorTool,
)
from production_document_field_extractor.tools.image_optimizer import ImageOptimizerTool

DEFAULT_PROVIDER = "anthropic"
DEFAULT_MODELS = {
    "anthropic": "anthropic/claude-sonnet-4-20250514",
    "openai": "openai/gpt-4o",
}
DEFAULT_MAX_TOKENS = 800


def normalize_provider(provider: str | None) -> str:
    """Normalize provider names to the supported identifiers."""
    raw = str(provider or "").strip().lower()
    if raw in DEFAULT_MODELS:
        return raw
    return DEFAULT_PROVIDER


def resolve_llm_settings(
    provider_override: str | None = None,
    model_override: str | None = None,
) -> tuple[str, str]:
    """Resolve the active provider and model from overrides and environment."""
    provider = normalize_provider(provider_override or os.getenv("LLM_PROVIDER"))
    if model_override:
        return provider, model_override.strip()

    env_key = "ANTHROPIC_MODEL" if provider == "anthropic" else "OPENAI_MODEL"
    env_model = str(os.getenv(env_key, "")).strip()
    return provider, env_model or DEFAULT_MODELS[provider]


def build_llm(model: str, api_key: str | None = None) -> LLM:
    """Build the CrewAI LLM, optionally scoped to a user-provided key."""
    llm_kwargs = {"model": model, "max_tokens": DEFAULT_MAX_TOKENS}
    if api_key:
        llm_kwargs["api_key"] = api_key
    return LLM(**llm_kwargs)


@CrewBase
class ProductionDocumentFieldExtractorCrew:
    """Production document field extraction crew."""

    agents_config = "config/agents.yaml"
    tasks_config = "config/tasks.yaml"

    @agent
    def document_extraction_specialist(self) -> Agent:
        _, model = resolve_llm_settings(
            getattr(self, "provider_override", None),
            getattr(self, "model_override", None),
        )
        api_key = getattr(self, "api_key_override", None)
        return Agent(
            config=self.agents_config["document_extraction_specialist"],  # type: ignore[index]
            tools=[ImageOptimizerTool(), DocumentCompressorTool()],
            reasoning=False,
            inject_date=True,
            allow_delegation=False,
            max_iter=8,
            llm=build_llm(model, api_key),
        )

    @task
    def extract_essential_document_fields(self) -> Task:
        return Task(
            config=self.tasks_config["extract_essential_document_fields"],  # type: ignore[index]
            markdown=False,
        )

    @crew
    def crew(self) -> Crew:
        """Create the extraction crew."""
        provider, model = resolve_llm_settings(
            getattr(self, "provider_override", None),
            getattr(self, "model_override", None),
        )
        api_key = getattr(self, "api_key_override", None)
        llm = build_llm(model, api_key)

        # CrewAI agent instances can be cached by the project decorators, so we
        # reapply the active provider/model here to ensure the runtime selection
        # wins even after previous runs in the same process.
        for agent_instance in self.agents:
            agent_instance.llm = llm

        crew_instance = Crew(
            agents=self.agents,
            tasks=self.tasks,
            process=Process.sequential,
            verbose=False,
        )
        setattr(crew_instance, "_resolved_provider", provider)
        setattr(crew_instance, "_resolved_model", model)
        return crew_instance
