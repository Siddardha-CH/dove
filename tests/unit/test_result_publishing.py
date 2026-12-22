import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import bot
import voting
from store import Store


def _candidates(length):
    return [f"Option {index:02} " + "x" * (length - len(f"Option {index:02} ")) for index in range(25)]


def _election(store, candidates):
    election = asyncio.run(
        store.create(
            guild_id=1,
            channel_id=10,
            creator_id=99,
            title="Large poll",
            rule_key="plurality",
            ballot_kind="single",
            candidates=candidates,
            options={},
            closes_at=time.time() - 1,
        )
    )
    election.message_id = 123
    election.ballots = {"100": candidates[0]}
    return election


def _client_and_channel():
    message = MagicMock()
    message.edit = AsyncMock()
    channel = MagicMock()
    channel.fetch_message = AsyncMock(return_value=message)
    channel.send = AsyncMock()
    client = MagicMock()
    client.get_channel.return_value = channel
    return client, channel, message


def _assert_embeds_within_limits(embeds):
    assert embeds
    for embed in embeds:
        assert len(embed) <= 6000
        assert len(embed.fields) <= 25
        assert len(embed.title or "") <= 256
        assert len(embed.description or "") <= 4096
        assert all(
            len(field.name) <= 256 and len(field.value) <= 1024 for field in embed.fields
        )


def test_close_publishes_large_results_separately_from_poll(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "elections.json"))
    candidates = _candidates(60)
    election = _election(store, candidates)
    monkeypatch.setattr(bot, "store", store)
    client, channel, message = _client_and_channel()

    asyncio.run(bot.close_election(client, election))

    edit = message.edit.await_args.kwargs
    assert "embed" in edit and "embeds" not in edit
    assert edit["view"] is None
    _assert_embeds_within_limits([edit["embed"]])
    assert len(channel.send.await_args_list) == 1
    results = [call.kwargs["embed"] for call in channel.send.await_args_list]
    _assert_embeds_within_limits(results)
    assert all(candidate in str(results[0].to_dict()) for candidate in candidates)


def test_large_result_is_paginated_without_losing_candidates(tmp_path):
    store = Store(str(tmp_path / "elections.json"))
    candidates = _candidates(150)
    election = _election(store, candidates)
    outcome = voting.Outcome(
        "plurality",
        [candidates[0]],
        [[candidate] for candidate in candidates],
        None,
    )

    client, channel, _ = _client_and_channel()
    asyncio.run(bot._publish_results(client, election, outcome))

    pages = [call.kwargs["embed"] for call in channel.send.await_args_list]
    assert len(pages) > 1
    assert channel.send.await_count == len(pages)
    _assert_embeds_within_limits(pages)
    serialized = "\n".join(str(page.to_dict()) for page in pages)
    assert all(candidate in serialized for candidate in candidates)
    assert "continued" in pages[1].title


@pytest.mark.parametrize("route", ["button", "slash", "scheduled"])
def test_each_close_route_publishes_results_once(tmp_path, monkeypatch, route):
    store = Store(str(tmp_path / "elections.json"))
    election = _election(store, ["Alpha", "Beta"])
    monkeypatch.setattr(bot, "store", store)
    client, channel, _ = _client_and_channel()

    if route == "button":
        interaction = SimpleNamespace(
            client=client,
            guild_id=1,
            user=SimpleNamespace(id=99),
            permissions=SimpleNamespace(manage_guild=False),
            response=SimpleNamespace(defer=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
        )
        asyncio.run(bot.CloseButton(election.id).callback(interaction))
    elif route == "slash":
        interaction = SimpleNamespace(
            client=client,
            guild_id=1,
            user=SimpleNamespace(id=99),
            permissions=SimpleNamespace(manage_guild=False),
            response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
        )
        asyncio.run(bot.close.callback(interaction, election.id))
        interaction.followup.send.assert_awaited_once()
        assert interaction.followup.send.await_args.kwargs["ephemeral"] is True
    else:
        asyncio.run(bot.BallotBot.auto_close.coro(client))

    assert election.status == "closed"
    assert channel.send.await_count == 1
    _assert_embeds_within_limits([channel.send.await_args.kwargs["embed"]])
