import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord

import bot
from store import OptionSubmission, Store


def _interaction(user_id, channel=None, *, manage_guild=False):
    interaction = MagicMock()
    interaction.guild_id = 1
    interaction.channel_id = 10
    interaction.user = SimpleNamespace(id=user_id, display_name=f"User {user_id}")
    interaction.permissions = SimpleNamespace(manage_guild=manage_guild)
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.client.get_channel.return_value = channel
    interaction.client.fetch_channel = AsyncMock(return_value=channel)
    return interaction


def _election(store, **kwargs):
    defaults = {
        "guild_id": 1,
        "channel_id": 10,
        "creator_id": 99,
        "title": "Feature test",
        "rule_key": "plurality",
        "ballot_kind": "single",
        "candidates": ["Alpha", "Beta"],
        "options": {},
        "status": "open",
    }
    defaults.update(kwargs)
    return asyncio.run(store.create(**defaults))


def test_proxy_commands_have_valid_descriptions():
    for command in (bot.proxy, bot.proxies):
        assert 1 <= len(command.description) <= 100


def test_proxy_delegation_counts_proxy_ballot_and_reverts_after_revocation(
    tmp_path, monkeypatch
):
    store = Store(str(tmp_path / "elections.json"))
    election = _election(store)
    election.ballots = {"100": "Alpha", "200": "Beta", "300": "Beta"}
    election.procurations = {"200": "100"}
    monkeypatch.setattr(bot, "store", store)

    assert sorted(bot._get_proxy_effective_ballots(election)) == ["Alpha", "Beta", "Beta"]

    interaction = _interaction(200)
    asyncio.run(bot.proxy.callback(interaction, election.id, "0"))

    assert "200" not in election.procurations
    assert sorted(bot._get_proxy_effective_ballots(election)) == ["Alpha", "Beta", "Beta"]
    assert Store(store.path).get(election.id).procurations == {}


def test_proxy_holder_can_cast_different_ballots_for_multiple_delegators(
    tmp_path, monkeypatch
):
    store = Store(str(tmp_path / "elections.json"))
    election = _election(store)
    election.ballots = {"100": "Alpha"}
    election.procurations = {"200": "100", "300": "100"}
    monkeypatch.setattr(bot, "store", store)
    monkeypatch.setattr(bot, "schedule_refresh", lambda *_: None)

    assert asyncio.run(
        bot._save_ballot(_interaction(100), election, "Beta", ballot_owner="200")
    )
    assert asyncio.run(
        bot._save_ballot(_interaction(100), election, "Alpha", ballot_owner="300")
    )

    assert sorted(bot._get_proxy_effective_ballots(election)) == ["Alpha", "Alpha", "Beta"]
    persisted = Store(store.path).get(election.id)
    assert persisted.proxy_ballots == {"100": {"200": "Beta", "300": "Alpha"}}


def test_proxy_ballot_picker_pages_through_unlimited_delegations(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "elections.json"))
    election = _election(store)
    monkeypatch.setattr(bot, "store", store)
    givers = [str(user_id) for user_id in range(1000, 1050)]
    view = bot.ProxyBallotView(election, givers)

    assert [option.value for option in view.select.options] == ["self", *givers[:24]]
    assert len(view.select.options) == 25
    assert view.previous_button.disabled
    assert not view.next_button.disabled

    interaction = _interaction(99)
    asyncio.run(view.next_page(interaction))
    assert [option.value for option in view.select.options] == givers[24:48]
    assert not view.previous_button.disabled
    assert not view.next_button.disabled

    asyncio.run(view.next_page(interaction))
    assert [option.value for option in view.select.options] == givers[48:]
    assert view.next_button.disabled


def test_dummy_election_retains_every_ballot(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "elections.json"))
    election = _election(store, dummy=True)
    monkeypatch.setattr(bot, "store", store)
    monkeypatch.setattr(bot, "schedule_refresh", lambda *_: None)

    asyncio.run(bot._save_ballot(_interaction(100), election, "Alpha"))
    asyncio.run(bot._save_ballot(_interaction(100), election, "Beta"))

    assert election.ballots == {"100": ["Alpha", "Beta"]}
    assert bot._get_proxy_effective_ballots(election) == ["Alpha", "Beta"]
    persisted = Store(store.path).get(election.id)
    assert persisted.dummy is True
    assert persisted.ballots == {"100": ["Alpha", "Beta"]}


def test_two_round_results_embed_shows_both_tallies(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "elections.json"))
    election = _election(
        store,
        rule_key="two_round",
        ballot_kind="ranking",
        candidates=["Alpha", "Beta", "Gamma"],
    )
    election.ballots = {
        str(index): ranking
        for index, ranking in enumerate(
            [
                [["Alpha"], ["Beta"], ["Gamma"]],
                [["Alpha"], ["Beta"], ["Gamma"]],
                [["Alpha"], ["Beta"], ["Gamma"]],
                [["Beta"], ["Gamma"], ["Alpha"]],
                [["Beta"], ["Gamma"], ["Alpha"]],
                [["Gamma"], ["Beta"], ["Alpha"]],
                [["Gamma"], ["Beta"], ["Alpha"]],
            ]
        )
    }
    monkeypatch.setattr(bot, "store", store)

    embed = bot.results_embed(election, bot.tally(election))
    round_fields = {field.name: field.value for field in embed.fields}

    assert round_fields["Round 1 — first-choice plurality"].endswith(
        "`3.` **Gamma** — 2 votes"
    )
    assert round_fields["Round 2 — runoff between the top two"].startswith(
        "`1.` **Beta** — 4 votes"
    )


def test_proxy_command_rejects_self_and_cycles(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "elections.json"))
    election = _election(store)
    monkeypatch.setattr(bot, "store", store)

    asyncio.run(bot.proxy.callback(_interaction(100), election.id, "100"))
    assert election.procurations == {}

    asyncio.run(bot.proxy.callback(_interaction(100), election.id, "200"))
    asyncio.run(bot.proxy.callback(_interaction(200), election.id, "100"))

    assert election.procurations == {"100": "200"}

    poller = _interaction(99)
    asyncio.run(bot.proxies.callback(poller, election.id))
    proxy_list = poller.response.send_message.await_args.args[0]
    assert "<@100>" in proxy_list and "<@200>" in proxy_list

    regular_voter = _interaction(300)
    asyncio.run(bot.proxies.callback(regular_voter, election.id))
    assert "Only the creator" in regular_voter.response.send_message.await_args.args[0]


def test_proxy_voter_can_review_delegated_ballot_and_must_revoke_before_voting(
    tmp_path, monkeypatch
):
    store = Store(str(tmp_path / "elections.json"))
    election = _election(store)
    election.ballots["100"] = "Beta"
    election.procurations["200"] = "100"
    monkeypatch.setattr(bot, "store", store)

    interaction = _interaction(200)
    asyncio.run(bot.MyBallotButton(election.id).callback(interaction))
    assert "Your proxy's ballot" in interaction.response.send_message.await_args.args[0]
    assert "Beta" in interaction.response.send_message.await_args.args[0]

    interaction = _interaction(200)
    asyncio.run(bot.VoteButton(election.id).callback(interaction))
    assert "Revoke your proxy" in interaction.response.send_message.await_args.args[0]


def test_option_recap_retains_review_history_after_proposal_messages_are_cleared(
    tmp_path, monkeypatch
):
    store = Store(str(tmp_path / "elections.json"))
    election = _election(store, status="submitting")
    channel = MagicMock()
    messages = {}
    next_message_id = iter((701, 702))

    async def send_message(**kwargs):
        message = MagicMock()
        message.id = next(next_message_id)
        message.edit = AsyncMock()
        message.embeds = [discord.Embed(title="Option submission")]
        messages[message.id] = message
        return message

    channel.send = AsyncMock(side_effect=send_message)
    channel.fetch_message = AsyncMock(side_effect=lambda message_id: messages[message_id])
    monkeypatch.setattr(bot, "store", store)
    monkeypatch.setattr(bot, "schedule_refresh", lambda *_: None)

    asyncio.run(
        bot.suggest.callback(
            _interaction(201, channel), election.id, "Accepted idea", "A useful change."
        )
    )
    asyncio.run(
        bot.suggest.callback(_interaction(202, channel), election.id, "Rejected idea", None)
    )
    asyncio.run(bot.approve_option.callback(_interaction(99, channel), election.id, 1))
    asyncio.run(bot.reject_option.callback(_interaction(99, channel), election.id, 2))
    election.proposal_message_ids.clear()

    persisted = Store(store.path).get(election.id)
    assert [(item.review_status, item.reviewed_by) for item in persisted.option_submissions] == [
        ("approved", "99"),
        ("rejected", "99"),
    ]
    assert [message.edit.await_count for message in messages.values()] == [1, 1]

    interaction = _interaction(300, channel)
    asyncio.run(bot.option_recap.callback(interaction, election.id))
    recap = interaction.response.send_message.await_args.args[0]
    assert "Accepted idea" in recap and "Rejected idea" in recap
    assert "Approved" in recap and "Rejected" in recap
    assert "<@99>" in recap
    assert "201" not in recap and "202" not in recap
    assert "A member" in recap
    for message in messages.values():
        reviewed_embed = message.edit.await_args.kwargs["embed"]
        assert any(
            field.name == "Review status" and "<@99>" in field.value
            for field in reviewed_embed.fields
        )

    poller_interaction = _interaction(99, channel)
    asyncio.run(bot.option_recap.callback(poller_interaction, election.id))
    poller_recap = poller_interaction.response.send_message.await_args.args[0]
    assert "<@201>" in poller_recap and "<@202>" in poller_recap
    assert "A member" not in poller_recap


def test_option_review_buttons_parse_persistent_custom_ids(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "elections.json"))
    election = _election(store, status="submitting")
    monkeypatch.setattr(bot, "store", store)

    for button_type, action in (
        (bot.AcceptOptionButton, "accept"),
        (bot.RejectOptionButton, "reject"),
    ):
        custom_id = f"option:{action}:{election.id}:17"
        match = button_type(election.id, 17).template.fullmatch(custom_id)
        assert match is not None
        button = asyncio.run(button_type.from_custom_id(None, None, match))
        assert button.election_id == election.id
        assert button.submission_id == 17
        assert button.item.custom_id == custom_id

    persistent_view = discord.ui.View(timeout=None)
    persistent_view.add_item(bot.AcceptOptionButton(election.id, 17))
    persistent_view.add_item(bot.RejectOptionButton(election.id, 17))
    assert persistent_view.is_persistent()


def test_setup_hook_registers_option_review_dynamic_items(monkeypatch):
    monkeypatch.delenv("DEV_GUILD_ID", raising=False)
    ballot_bot = bot.BallotBot()
    registered = MagicMock()
    ballot_bot.add_dynamic_items = registered
    ballot_bot.tree.sync = AsyncMock(return_value=[])
    ballot_bot.auto_close.start = MagicMock()

    asyncio.run(ballot_bot.setup_hook())

    assert registered.call_args.args == (
        bot.VoteButton,
        bot.MyBallotButton,
        bot.CloseButton,
        bot.AcceptOptionButton,
        bot.RejectOptionButton,
    )


def test_option_review_buttons_after_restart_only_change_encoded_submission(
    tmp_path, monkeypatch
):
    store = Store(str(tmp_path / "elections.json"))
    election = _election(store, status="submitting")
    first = OptionSubmission(1, "First proposal", "First description", "201")
    second = OptionSubmission(2, "Second proposal", "Second description", "202")
    election.pending_options.extend((first, second))
    monkeypatch.setattr(bot, "store", store)
    monkeypatch.setattr(store, "save", AsyncMock())
    monkeypatch.setattr(bot, "_update_submission_message", AsyncMock())
    refresh_poll = AsyncMock()
    monkeypatch.setattr(bot, "_refresh_poll_message", refresh_poll)

    accept_id = bot.AcceptOptionButton(election.id, 1).template.fullmatch(
        f"option:accept:{election.id}:1"
    )
    accept = asyncio.run(bot.AcceptOptionButton.from_custom_id(None, None, accept_id))
    asyncio.run(accept.callback(_interaction(99)))

    assert election.candidates == ["Alpha", "Beta", "First proposal"]
    assert election.pending_options == [second]
    assert first.review_status == "approved"
    assert first.reviewed_by == "99"
    assert election.option_submitters == {"First proposal": "201"}
    assert election.option_descriptions == {"First proposal": "First description"}
    refresh_poll.assert_awaited_once()

    reject_id = bot.RejectOptionButton(election.id, 2).template.fullmatch(
        f"option:reject:{election.id}:2"
    )
    reject = asyncio.run(bot.RejectOptionButton.from_custom_id(None, None, reject_id))
    asyncio.run(reject.callback(_interaction(99)))

    assert election.candidates == ["Alpha", "Beta", "First proposal"]
    assert not election.pending_options
    assert second.review_status == "rejected"
    assert second.reviewed_by == "99"
    assert refresh_poll.await_count == 1


def test_option_review_buttons_reject_unauthorized_stale_and_wrong_guild_ids(
    tmp_path, monkeypatch
):
    store = Store(str(tmp_path / "elections.json"))
    election = _election(store, status="submitting")
    proposal = OptionSubmission(1, "Proposal", "", "201")
    election.pending_options.append(proposal)
    monkeypatch.setattr(bot, "store", store)
    monkeypatch.setattr(store, "save", AsyncMock())
    monkeypatch.setattr(bot, "_update_submission_message", AsyncMock())
    monkeypatch.setattr(bot, "_refresh_poll_message", AsyncMock())

    unauthorized = _interaction(201)
    asyncio.run(bot.AcceptOptionButton(election.id, 1).callback(unauthorized))
    assert election.pending_options == [proposal]
    assert "Only the poller" in unauthorized.response.send_message.await_args.args[0]

    stale = _interaction(99)
    asyncio.run(bot.RejectOptionButton(election.id, 999).callback(stale))
    assert election.pending_options == [proposal]
    assert "Option submission not found." in stale.response.send_message.await_args.args[0]

    wrong_guild = _interaction(99)
    wrong_guild.guild_id = 2
    asyncio.run(bot.AcceptOptionButton(election.id, 1).callback(wrong_guild))
    assert election.pending_options == [proposal]
    assert "Election not found." in wrong_guild.response.send_message.await_args.args[0]
