import json
from unittest.mock import MagicMock

import pytest

from aquaguard.extensions import D1Client
from aquaguard.models import Device


def _mock_response(monkeypatch, payload):
    response = MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
    urlopen = MagicMock(return_value=response)
    monkeypatch.setattr('aquaguard.extensions.urllib.request.urlopen', urlopen)
    return urlopen


# Worker JSON can only preserve integers within JavaScript's exact range.
def test_generated_ids_are_exactly_representable_in_worker_json():
    identifier = Device().id

    assert 0 < identifier <= 2**53 - 1


def test_d1_query_sends_serialized_parameters_and_returns_rows(monkeypatch):
    response = _mock_response(monkeypatch, {'success': True, 'results': [{'id': 42}]})
    rows = D1Client('http://aquaguard.d1').query(
        'SELECT id FROM devices WHERE id = ?',
        (42,),
    )

    request = response.call_args.args[0]
    assert request.full_url == 'http://aquaguard.d1/query'
    assert json.loads(request.data) == {
        'sql': 'SELECT id FROM devices WHERE id = ?',
        'params': [42],
    }
    assert rows == [{'id': 42}]


def test_d1_query_surfaces_gateway_failures(monkeypatch):
    _mock_response(monkeypatch, {'success': False, 'error': 'D1 operation failed'})
    with pytest.raises(RuntimeError, match='D1 operation failed'):
        D1Client('http://aquaguard.d1').query('SELECT 1')
