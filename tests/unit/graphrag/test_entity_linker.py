import pytest

from enterprise_agentic_ai_platform.graphrag import EntityLinker

from . import repository


@pytest.mark.parametrize(
    "query", ["Acme Bank", "ACME\n  bank?", "Acme Bank and Acme Bank"]
)
def test_name(query: str) -> None:
    repo = repository()
    (link,) = EntityLinker(repo).link(query, "demo")
    assert link.id == repo.list_entities.return_value[0].id
    assert (link.name, link.type, link.confidence) == ("Acme Bank", "ORGANIZATION", 1)
    repo.list_entities.assert_called_once_with("demo", 1000)


def test_alias_and_unknown() -> None:
    repo = repository()
    repo.list_entities.return_value[0].properties["aliases"] = ["AB"]
    linker = EntityLinker(repo)
    assert linker.link("ab", "demo")[0].confidence == 0.9
    assert not linker.link("fabric and fragments", "demo")
    with pytest.raises(ValueError, match="tenant"):
        linker.link("AB", "other")
