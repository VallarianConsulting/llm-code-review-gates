"""The model adapter, tested without a network.

Two rules: the config says which piece is missing, and a transport that fails is not an answer.
"""
from gates.model import ConfigError, Model, ModelUnavailable, StubModel, config_from_env

ANSWER = {"choices": [{"message": {"content": '{"verdict": "APPROVE", "reason": "criteria met"}'}}]}


def test_the_request_shape_is_the_openai_compatible_one():
    seen = {}

    def transport(payload):
        seen.update(payload)
        return ANSWER

    model = Model(config_from_env({"API_KEY": "k", "MODEL": "m"}), transport=transport)
    out = model.complete("system", "user")
    assert seen["model"] == "m"
    assert seen["messages"][0]["role"] == "system" and seen["messages"][1]["content"] == "user"
    assert "APPROVE" in out


def test_an_error_response_is_not_an_answer():
    model = Model(config_from_env({"API_KEY": "k", "MODEL": "m"}), transport=lambda payload: {"error": {"message": "rate limited"}})
    try:
        model.complete("system", "user")
    except ModelUnavailable as exc:
        assert "shape" in str(exc)
    else:
        raise AssertionError("a response with no choices must not read as an answer")


def test_a_stub_answer_and_an_unreachable_model_are_different_things():
    assert "APPROVE" in StubModel('{"verdict": "APPROVE"}').complete("s", "u")
    try:
        from gates.model import UnreachableModel

        UnreachableModel("connection refused").complete("s", "u")
    except ModelUnavailable as exc:
        assert "connection refused" in str(exc)
    else:
        raise AssertionError("an unreachable model must raise, not return")


def test_temperature_is_read_as_a_number_and_refuses_a_string_that_is_not_one():
    cfg = config_from_env({"API_KEY": "k", "MODEL": "m", "TEMPERATURE": "0.2"})
    assert cfg.temperature == 0.2
    try:
        config_from_env({"API_KEY": "k", "MODEL": "m", "TEMPERATURE": "hot"})
    except ConfigError as exc:
        assert "number" in str(exc)
    else:
        raise AssertionError("a temperature that is not a number should not load")
