"""Brouillons, diapositives, images, zones DNS : ce qui est écrit se dit quand la suite échoue.

Même contrat que `test_partial_write.py`, qui tient aussi la garde sur tous les textes. Hors réseau."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
import requests

from microsoft_fake import _Resp, calls  # noqa: F401
from oto.tools.common.errors import UpstreamHTTPError
from oto.tools.common.partial_write import PartialWriteError
from oto.tools.google.slides.lib._api.copy import _CopyMixin
from oto.tools.google.slides.lib._api.images import _ImagesMixin
from oto.tools.google.slides.lib._api.layouts import _LayoutsMixin
from oto.tools.instagram_business.client import InstagramBusinessClient
from oto.tools.mailpool.client import MailpoolClient
from oto.tools.microsoft import MailClient
from oto.tools.wordpress.client import WordPressClient

REFUS = UpstreamHTTPError(400, "SECRET")
ECHECS = pytest.mark.parametrize("error,unconfirmed", [
    (REFUS, False), (UpstreamHTTPError(503, "SECRET"), True),
    (requests.ReadTimeout("SECRET"), True), (requests.ConnectTimeout("SECRET"), False)])


def _suite(*answers):
    """Rend les réponses dans l'ordre ; une erreur est levée. `.vus` : les appels."""
    file, vus = list(answers), []

    def call(*args, **kwargs):
        vus.append((args, kwargs))
        answer = file.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    call.vus = vus
    return call


# --- Outlook -------------------------------------------------------------------

FILES = [{"name": f"Nom prive {n}.txt", "content_bytes": b"x"} for n in range(3)]


def _mail(*answers):
    client = MailClient("token")
    client._json = _suite(*answers)
    return client


def _message(caught, unconfirmed):
    text = str(caught.value)
    assert caught.value.unconfirmed is unconfirmed
    assert "SECRET" not in text and "Nom prive" not in text and "not shown" not in text
    assert ("no answer came back" in text) is unconfirmed
    return text


@ECHECS
def test_outlook_says_how_many_attachments_were_added(error, unconfirmed):
    client = _mail({"id": "a1"}, {"id": "a2"}, error)
    with pytest.raises(PartialWriteError) as e:
        client.add_attachments("d1", FILES)
    text = _message(e, unconfirmed)
    assert e.value.done == {"draft_id": "d1", "attachments_added": 2} and e.value.__cause__ is error
    assert "2 of 3 attachments are added to draft d1." in text
    assert "from number 3 on" in text and "is created" not in text


def test_outlook_first_attachment_on_an_existing_draft_comes_out_as_it_is():
    with pytest.raises(UpstreamHTTPError) as e:
        _mail(REFUS).add_attachments("d1", FILES)
    assert e.value is REFUS


@ECHECS
@pytest.mark.parametrize("added", [0, 1])
def test_outlook_new_draft_without_all_its_attachments(error, unconfirmed, added):
    client = _mail({"id": "d1"}, *[{"id": "a"}] * added, error)
    with pytest.raises(PartialWriteError) as e:
        client.create_draft(to=["a@b.co"], subject="S", body_html="x", attachments=FILES)
    text = _message(e, unconfirmed)
    assert e.value.done == {"draft_id": "d1", "attachments_added": added}
    assert "draft d1 is created with its text, not sent: do not create it again" in text
    assert f"{added} of 3 attachments" in text and f"from number {added + 1} on" in text


@ECHECS
def test_outlook_reply_without_its_text(error, unconfirmed):
    client = _mail({"id": "d1", "body": {}}, error)
    with pytest.raises(PartialWriteError) as e:
        client.create_reply_draft("m1", body_html="x", attachments=FILES)
    text = _message(e, unconfirmed)
    assert e.value.done == {"draft_id": "d1"}
    assert "None of the 3 attachments is added" in text and "Do not create it again" in text


def test_outlook_reply_with_its_text_but_not_its_attachments():
    client = _mail({"id": "d1", "body": {}}, {"id": "d1"}, {"id": "a1"}, REFUS)
    with pytest.raises(PartialWriteError, match="created with its text") as e:
        client.create_reply_draft("m1", body_html="x", attachments=FILES)
    assert e.value.done == {"draft_id": "d1", "attachments_added": 1}


def test_outlook_draft_that_cannot_be_read_again(calls):  # noqa: F811
    draft = "AAMkAGI2TG93AAA_" * 8 + "/A="
    calls.responses.extend([_Resp({"id": draft}), _Resp({"error": {}}, status_code=403)])
    with pytest.raises(PartialWriteError, match="could not be read again") as e:
        MailClient("token").create_reply_draft("m1", body_html="x")
    assert e.value.done == {"draft_id": draft} and draft in str(e.value)
    assert [c["method"] for c in calls] == ["POST", "GET"]


# --- Google Slides ---------------------------------------------------------------

class _Slides(_CopyMixin, _ImagesMixin, _LayoutsMixin):
    """Les gestes de `SlidesClient`, sur un service qui joue `answers` à chaque écriture."""

    def __init__(self, *answers):
        self.write = write = _suite(*answers)

        def execute(**kwargs):
            return SimpleNamespace(execute=lambda: write(kwargs))

        self.slides_service = SimpleNamespace(
            presentations=lambda: SimpleNamespace(batchUpdate=execute))
        self.drive_service = SimpleNamespace(
            files=lambda: SimpleNamespace(create=execute),
            permissions=lambda: SimpleNamespace(create=execute))

    def get_presentation(self, presentation_id):
        shape = {"shapeType": "TEXT_BOX", "text": {"textElements": [
            {"textRun": {"content": "Texte prive"}}]}}
        element = {"objectId": "e1", "shape": shape}
        return {"slides": [{"objectId": "source", "pageElements": [element]},
                           {"objectId": "g1_0", "pageElements": [element]}]}


CREATED = {"replies": [{"createSlide": {"objectId": "g1_0"}}]}


@ECHECS
@pytest.mark.parametrize("before", [0, 1])
def test_slides_copy_keeps_the_slide_it_created(error, unconfirmed, before):
    client = _Slides(CREATED, *[{}] * before, error)
    with pytest.raises(PartialWriteError, match="slide g1_0 is created.*delete this one first") as e:
        client.copy_slide_to_presentation("p1", "source", "p2")
    assert e.value.done == {"slide_id": "g1_0"} and e.value.unconfirmed is unconfirmed
    assert "SECRET" not in str(e.value) and "Texte prive" not in str(e.value)


def test_slides_copy_whole_and_refused_at_once():
    client = _Slides(CREATED, {}, {})
    assert client.copy_slide_to_presentation("p1", "source", "p2") == "g1_0"
    assert len(client.write.vus) == 3
    with pytest.raises(UpstreamHTTPError):
        _Slides(REFUS).copy_slide_to_presentation("p1", "source", "p2")


@ECHECS
def test_slides_image_uploaded_but_not_public(tmp_path, error, unconfirmed):
    image = tmp_path / "Nom prive.png"
    image.write_bytes(b"PNG")
    with pytest.raises(PartialWriteError, match="Do not upload it again") as e:
        _Slides({"id": "file1"}, error).upload_image_to_drive(str(image))
    assert e.value.done == {"file_id": "file1"} and "file file1" in _message(e, unconfirmed)


@ECHECS
def test_slides_built_without_their_text(error, unconfirmed):
    deck = [("slide1", "l1", {("TITLE", 0): "Texte prive"}), ("slide2", "l1", {})]
    with pytest.raises(PartialWriteError, match="the 2 slides are created") as e:
        _Slides({}, error).build_from_layouts("p1", deck)
    assert e.value.done == {"slides": 2, "slide_ids": ["slide1", "slide2"]}
    assert "Texte prive" not in _message(e, unconfirmed)


def test_slides_text_is_prepared_before_anything_is_written():
    client = _Slides()
    with pytest.raises((TypeError, AttributeError)):
        client.build_from_layouts("p1", [("slide1", "l1", {("TITLE", 0): 3})])
    assert client.write.vus == []


# --- WordPress, Instagram, Mailpool -------------------------------------------------

@pytest.mark.parametrize("error,unconfirmed", [
    (requests.ReadTimeout("SECRET"), True), (requests.ConnectTimeout("SECRET"), False)])
def test_wordpress_media_uploaded_and_no_answer_on_its_fields(monkeypatch, error, unconfirmed):
    client = WordPressClient("https://blog.example.com", "editor", "abcd", rest_mode="pretty")
    monkeypatch.setattr(client, "request", _suite(({"id": 42}, {}), error))
    with pytest.raises(PartialWriteError, match="media 42 is uploaded.*update this media") as e:
        client.upload_media(b"PNG", "a.png", "image/png", alt_text="Texte prive")
    assert e.value.done == {"media_id": 42} and e.value.unconfirmed is unconfirmed
    assert "SECRET" not in str(e.value) and "Texte prive" not in str(e.value)


@ECHECS
def test_instagram_container_created_but_not_published(monkeypatch, error, unconfirmed):
    client = InstagramBusinessClient("jeton", "178")
    monkeypatch.setattr(client, "_request", _suite({"id": "1790"}, error))
    with pytest.raises(PartialWriteError, match="container 1790 is created") as e:
        client.publish_image("https://example.com/a.png", "Texte prive")
    assert e.value.done == {"creation_id": "1790"} and e.value.unconfirmed is unconfirmed
    assert ("only if it is not PUBLISHED" in str(e.value)) is unconfirmed
    assert "SECRET" not in str(e.value) and "Texte prive" not in str(e.value)


@pytest.mark.parametrize("error", [UpstreamHTTPError(503, "SECRET"), requests.ReadTimeout("SECRET")])
def test_mailpool_dns_replaced_but_not_read_back(monkeypatch, error):
    records = [{"type": "MX", "key": None, "value": "mx.example.net", "priority": 10}]
    client = MailpoolClient("cle")
    request = _suite(records, {}, error)
    monkeypatch.setattr(client, "_request", request)
    with pytest.raises(PartialWriteError, match="domain 1201 are replaced by the 1 you sent") as e:
        client.update_domain_dns(1201, records, expected=records)
    assert [args[0] for args, _ in request.vus] == ["GET", "PUT", "GET"]
    assert e.value.done == {"domain_id": 1201, "records": 1} and e.value.unconfirmed is False
    assert "SECRET" not in str(e.value) and "mx.example.net" not in str(e.value)
