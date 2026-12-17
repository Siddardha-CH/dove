"""Drives the real UI classes with mock interactions (no network)."""
import asyncio, os, tempfile, time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

os.environ["BALLOTBOT_DB"] = os.path.join(tempfile.mkdtemp(), "db.json")
import bot as B
import voting as v
from store import Store


def fake_interaction(uid, guild=1):
    i = MagicMock()
    i.user = SimpleNamespace(id=uid)
    i.guild_id = guild
    i.permissions = SimpleNamespace(manage_guild=False)
    i.client = MagicMock()
    i.response.send_message = AsyncMock(); i.response.edit_message = AsyncMock()
    i.response.send_modal = AsyncMock(); i.response.defer = AsyncMock()
    i.followup.send = AsyncMock()
    return i


def last_text(i):
    c = i.response.send_message.call_args
    return (c.args[0] if c.args else c.kwargs.get("content", ""))


async def main():
    ch = ["Memphis", "Nashville", "Chattanooga", "Knoxville"]
    # ---------- ranking election (IRV)
    e = await B.store.create(guild_id=1, channel_id=10, creator_id=99, title="Capital?",
                             rule_key="irv", ballot_kind="ranking", candidates=ch, options={})
    e.message_id = 555
    B.poll_view(e)                       # DynamicItems construct inside a View
    assert "1." in str(B.poll_embed(e).fields[0].value)

    async def vote_ranking(uid, text):
        i = fake_interaction(uid)
        await B.VoteButton(e.id).callback(i)
        modal = i.response.send_modal.call_args.args[0]
        modal.field._value = text
        i2 = fake_interaction(uid)
        await modal.on_submit(i2)
        return last_text(i2)

    print(await vote_ranking(1, "1 > 2 > 3 > 4"))
    print(await vote_ranking(2, "Nash > mem"))
    print(await vote_ranking(3, "3 > 3"))                # error: duplicate
    print(await vote_ranking(4, "zzz"))                  # error: unknown
    print(await vote_ranking(1, "2 = 1 > 4"))            # re-vote w/ tie + partial
    assert len(e.ballots) == 2, e.ballots

    # modal is prefilled with the previous ballot on re-vote
    i = fake_interaction(1); await B.VoteButton(e.id).callback(i)
    print("prefill:", i.response.send_modal.call_args.args[0].field.default)

    # "My ballot"
    i = fake_interaction(2); await B.MyBallotButton(e.id).callback(i); print(last_text(i))
    i = fake_interaction(77); await B.MyBallotButton(e.id).callback(i); print(last_text(i))

    # non-creator can't close
    i = fake_interaction(5); await B.CloseButton(e.id).callback(i); print(last_text(i))
    # wrong guild can't see it
    i = fake_interaction(5, guild=2); await B.VoteButton(e.id).callback(i); print("other guild:", last_text(i))

    # creator closes; poll message edit is attempted with results embed
    msg = MagicMock(); msg.edit = AsyncMock()
    chan = MagicMock(); chan.fetch_message = AsyncMock(return_value=msg)
    bot_mock = MagicMock(); bot_mock.get_channel.return_value = chan
    await B.close_election(bot_mock, e)
    emb = msg.edit.call_args.kwargs["embeds"]
    print("closed ->", emb[-1].description, "|", emb[-1].fields[0].value.replace("\n", " ; "))
    i = fake_interaction(1); await B.VoteButton(e.id).callback(i); print("after close:", last_text(i))

    # compare
    res = v.compare_rankings(list(e.ballots.values()), e.candidates)
    ce = B.compare_embed(e, res); print(ce.description, [f.name for f in ce.fields])

    # ---------- other ballot kinds
    for rule, kind, opts in [("plurality","single",{}),("veto","veto",{}),("approval","approval",{}),
                             ("range","grades",{"max_grade":10}),("majority_judgment","grades",{"max_grade":10}),
                             ("kapproval","ranking",{"k":2}),("positional","ranking",{"points":[3,2,1]})]:
        x = await B.store.create(guild_id=1, channel_id=10, creator_id=99, title=rule, rule_key=rule,
                                 ballot_kind=kind, candidates=ch[:3], options=opts)
        if kind in ("single","veto"):
            for uid, idx in [(1,0),(2,1),(3,1)]:
                i = fake_interaction(uid); await B.VoteButton(x.id).callback(i)
                view = i.response.send_message.call_args.kwargs["view"]
                view.select._values = [str(idx)]
                i2 = fake_interaction(uid); await view.on_select(i2)
        elif kind == "approval":
            for uid, idxs in [(1,[0,1]),(2,[1]),(3,[])]:
                i = fake_interaction(uid); await B.VoteButton(x.id).callback(i)
                view = i.response.send_message.call_args.kwargs["view"]
                view.select._values = [str(j) for j in idxs]
                await view.on_select(fake_interaction(uid))
        elif rule in ("range","majority_judgment"):
            for uid, g in [(1,"Memphis: 9\nNashville: 2\nChattanooga: 5"),(2,"Memphis: 3\nNashville: 8\nChattanooga: 5"),(3,"Memphis: 7, Nashville: 7, Chattanooga: 1")]:
                i = fake_interaction(uid); await B.VoteButton(x.id).callback(i)
                m = i.response.send_modal.call_args.args[0]; m.field._value = g
                i2 = fake_interaction(uid); await m.on_submit(i2)
                assert "Recorded" in last_text(i2), last_text(i2)
        else:
            for uid, r in [(1,"1>2>3"),(2,"2>3>1"),(3,"2>1>3")]:
                i = fake_interaction(uid); await B.VoteButton(x.id).callback(i)
                m = i.response.send_modal.call_args.args[0]; m.field._value = r
                i2 = fake_interaction(uid); await m.on_submit(i2)
                assert "Recorded" in last_text(i2), last_text(i2)
        # strict-only rules reject ties
        if kind == "ranking":
            i = fake_interaction(9); await B.VoteButton(x.id).callback(i)
            m = i.response.send_modal.call_args.args[0]; m.field._value = "1 = 2 > 3"
            i2 = fake_interaction(9); await m.on_submit(i2); assert "strict" in last_text(i2)
        out = B.tally(x)
        print(f"{rule:18s}", out.winners, out.scores, out.error or "")

    # ---------- persistence across a "restart"
    reloaded = Store(B.store.path)
    assert len(reloaded.elections) == len(B.store.elections)
    assert reloaded.get(e.id).status == "closed" and len(reloaded.get(e.id).ballots) == 2
    print("persistence OK;", len(reloaded.elections), "elections reloaded")

    # auto-close
    y = await B.store.create(guild_id=1, channel_id=10, creator_id=99, title="t", rule_key="plurality",
                             ballot_kind="single", candidates=ch, options={}, closes_at=time.time()-1)
    for z in B.store.open_elections():
        if z.closes_at and z.closes_at <= time.time(): await B.close_election(bot_mock, z)
    assert y.status == "closed"; print("auto-close OK")

asyncio.run(main())
