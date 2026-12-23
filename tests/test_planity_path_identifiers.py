"""Identifiers placed in the database paths of the Planity client."""
import pytest

pytest.importorskip("websockets")

from oto.tools.common.path_segment import PathSegmentRefused  # noqa: E402
from oto.tools.planity.firebase_ws import node_key  # noqa: E402


@pytest.mark.parametrize("value", ["-N1a_b", "+33612345678", "a@b,com", "a b"])
def test_a_key_is_written_as_is(value):
    assert node_key(value, "customer_id") == value


@pytest.mark.parametrize("value", ["..", ".", "", "a/b", "a$b", "é"])
def test_an_invalid_key_is_refused(value):
    with pytest.raises(PathSegmentRefused):
        node_key(value, "customer_id")
