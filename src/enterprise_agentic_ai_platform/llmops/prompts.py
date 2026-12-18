from pathlib import Path
from string import Template
from typing import Self

from pydantic import model_validator

from ..evaluation.models import unique
from .contracts import PromptRef, Text, load


class Prompt(PromptRef):
    description: Text
    required_variables: tuple[Text, ...]
    system_template: Text
    user_template: Text

    @model_validator(mode="after")
    def check_variables(self) -> Self:
        unique(list(self.required_variables))
        names = set()
        for value in (self.system_template, self.user_template):
            template = Template(value)
            if not template.is_valid():
                raise ValueError("Invalid template")
            names.update(template.get_identifiers())
        if not names or names != set(self.required_variables):
            raise ValueError("Template variables differ from declaration")
        return self

    def render(self, **values: str) -> dict[str, str]:
        missing = set(self.required_variables) - values.keys()
        if missing:
            raise ValueError("Missing variables: " + ", ".join(sorted(missing)))
        if values.keys() != set(self.required_variables) or any(
            not isinstance(v, str) or not v.strip() for v in values.values()
        ):
            raise ValueError("Unknown or empty variable")
        return {
            "system": Template(self.system_template).substitute(values),
            "user": Template(self.user_template).substitute(values),
        }


class PromptRegistry:
    def __init__(self, root: Path = Path("configs/prompts")) -> None:
        self._items: dict[tuple[str, str], Prompt] = {}
        for path in sorted(root.rglob("*.yaml")):
            data = load(path)
            if isinstance(data, dict) and isinstance(
                data.get("required_variables"), list
            ):
                data["required_variables"] = tuple(data["required_variables"])
            prompt = Prompt.model_validate(data)
            key = (prompt.id, prompt.version)
            if key in self._items:
                raise ValueError("Duplicate prompt version")
            self._items[key] = prompt
        if not self._items:
            raise ValueError("Empty prompt registry")

    def list(self) -> list[Prompt]:
        return list(self._items.values())

    def get(self, id: str, version: str) -> Prompt:
        try:
            return self._items[id, version]
        except KeyError:
            raise ValueError("Unknown prompt or version") from None
