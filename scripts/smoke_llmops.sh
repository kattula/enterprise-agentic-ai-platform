#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cli=(uv run --locked python -m enterprise_agentic_ai_platform.llmops)
"${cli[@]}" validate
"${cli[@]}" list-prompts
"${cli[@]}" list-models
"${cli[@]}" render --id rag-answer --version 1.0.0 --var question=Where --var context=Here
gate=("${cli[@]}" gate --policy configs/llmops/quality_gates.yaml --report)
positive=tests/fixtures/llmops/evaluation_pass.json
"${gate[@]}" "$positive" --test-mode
expect_failure() {
    local status=0
    "${gate[@]}" "$@" || status=$?
    test "$status" -eq 1
}
expect_failure "$positive"
expect_failure tests/fixtures/llmops/evaluation_fail.json --test-mode
echo "LLMOps synthetic smoke checks passed"
