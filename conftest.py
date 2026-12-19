import pytest

from ingestion import config
from ingestion.pipeline import read_documents
from ingestion.store import save


@pytest.fixture(scope="session")
def records():
    return read_documents(log=lambda message: None)


@pytest.fixture(scope="session")
def store(records, tmp_path_factory):
    """The real documents plus one made-up SIU chunk, in a temporary store. Your own .chroma folder is not touched."""
    folder = tmp_path_factory.mktemp("chroma")
    patch = pytest.MonkeyPatch()
    patch.setenv("CHROMA_DIR", str(folder))
    secret = {**records[0], "id": "siu-test", "text": "SIU finding about rust"}
    secret["metadata"] = {**records[0]["metadata"], "access": "manager", "text": "SIU finding about rust", "citation": "siu-test"}
    save([r for r in records if r["metadata"]["access"] != "manager"] + [secret])
    yield
    patch.undo()
