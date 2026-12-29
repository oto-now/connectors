"""`requires` : la sortie TypeScript nomme ce que l'hôte doit tenir et qu'aucune clé de fonction ne lui dit
(docs/conception/fabrique.md, « Ce que l'hôte doit tenir »)."""
import copy
import dataclasses

from fabrique import confirm_reads_cases, served
from fabrique.descriptions import CONNECTORS, load_all
from fabrique.typescript import connector_module, required_of_host

READS = confirm_reads_cases.load().description


def _marked(description):
    data = copy.deepcopy(description.data)
    data["connector"]["accounts_never_shared"] = True
    return dataclasses.replace(description, data=data)


def test_a_function_with_reads_requires_them_and_no_other_does():
    for description in (READS, *load_all(CONNECTORS)):
        connector, reading = description.data["connector"], 0
        for function in description.data["functions"]:
            reads = "reads" in function.get("confirm", {})
            reading += reads
            assert ("confirm.reads" in required_of_host(connector, function)) is reads, function["name"]
        assert connector_module(description).source.count('requires: ["confirm.reads"') == reading, description.name


def test_every_function_of_a_connector_never_shared_requires_it():
    marked = _marked(READS)
    source = connector_module(marked).source
    functions = marked.data["functions"]
    reading = sum("reads" in function.get("confirm", {}) for function in functions)
    assert source.count('requires: ["confirm.reads", "accountsNeverShared"],\n') == reading
    assert source.count('requires: ["accountsNeverShared"],\n') == len(functions) - reading


def test_the_python_description_carries_no_requirement():
    assert all("requires" not in function for function in served.served(_marked(READS))["functions"])
