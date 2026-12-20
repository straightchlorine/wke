"""GET /t and GET /t/{slug}: stored dossiers only, 200 for every title, 503 with no shell."""

from __future__ import annotations

import json

from tests.factories.dossier import FACTORY_TITLE, make_fixture_dossier
from tests.support.apps import app_client, make_app
from tests.support.constants import PIPELINE_VERSION, REQUIRED_ENV
from tests.support.services import seed_dossier
from tests.support.web import make_web_client
from wke.core import keys
from wke.core.titles import normalize_title

BASE = f"https://{REQUIRED_ENV['PUBLIC_HOST']}"
FIXTURE = make_fixture_dossier()


async def _store(fake_redis, redis_client, dossier=FIXTURE) -> None:
    await seed_dossier(redis_client, dossier)
    await fake_redis.hset(
        keys.TRACKED_PAGE_IDS, normalize_title(dossier.topic.title), str(dossier.topic.page_id)
    )


def _app(fake_redis, settings, **kwargs):
    return make_app(fake_redis, settings, web_http=make_web_client(**kwargs))


async def test_a_built_title_gets_its_own_head_and_text(fake_redis, redis_client, settings) -> None:
    await _store(fake_redis, redis_client)

    async with app_client(_app(fake_redis, settings)) as client:
        response = await client.get("/t/Jesus")

    body = response.text
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["etag"]
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"

    assert "<title>Jesus - WKE</title>" in body
    assert f'<link rel="canonical" href="{BASE}/t/Jesus" />' in body
    assert f'<meta property="og:url" content="{BASE}/t/Jesus" />' in body
    assert '<meta name="robots" content="index,follow" />' in body
    assert "<h1>Jesus</h1>" in body
    assert "Nazareth" in body

    ld = body.split('id="ld-page">')[1].split("</script>")[0]
    assert json.loads(ld)["@graph"][0]["url"] == f"{BASE}/t/Jesus"


async def test_the_canonical_comes_from_the_stored_title_not_the_requested_slug(
    fake_redis, redis_client, settings
) -> None:
    await _store(fake_redis, redis_client)

    async with app_client(_app(fake_redis, settings)) as client:
        spaced = await client.get("/t/Jesus%20")
        lowered = await client.get("/t/jesus")
        shouted = await client.get("/t/JESUS")
        underscored = await client.get("/t/Jesus_")

    assert f'rel="canonical" href="{BASE}/t/Jesus"' in spaced.text
    assert f'rel="canonical" href="{BASE}/t/Jesus"' in lowered.text
    assert 'rel="canonical"' not in shouted.text
    assert 'content="noindex,follow"' in shouted.text
    assert f'rel="canonical" href="{BASE}/t/Jesus"' in underscored.text


async def test_a_title_known_only_from_the_resolve_cache_gets_the_stored_dossier(
    fake_redis, redis_client, settings
) -> None:
    await seed_dossier(redis_client, FIXTURE)
    await fake_redis.set(keys.wm_resolve("Yeshua"), json.dumps({"pageid": FIXTURE.topic.page_id}))

    async with app_client(_app(fake_redis, settings)) as client:
        response = await client.get("/t/Yeshua")

    assert f'rel="canonical" href="{BASE}/t/Jesus"' in response.text


async def test_an_unbuilt_title_gets_the_generic_shell_without_building_anything(
    fake_redis, settings
) -> None:
    async with app_client(_app(fake_redis, settings)) as client:
        response = await client.get("/t/Ghost_Page")

    assert response.status_code == 200
    assert '<meta name="robots" content="noindex,follow" />' in response.text
    assert "canonical" not in response.text
    assert "og:url" not in response.text
    assert "<title>WKE: Wikipedia Knowledge Explorer</title>" in response.text
    assert await fake_redis.keys("*") == []


async def test_an_invalid_or_unbuilt_slug_gets_the_generic_shell(fake_redis, settings) -> None:
    async with app_client(_app(fake_redis, settings)) as client:
        too_long = await client.get("/t/" + "a" * 300)
        forbidden = await client.get("/t/Bad%7CTitle")
        slash = await client.get("/t/AC%2FDC")

    for response in (too_long, forbidden, slash):
        assert response.status_code == 200
        assert 'content="noindex,follow"' in response.text


async def test_the_listing_gets_its_own_head_with_and_without_the_trailing_slash(
    fake_redis, settings
) -> None:
    async with app_client(_app(fake_redis, settings)) as client:
        with_slash = await client.get("/t/")
        without = await client.get("/t")

    for response in (with_slash, without):
        assert response.status_code == 200
        assert "<title>Dossiers - WKE</title>" in response.text
        assert f'rel="canonical" href="{BASE}/t/"' in response.text


async def test_the_page_is_revalidated_with_its_etag(fake_redis, redis_client, settings) -> None:
    await _store(fake_redis, redis_client)

    async with app_client(_app(fake_redis, settings)) as client:
        first = await client.get("/t/Jesus")
        again = await client.get("/t/Jesus", headers={"If-None-Match": first.headers["etag"]})
        changed = await client.get("/t/Other", headers={"If-None-Match": first.headers["etag"]})

    assert again.status_code == 304
    assert again.content == b""
    assert again.headers["cache-control"] == "no-cache"
    assert changed.status_code == 200


async def test_head_requests_are_answered(fake_redis, settings) -> None:
    async with app_client(_app(fake_redis, settings)) as client:
        response = await client.head("/t/Jesus")

    assert response.status_code == 200


async def test_without_the_shell_the_answer_is_503_not_a_broken_page(
    fake_redis, redis_client, settings
) -> None:
    await _store(fake_redis, redis_client)

    async with app_client(_app(fake_redis, settings, status=502)) as client:
        built = await client.get("/t/Jesus")
        listing = await client.get("/t/")

    for response in (built, listing):
        assert response.status_code == 503
        assert response.headers["retry-after"] == "30"
        assert "<html" not in response.text


async def test_the_shell_is_fetched_once_for_many_pages(fake_redis, redis_client, settings) -> None:
    await _store(fake_redis, redis_client)
    asked: list[str] = []

    async with app_client(_app(fake_redis, settings, requests=asked)) as client:
        await client.get("/t/Jesus")
        await client.get("/t/Ghost")
        await client.get("/t/")

    assert asked == ["/index.html"]


async def test_a_stale_dossier_is_served_without_queueing_a_rebuild(
    fake_redis, redis_client, settings
) -> None:
    await _store(fake_redis, redis_client)
    await redis_client.set(keys.latest_rev(FIXTURE.topic.page_id), "999999999999")

    async with app_client(_app(fake_redis, settings)) as client:
        response = await client.get("/t/Jesus")

    assert response.status_code == 200
    assert await fake_redis.llen(keys.QUEUE_BACKGROUND) == 0
    assert await fake_redis.llen(keys.QUEUE_INTERACTIVE) == 0


async def test_a_dossier_under_another_pipeline_version_is_not_served(
    fake_redis, redis_client, settings
) -> None:
    await seed_dossier(redis_client, FIXTURE, pipeline_version=f"{PIPELINE_VERSION}-old")
    await fake_redis.hset(
        keys.TRACKED_PAGE_IDS, normalize_title(FACTORY_TITLE), str(FIXTURE.topic.page_id)
    )

    async with app_client(_app(fake_redis, settings)) as client:
        response = await client.get("/t/Jesus")

    assert 'content="noindex,follow"' in response.text
