"""La description `gemini` : la requête envoyée, l'image prise dans la réponse, les refus nommés, les modèles servis.

Aucun réseau : un faux tiers répond ce que montre la documentation de Google.
"""
from __future__ import annotations

import base64
import copy
import inspect

import pytest

from engine_fake import Vendor, answer, sent, session
from files_fake import answer as received
from oto.connectors import descriptions, engine
from oto.connectors.files import FileOutputError, file_output
from oto.connectors.serve import refusal
from oto.tools.gemini.client import DEFAULT_IMAGE_MODEL, GeminiClient

BASE = "https://generativelanguage.googleapis.com/v1beta"
KEY = {"api_key": "test-key-not-real"}
PNG = b"\x89PNG\r\n\x1a\nimage"
# Arrêtés par Google, ou dont l'arrêt est daté (page « deprecations », lue le 29/12/2026).
SHUT_DOWN = {"gemini-3.1-flash-image-preview", "gemini-3-pro-image-preview", "gemini-2.5-flash-image-preview",
             "gemini-2.0-flash-preview-image-generation", "gemini-2.5-flash-image"}


@pytest.fixture(scope="module")
def description() -> dict:
    return descriptions.load("gemini")


def _function(description: dict, name: str) -> dict:
    return next(f for f in description["functions"] if f["name"] == name)


def _image(data: bytes) -> dict:
    return {"type": "image", "mime_type": "image/png", "data": base64.b64encode(data).decode()}


def test_generate_image_sends_the_documented_request(description):
    # The Python engine runs no rendered file nor background function: the request alone is checked here, the file below.
    without_file = copy.deepcopy(description)
    del _function(without_file, "generate_image")["output"], _function(without_file, "generate_image")["background"]
    vendor = Vendor(answer(200, {"steps": []}))
    engine.execute(without_file, "generate_image", {"prompt": "A lighthouse", "model": "gemini-nano-banana-3",
                                                   "aspect_ratio": "16:9", "image_size": "2K"},
                   credential=KEY, session=session(vendor))
    request = sent(vendor.requests[0], BASE)
    assert (request["method"], request["path"], request["query"]) == ("POST", "/interactions", [])
    assert request["headers"]["x-goog-api-key"] == KEY["api_key"]
    assert request["headers"]["api-revision"] == "2026-05-20"
    assert request["body"] == {"store": False, "input": "A lighthouse", "model": "gemini-nano-banana-3",
                               "response_format": {"type": "image", "mime_type": "image/png",
                                                   "aspect_ratio": "16:9", "image_size": "2K"}}


def test_edit_image_places_the_prompt_before_the_images(description):
    # The Python engine sends no file in a JSON body: the common cases play the request, here its declaration.
    call = _function(description, "edit_image")["call"]
    assert call["body"]["input"] == "images"
    assert call["inline_files"]["images"] == {
        "first": {"argument": "prompt", "item": {"type": "text", "text": "{value}"}},
        "item": {"type": "image", "mime_type": "{type}", "data": "{base64}"},
        "types": ["image/png", "image/jpeg", "image/webp"],
        "max_bytes": 14_000_000,
    }


def test_the_two_functions_differ_by_the_images_only(description):
    generate, edit = _function(description, "generate_image"), _function(description, "edit_image")
    without = lambda f: {k: v for k, v in f["input"]["properties"].items() if k not in ("prompt", "images")}
    assert without(generate) == without(edit)
    assert (generate["output"], generate["call"]["constants"]) == (edit["output"], edit["call"]["constants"])


def test_the_image_is_the_last_of_the_output_never_one_of_the_reasoning():
    steps = [{"type": "thought", "signature": "s", "summary": [_image(b"draft")]},
             {"type": "model_output", "content": [{"type": "text", "text": "Here it is."}, _image(PNG)]}]
    file = file_output("gemini", "generate_image", answer=received(answer(200, {"status": "completed", "steps": steps})),
                       args={"prompt": "x", "model": "gemini-nano-banana-3"}, session=session(Vendor()), base_url=BASE)
    assert (file.name, file.mime, file.content) == ("image.png", "image/png", PNG)


def test_an_answer_without_an_image_is_no_file():
    steps = [{"type": "thought", "summary": [_image(b"draft")]},
             {"type": "model_output", "content": [{"type": "text", "text": "I cannot draw this."}]}]
    with pytest.raises(FileOutputError) as error:
        file_output("gemini", "generate_image", answer=received(answer(200, {"steps": steps})),
                    args={"prompt": "x", "model": "gemini-nano-banana-3"}, session=session(Vendor()), base_url=BASE)
    assert error.value.code == "file_missing"


def test_list_models_reads_the_whole_list_in_one_free_call(description):
    vendor = Vendor(answer(200, {"models": [{"name": "models/gemini-nano-banana-3", "displayName": "Nano Banana 3", "topK": 64}]}))
    engine.execute(description, "list_models", {}, credential=KEY, session=session(vendor))
    request = sent(vendor.requests[0], BASE)
    assert (request["method"], request["path"], request["query"]) == ("GET", "/models", [["pageSize", "1000"]])


@pytest.mark.parametrize("status,body,code", [
    (400, {"error": {"code": "image_safety", "message": "x"}}, "content_refused"),
    (200, {"error": {"code": "prohibited_content", "message": "x"}}, "content_refused"),
    (400, {"error": {"code": "no_image", "message": "x"}}, "no_image"),
    (400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]}}, "key_refused"),
    (400, {"error": {"code": "failed_precondition", "message": "x"}}, "billing_required"),
    (400, {"error": {"code": "invalid_request", "message": "x"}}, "invalid_request"),
    (401, {"error": {"code": "authentication", "message": "x"}}, "key_refused"),
    (402, {"error": {"code": "payment_required", "message": "x"}}, "credits_exhausted"),
    (429, {"error": {"code": "quota_exceeded", "message": "x"}}, "quota_exceeded"),
    (429, {"error": {"code": "rate_limit_exceeded", "message": "x"}}, "rate_limited"),
])
def test_each_refusal_is_named(description, status, body, code):
    assert refusal(description, _function(description, "generate_image"), status, body)["code"] == code


def test_a_missing_quota_says_that_billing_is_needed(description):
    messages = [entry["message"] for entry in description["connector"]["errors"] if entry["status"] == 429]
    assert len(messages) == 2 and all("billing" in message for message in messages)


def test_no_model_shut_down_or_about_to_be_is_served(description):
    served = _function(description, "generate_image")["input"]["properties"]["model"]["enum"]
    assert SHUT_DOWN & set(served) == set()
    assert DEFAULT_IMAGE_MODEL in served


def test_the_client_names_no_model_shut_down():
    for method in (GeminiClient.generate_image, GeminiClient.edit_image):
        assert inspect.signature(method).parameters["model"].default == DEFAULT_IMAGE_MODEL
    assert DEFAULT_IMAGE_MODEL not in SHUT_DOWN
