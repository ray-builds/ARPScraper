import unittest
from unittest.mock import patch

from production_document_field_extractor.crew import (
    DEFAULT_MODELS,
    normalize_provider,
    resolve_llm_settings,
)


class LlmResolutionTests(unittest.TestCase):
    def test_normalize_provider_defaults_to_anthropic(self):
        self.assertEqual(normalize_provider("unsupported"), "anthropic")

    @patch.dict("os.environ", {"LLM_PROVIDER": "openai"}, clear=True)
    def test_resolve_llm_settings_uses_openai_default_model(self):
        provider, model = resolve_llm_settings(provider_override="openai")
        self.assertEqual(provider, "openai")
        self.assertEqual(model, DEFAULT_MODELS["openai"])

    @patch.dict(
        "os.environ",
        {"LLM_PROVIDER": "anthropic", "ANTHROPIC_MODEL": "anthropic/from-env"},
        clear=True,
    )
    def test_resolve_llm_settings_prefers_override_model(self):
        provider, model = resolve_llm_settings(
            provider_override="openai",
            model_override="openai/custom-model",
        )

        self.assertEqual(provider, "openai")
        self.assertEqual(model, "openai/custom-model")


if __name__ == "__main__":
    unittest.main()
