"""Tests for the application entry point."""

import runpy

import pytest


def test_application_startup(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify that the application starts and reports its health."""
    runpy.run_module(
        "enterprise_agentic_ai_platform",
        run_name="__main__",
    )

    captured = capsys.readouterr()

    assert "status" in captured.out
