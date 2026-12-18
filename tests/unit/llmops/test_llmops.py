import json
from pathlib import Path

import pytest

from enterprise_agentic_ai_platform.evaluation.adapters import FixtureRetriever
from enterprise_agentic_ai_platform.evaluation.dataset import (
    configuration,
    load_dataset,
)
from enterprise_agentic_ai_platform.evaluation.runner import run
from enterprise_agentic_ai_platform.llmops.__main__ import main
from enterprise_agentic_ai_platform.llmops.contracts import Policy, load
from enterprise_agentic_ai_platform.llmops.gates import Report, check
from enterprise_agentic_ai_platform.llmops.prompts import Prompt, PromptRegistry
from enterprise_agentic_ai_platform.llmops.registry import ModelRegistry

POLICY = Path("configs/llmops/quality_gates.yaml")
PASS = Path("tests/fixtures/llmops/evaluation_pass.json")
FAIL = PASS.with_name("evaluation_fail.json")
GATE = ["gate", "--policy", str(POLICY), "--report"]


def test_versions() -> None:
    registry = PromptRegistry()
    first = registry.get("rag-answer", "1.0.0")
    second = registry.get("rag-answer", "2.0.0")
    values = {"question": "$context", "context": "{x.__class__}"}
    assert first.render(**values) == first.render(**values)
    assert first.render(**values) != second.render(**values)
    assert "$context" in first.render(**values)["user"]
    with pytest.raises(ValueError):
        first.version = "3.0.0"  # type: ignore[misc]


@pytest.mark.parametrize("version", ["", "latest", "9.0.0"])
def test_unknown(version: str) -> None:
    with pytest.raises(ValueError):
        PromptRegistry().get("rag-answer", version)


@pytest.mark.parametrize(
    "values", [{}, {"question": "q"}, {"question": "q", "context": "x", "extra": "y"}]
)
def test_variables(values: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        PromptRegistry().list()[0].render(**values)


@pytest.mark.parametrize(
    "template", ["$unknown", "$question", "${question.attr} $context"]
)
def test_template(template: str) -> None:
    data = PromptRegistry().list()[0].model_dump()
    data["user_template"] = template
    with pytest.raises(ValueError):
        Prompt.model_validate(data)


def test_duplicate(tmp_path: Path) -> None:
    for name in ("a", "b"):
        (tmp_path / f"{name}.yaml").write_bytes(
            Path("configs/prompts/rag-answer/v1.yaml").read_bytes()
        )
    with pytest.raises(ValueError, match="Duplicate"):
        PromptRegistry(tmp_path)


def test_selection() -> None:
    models = ModelRegistry(PromptRegistry())
    assert models.select("rag-answer", "demo") == models.get("local-demo")
    with pytest.raises(ValueError):
        models.get("other")
    with pytest.raises(ValueError):
        models.select("rag-answer", "production")


@pytest.mark.parametrize(
    "field,value",
    [
        ("provider", "invalid"),
        ("generation", {"max_tokens": -1}),
        ("prompt", {"id": "unknown", "version": "1.0.0"}),
        ("id", ""),
    ],
)
def test_bad_model(tmp_path: Path, field: str, value: object) -> None:
    path = tmp_path / "registry.yaml"
    entry = ModelRegistry(PromptRegistry()).list()[0].model_dump()
    path.write_text(json.dumps({"models": [entry, entry]}))
    with pytest.raises(ValueError, match="Duplicate"):
        ModelRegistry(PromptRegistry(), path)
    entry[field] = value
    path.write_text(json.dumps({"models": [entry]}))
    with pytest.raises(ValueError):
        ModelRegistry(PromptRegistry(), path)


@pytest.mark.parametrize(
    "field,value",
    [
        ("min_samples", False),
        ("min_samples", 0),
        ("min_mrr", 1.1),
        ("min_recall_at_5", "0.9"),
        ("max_p95_latency_ms", float("inf")),
        ("operator", "=="),
    ],
)
def test_policy(field: str, value: object) -> None:
    with pytest.raises(ValueError):
        Policy.model_validate({**load(POLICY), field: value})


@pytest.mark.parametrize(
    "field",
    [
        "source",
        "candidate",
        "run_id",
        "sample_count",
        "metrics",
        "mrr",
        "recall_at_5",
        "p95_latency_ms",
    ],
)
def test_missing(tmp_path: Path, field: str) -> None:
    data = json.loads(PASS.read_bytes())
    del (data if field in data else data["metrics"])[field]
    path = tmp_path / "invalid"
    path.write_text(json.dumps(data))
    assert main([*GATE, str(path), "--test-mode"]) == 2


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "{",
        "null",
        '{"x":0,"x":1}',
        PASS.read_text().replace('"synthetic"', '"week6-live"'),
    ],
)
def test_invalid_json(tmp_path: Path, raw: str) -> None:
    path = tmp_path / "bad"
    path.write_text(raw)
    assert main([*GATE, str(path), "--test-mode"]) == 2


def test_cli(tmp_path: Path) -> None:
    output = tmp_path / "gate.json"
    assert main(["validate"]) == 0
    assert main([*GATE, str(PASS)]) == 1
    assert main([*GATE, str(PASS), "--test-mode", "--output", str(output)]) == 0
    result = json.loads(output.read_bytes())
    assert result["status"] == "PASS" and not result["deployment_eligible"]
    assert main([*GATE, str(FAIL), "--test-mode"]) == 1
    assert main(["render", "--id", "rag-answer", "--version", "1.0.0"]) == 2


def test_reasons() -> None:
    policy = Policy.model_validate(load(POLICY))
    data = json.loads(FAIL.read_bytes())
    data["sample_count"] = 1
    data["candidate"]["prompt"]["version"] = "2.0.0"
    assert check(Report.model_validate(data), policy, True) == [
        "candidate_mismatch",
        "insufficient_samples",
        "recall_at_5_below_minimum",
        "mrr_below_minimum",
        "p95_latency_ms_above_maximum",
    ]


def test_week6(tmp_path: Path) -> None:
    config = configuration(Path("configs/evaluation.yaml"))
    config.modes = ["hybrid"]
    data = load_dataset(config)
    report = run(
        data, config, FixtureRetriever(data.documents), {"fixture": "token-overlap-v1"}
    )
    path = tmp_path / "native.json"
    path.write_text(report.model_dump_json())
    args = [*GATE, str(path), "--model-id", "local-demo", "--mode", "hybrid"]
    output = tmp_path / "check.json"
    assert main([*args, "--test-mode", "--output", str(output)]) in (0, 1)
    actual = json.loads(output.read_bytes())["report"]
    assert actual["metrics"]["mrr"] == report.aggregates[0].metrics[10]["mrr"]
    assert main(args) == 1
    report.queries.clear()
    path.write_text(report.model_dump_json())
    assert main([*args, "--test-mode"]) == 2


def test_bind_offline() -> None:
    from enterprise_agentic_ai_platform.core.config import Settings
    from enterprise_agentic_ai_platform.rag.generation import FakeProvider

    model = ModelRegistry(PromptRegistry()).get("local-demo")
    assert isinstance(
        model.bind(Settings(_env_file=None, llm_provider="fake")), FakeProvider
    )
    with pytest.raises(ValueError, match="mismatch"):
        model.bind(Settings(_env_file=None, llm_provider="openai"))


def test_live_retrieval_alone_is_blocked() -> None:
    report = Report.model_validate_json(PASS.read_bytes()).model_copy(
        update={"source": "week6-live"}
    )
    assert check(report, Policy.model_validate(load(POLICY)), False) == [
        "promotion_blocked_missing_generation_evidence"
    ]
