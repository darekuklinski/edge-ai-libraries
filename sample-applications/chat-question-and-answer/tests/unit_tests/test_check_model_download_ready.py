import io
import json

from scripts import check_model_download_ready


def _set_readiness_environment(monkeypatch, tmp_path):
    models = {
        "LLM_MODEL": "org/tiny-llm",
        "EMBEDDING_MODEL_NAME": "org/embedding",
        "RERANKER_MODEL": "org/reranker",
    }
    for key, value in models.items():
        monkeypatch.setenv(key, value)

    repository = tmp_path / "models"
    template = repository / "tiny-llm" / "chat_template.jinja"
    template.parent.mkdir(parents=True)
    template.write_text('{{- "<|start|>assistant" }}', encoding="utf-8")
    monkeypatch.setenv("MODEL_REPOSITORY_PATH", str(repository))
    return models, template


def _mock_jobs(monkeypatch, jobs):
    payload = json.dumps({"jobs": jobs}).encode()
    monkeypatch.setattr(
        check_model_download_ready,
        "urlopen",
        lambda *_args, **_kwargs: io.BytesIO(payload),
    )


def _completed_jobs(models):
    return [
        {
            "model_name": model_name,
            "operation_type": "convert",
            "status": "completed",
        }
        for model_name in models.values()
    ]


def test_readiness_waits_for_reranker_conversion(monkeypatch, tmp_path):
    models, _template = _set_readiness_environment(monkeypatch, tmp_path)
    _mock_jobs(monkeypatch, _completed_jobs({
        "LLM_MODEL": models["LLM_MODEL"],
        "EMBEDDING_MODEL_NAME": models["EMBEDDING_MODEL_NAME"],
    }))

    assert check_model_download_ready.main() == 1


def test_readiness_succeeds_after_all_startup_models_complete(monkeypatch, tmp_path):
    models, template = _set_readiness_environment(monkeypatch, tmp_path)
    _mock_jobs(monkeypatch, _completed_jobs(models))

    assert check_model_download_ready.main() == 0
    assert "<|channel|>final<|message|>" in template.read_text(encoding="utf-8")
