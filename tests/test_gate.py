from oahu_solar.ui.gate import _token


def test_token_depends_on_password():
    assert _token("a") == _token("a")
    assert _token("a") != _token("b")
    assert len(_token("a")) == 64
