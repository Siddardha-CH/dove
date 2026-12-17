"""
Discord voting bot. Every tally is computed by the `whalrus` library (voting.py wraps it).

Run:  python bot.py        (needs DISCORD_TOKEN in the environment or a .env file)
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

import voting as v
from store import Election, Store

log = logging.getLogger("ballotbot")

COLOR = 0x5865F2
GOLD = 0xF1C40F
GREY = 0x95A5A6

store = Store(os.environ.get("BALLOTBOT_DB", "elections.json"))


# ============================================================================
# Embeds
# ============================================================================
def _instructions(e: Election) -> str:
    spec = v.RULES[e.rule_key]
    k = e.ballot_kind
    if k == "single":
        return "Press **Vote** and pick the one candidate you support."
    if k == "veto":
        return "Press **Vote** and pick the one candidate you want to **veto**."
    if k == "approval":
        return "Press **Vote** and select **every** candidate you approve of."
    if k == "grades":
        return (f"Press **Vote** and give each candidate a grade from **0** (worst) to "
                f"**{e.options.get('max_grade', 10)}** (best).")
    # ranking
    extra = ""
    if spec.strict_only:
        extra = " This rule needs a **complete, strict** ranking (use `>` only)."
    else:
        extra = (" Use `=` for ties and leave out candidates you don't care about: "
                 "they're ranked below everyone you list.")
    return ("Press **Vote** and rank candidates from best to worst, e.g. `2 > 1 = 3 > 4` "
            "(numbers or names)." + extra)


def poll_embed(e: Election) -> discord.Embed:
    spec = v.RULES[e.rule_key]
    em = discord.Embed(title=f"🗳️ {e.title}", color=COLOR if e.is_open else GREY,
                       description=_instructions(e))
    em.add_field(name="Candidates",
                 value="\n".join(f"`{i}.` {c}" for i, c in enumerate(e.candidates, 1)), inline=False)
    rule_line = spec.label
    if e.rule_key == "kapproval":
        rule_line += f" (k = {e.options['k']})"
    if e.rule_key == "positional":
        rule_line += f" (points: {', '.join(map(str, e.options['points']))})"
    em.add_field(name="Voting rule", value=f"**{rule_line}**\n{spec.blurb}", inline=False)
    footer = f"Election #{e.id} • {len(e.ballots)} ballot(s) cast"
    if e.closes_at and e.is_open:
        em.add_field(name="Closes", value=f"<t:{int(e.closes_at)}:R>", inline=True)
    em.set_footer(text=footer + " • Ballots are secret; you can re-vote until the poll closes.")
    if e.status == "cancelled":
        em.description = "~~" + em.description + "~~\n**This election was cancelled.**"
    return em


def _rank_lines(outcome: v.Outcome) -> str:
    lines, pos = [], 1
    for level in outcome.order:
        names = ", ".join(f"**{c}**" for c in level)
        score = ""
        if outcome.scores:
            vals = {outcome.scores.get(c) for c in level}
            if len(vals) == 1 and None not in vals:
                score = f" — {vals.pop()}"
        medal = "🏆 " if pos == 1 else ""
        tie = " *(tied)*" if len(level) > 1 else ""
        lines.append(f"`{pos}.` {medal}{names}{tie}{score}")
        pos += len(level)
    return "\n".join(lines)


def results_embed(e: Election, outcome: v.Outcome) -> discord.Embed:
    spec = v.RULES[e.rule_key]
    if outcome.error:
        return discord.Embed(title=f"🗳️ {e.title} — no result", color=GREY,
                             description=outcome.error)
    if len(outcome.winners) == 1:
        head = f"🏆 **{outcome.winners[0]}** wins!"
    else:
        head = ("🤝 **Tie** between " + ", ".join(f"**{w}**" for w in outcome.winners) + ".")
    em = discord.Embed(title=f"🗳️ {e.title} — results", description=head, color=GOLD)
    em.add_field(name="Full ranking", value=_rank_lines(outcome)[:1024], inline=False)
    em.add_field(name="Rule", value=spec.label, inline=True)
    em.add_field(name="Ballots", value=str(len(e.ballots)), inline=True)
    if len(outcome.winners) > 1:
        em.set_footer(text="Whalrus reports all co-winners. Decide the tie however your group prefers.")
    return em


def compare_embed(e: Election, results: dict[str, v.Outcome]) -> discord.Embed:
    by_winner: dict[str, list[str]] = {}
    for label, o in results.items():
        if o.error:
            by_winner.setdefault("⚠️ error", []).append(label)
            continue
        key = " / ".join(o.winners) + (" (tie)" if len(o.winners) > 1 else "")
        by_winner.setdefault(key, []).append(label)
    em = discord.Embed(title=f"⚖️ {e.title} — same ballots, different rules", color=COLOR)
    distinct = len([k for k in by_winner if not k.startswith("⚠️")])
    em.description = ("All rules agree." if distinct == 1
                      else f"**{distinct}** different outcomes depending on the rule used:")
    for winner, rules in sorted(by_winner.items(), key=lambda kv: -len(kv[1])):
        em.add_field(name=f"{winner}  ({len(rules)})", value="\n".join(f"• {r}" for r in rules)[:1024],
                     inline=False)
    return em


# ============================================================================
# Voting UI
# ============================================================================
async def _refresh_poll_message(bot: commands.Bot, e: Election, *, final: discord.Embed | None = None):
    if not e.message_id:
        return
    try:
        channel = bot.get_channel(e.channel_id) or await bot.fetch_channel(e.channel_id)
        msg = await channel.fetch_message(e.message_id)
        if final is not None or not e.is_open:
            await msg.edit(embeds=[poll_embed(e)] + ([final] if final else []), view=None)
        else:
            await msg.edit(embed=poll_embed(e))
    except (discord.NotFound, discord.Forbidden, discord.HTTPException) as exc:
        log.warning("Couldn't update poll message for election %s: %s", e.id, exc)


_refresh_tasks: dict[int, asyncio.Task] = {}


def schedule_refresh(bot: commands.Bot, e: Election):
    """Debounced: at most one message edit every few seconds per election."""
    if e.id in _refresh_tasks and not _refresh_tasks[e.id].done():
        return

    async def later():
        await asyncio.sleep(4)
        await _refresh_poll_message(bot, store.get(e.id))

    _refresh_tasks[e.id] = asyncio.create_task(later())


async def _save_ballot(interaction: discord.Interaction, e: Election, data) -> bool:
    if not e.is_open:
        await interaction.response.send_message("This election is closed.", ephemeral=True)
        return False
    e.ballots[str(interaction.user.id)] = data
    await store.save()
    schedule_refresh(interaction.client, e)
    return True


def describe_ballot(e: Election, data) -> str:
    k = e.ballot_kind
    if k in ("single", "veto"):
        return f"{'Veto' if k == 'veto' else 'Vote'}: **{data}**"
    if k == "approval":
        return "Approved: " + (", ".join(f"**{c}**" for c in data) if data else "*nobody*")
    if k == "grades":
        return "\n".join(f"• {c}: **{g}**" for c, g in data.items())
    return " > ".join(" = ".join(f"**{c}**" for c in level) for level in data)


class PickOneView(discord.ui.View):
    def __init__(self, e: Election):
        super().__init__(timeout=300)
        self.election_id = e.id
        verb = "veto" if e.ballot_kind == "veto" else "vote for"
        self.select = discord.ui.Select(
            placeholder=f"Choose the candidate to {verb}…",
            options=[discord.SelectOption(label=c[:100], value=str(i)) for i, c in enumerate(e.candidates)])
        self.select.callback = self.on_select
        self.add_item(self.select)

    async def on_select(self, interaction: discord.Interaction):
        e = store.get(self.election_id)
        choice = e.candidates[int(self.select.values[0])]
        if await _save_ballot(interaction, e, choice):
            await interaction.response.edit_message(
                content=f"✅ Recorded. {describe_ballot(e, choice)}\n*You can change it by pressing Vote again.*",
                view=None)


class ApprovalView(discord.ui.View):
    def __init__(self, e: Election, current: list[str] | None):
        super().__init__(timeout=300)
        self.election_id = e.id
        current = current or []
        self.select = discord.ui.Select(
            placeholder="Select every candidate you approve of…", min_values=0,
            max_values=len(e.candidates),
            options=[discord.SelectOption(label=c[:100], value=str(i), default=c in current)
                     for i, c in enumerate(e.candidates)])
        self.select.callback = self.on_select
        self.add_item(self.select)

    async def on_select(self, interaction: discord.Interaction):
        e = store.get(self.election_id)
        data = [e.candidates[int(i)] for i in sorted(self.select.values, key=int)]
        if await _save_ballot(interaction, e, data):
            await interaction.response.edit_message(
                content=f"✅ Recorded. {describe_ballot(e, data)}\n*Use the menu again to change it.*",
                view=ApprovalView(e, data))


class RankingModal(discord.ui.Modal):
    def __init__(self, e: Election, current):
        super().__init__(title=f"Rank: {e.title}"[:45])
        self.election_id = e.id
        default = describe_plain_ranking(current) if current else ""
        self.field = discord.ui.TextInput(
            label="Best > … > worst  (use = for ties)", style=discord.TextStyle.paragraph,
            placeholder="e.g.  2 > 1 = 3 > 4", default=default, required=True, max_length=1500)
        self.add_item(self.field)

    async def on_submit(self, interaction: discord.Interaction):
        e = store.get(self.election_id)
        spec = v.RULES[e.rule_key]
        try:
            ranking = v.parse_ranking(self.field.value, e.candidates, spec.strict_only)
        except v.BallotError as err:
            return await interaction.response.send_message(
                f"❌ {err}\nExample: `{_example_ranking(e)}`", ephemeral=True)
        if await _save_ballot(interaction, e, ranking):
            await interaction.response.send_message(
                f"✅ Recorded.\n{describe_ballot(e, ranking)}", ephemeral=True)


class GradesModal(discord.ui.Modal):
    def __init__(self, e: Election, current):
        mg = e.options.get("max_grade", 10)
        super().__init__(title=f"Grade: {e.title}"[:45])
        self.election_id = e.id
        lines = [f"{c}: {current[c] if current and c in current else ''}" for c in e.candidates]
        self.field = discord.ui.TextInput(
            label=f"Grade each candidate 0–{mg}", style=discord.TextStyle.paragraph,
            default="\n".join(lines), required=True, max_length=4000)
        self.add_item(self.field)

    async def on_submit(self, interaction: discord.Interaction):
        e = store.get(self.election_id)
        try:
            grades = v.parse_grades(self.field.value, e.candidates, e.options.get("max_grade", 10))
        except v.BallotError as err:
            return await interaction.response.send_message(f"❌ {err}", ephemeral=True)
        if await _save_ballot(interaction, e, grades):
            await interaction.response.send_message(
                f"✅ Recorded.\n{describe_ballot(e, grades)}", ephemeral=True)


def describe_plain_ranking(ranking) -> str:
    return " > ".join(" = ".join(level) for level in ranking)


def _example_ranking(e: Election) -> str:
    n = len(e.candidates)
    return " > ".join(str(i) for i in range(1, min(n, 4) + 1))


# ---- persistent buttons (survive restarts via DynamicItem) -----------------
class VoteButton(discord.ui.DynamicItem[discord.ui.Button], template=r"ballot:vote:(?P<id>[0-9]+)"):
    def __init__(self, election_id: int):
        super().__init__(discord.ui.Button(label="Vote", emoji="🗳️", style=discord.ButtonStyle.primary,
                                           custom_id=f"ballot:vote:{election_id}"))
        self.election_id = election_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction):
        e = store.get(self.election_id, interaction.guild_id)
        if not e:
            return await interaction.response.send_message("Election not found.", ephemeral=True)
        if not e.is_open:
            return await interaction.response.send_message("This election is closed.", ephemeral=True)
        current = e.ballots.get(str(interaction.user.id))
        k = e.ballot_kind
        if k in ("single", "veto"):
            view = PickOneView(e)
            msg = "Pick one:" if current is None else f"Your current choice: **{current}**. Pick again to change it:"
            await interaction.response.send_message(msg, view=view, ephemeral=True)
        elif k == "approval":
            await interaction.response.send_message("Select all candidates you approve of:",
                                                    view=ApprovalView(e, current), ephemeral=True)
        elif k == "grades":
            await interaction.response.send_modal(GradesModal(e, current))
        else:
            await interaction.response.send_modal(RankingModal(e, current))


class MyBallotButton(discord.ui.DynamicItem[discord.ui.Button], template=r"ballot:mine:(?P<id>[0-9]+)"):
    def __init__(self, election_id: int):
        super().__init__(discord.ui.Button(label="My ballot", style=discord.ButtonStyle.secondary,
                                           custom_id=f"ballot:mine:{election_id}"))
        self.election_id = election_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction):
        e = store.get(self.election_id, interaction.guild_id)
        if not e:
            return await interaction.response.send_message("Election not found.", ephemeral=True)
        data = e.ballots.get(str(interaction.user.id))
        text = describe_ballot(e, data) if data is not None else "You haven't voted yet."
        await interaction.response.send_message(text, ephemeral=True)


class CloseButton(discord.ui.DynamicItem[discord.ui.Button], template=r"ballot:close:(?P<id>[0-9]+)"):
    def __init__(self, election_id: int):
        super().__init__(discord.ui.Button(label="Close & tally", style=discord.ButtonStyle.danger,
                                           custom_id=f"ballot:close:{election_id}"))
        self.election_id = election_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction):
        e = store.get(self.election_id, interaction.guild_id)
        if not e or not e.is_open:
            return await interaction.response.send_message("Already closed (or not found).", ephemeral=True)
        if not can_manage(interaction, e):
            return await interaction.response.send_message(
                "Only the creator or someone with **Manage Server** can close this.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        await close_election(interaction.client, e)
        await interaction.followup.send("Closed ✅", ephemeral=True)


def poll_view(e: Election) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(VoteButton(e.id))
    view.add_item(MyBallotButton(e.id))
    view.add_item(CloseButton(e.id))
    return view


def can_manage(interaction: discord.Interaction, e: Election) -> bool:
    perms = interaction.permissions if hasattr(interaction, "permissions") else None
    return interaction.user.id == e.creator_id or bool(perms and perms.manage_guild)


# ============================================================================
# Closing / tallying
# ============================================================================
def tally(e: Election) -> v.Outcome:
    return v.evaluate(e.rule_key, e.ballot_kind, list(e.ballots.values()), e.candidates, e.options)


async def close_election(bot: commands.Bot, e: Election):
    if not e.is_open:
        return
    e.status = "closed"
    await store.save()
    outcome = await asyncio.to_thread(tally, e)
    embed = results_embed(e, outcome)
    await _refresh_poll_message(bot, e, final=embed)


# ============================================================================
# Bot + slash commands
# ============================================================================
class BallotBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix=commands.when_mentioned, intents=discord.Intents.default())

    async def setup_hook(self):
        self.add_dynamic_items(VoteButton, MyBallotButton, CloseButton)
        dev_guild = os.environ.get("DEV_GUILD_ID")  # instant command sync while developing
        if dev_guild:
            guild = discord.Object(int(dev_guild))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()
        self.auto_close.start()

    async def on_ready(self):
        log.info("Logged in as %s (%d open elections)", self.user, len(store.open_elections()))

    @tasks.loop(seconds=20)
    async def auto_close(self):
        now = time.time()
        for e in store.open_elections():
            if e.closes_at and e.closes_at <= now:
                try:
                    await close_election(self, e)
                except Exception:
                    log.exception("auto-close failed for %s", e.id)

    @auto_close.before_loop
    async def _wait(self):
        await self.wait_until_ready()


bot = BallotBot()
election = app_commands.Group(name="election", description="Create and run elections with many voting rules",
                              guild_only=True)

RULE_CHOICES = [app_commands.Choice(name=s.label[:100], value=s.key) for s in v.RULES.values()]
assert len(RULE_CHOICES) <= 25  # Discord's limit for static choices


@election.command(name="create", description="Start a new election")
@app_commands.describe(
    title="What are people voting on?",
    candidates="Comma-separated options, e.g. Pizza, Sushi, Tacos",
    rule="The voting rule used to compute the winner",
    k="[k-Approval only] how many top choices count",
    points="[Positional only] points per rank, e.g. 5,3,1",
    max_grade="[Range / Majority Judgment] highest grade (default 10)",
    duration_minutes="Auto-close after this many minutes (optional)")
@app_commands.choices(rule=RULE_CHOICES)
async def create(interaction: discord.Interaction, title: app_commands.Range[str, 1, 150],
                 candidates: str, rule: app_commands.Choice[str],
                 k: app_commands.Range[int, 1, 24] | None = None,
                 points: str | None = None,
                 max_grade: app_commands.Range[int, 1, 100] = 10,
                 duration_minutes: app_commands.Range[int, 1, 60 * 24 * 30] | None = None):
    spec = v.RULES[rule.value]
    try:
        names = v.parse_candidates(candidates)
        options: dict = {}
        if "k" in spec.needs:
            kk = k or 1
            if kk >= len(names):
                raise v.BallotError(f"k must be smaller than the number of candidates ({len(names)}).")
            options["k"] = kk
        if "points" in spec.needs:
            if not points:
                raise v.BallotError("This rule needs the `points` option, e.g. `5,3,1`.")
            options["points"] = v.parse_points(points, len(names))
        if "max_grade" in spec.needs:
            options["max_grade"] = max_grade
    except v.BallotError as err:
        return await interaction.response.send_message(f"❌ {err}", ephemeral=True)

    e = await store.create(
        guild_id=interaction.guild_id, channel_id=interaction.channel_id,
        creator_id=interaction.user.id, title=title, rule_key=spec.key, ballot_kind=spec.ballot,
        candidates=names, options=options,
        closes_at=time.time() + duration_minutes * 60 if duration_minutes else None)
    await interaction.response.send_message(embed=poll_embed(e), view=poll_view(e))
    msg = await interaction.original_response()
    e.message_id = msg.id
    await store.save()


async def _get(interaction: discord.Interaction, election_id: int) -> Election | None:
    e = store.get(election_id, interaction.guild_id)
    if not e:
        await interaction.response.send_message(f"No election #{election_id} on this server.", ephemeral=True)
    return e


@election.command(name="close", description="Close an election and reveal the result")
@app_commands.describe(election_id="The election number (shown in the poll footer)")
async def close(interaction: discord.Interaction, election_id: int):
    e = await _get(interaction, election_id)
    if not e:
        return
    if not can_manage(interaction, e):
        return await interaction.response.send_message(
            "Only the creator or someone with **Manage Server** can do that.", ephemeral=True)
    if not e.is_open:
        return await interaction.response.send_message("That election is already finished.", ephemeral=True)
    await interaction.response.defer()
    await close_election(interaction.client, e)
    outcome = await asyncio.to_thread(tally, e)
    await interaction.followup.send(embed=results_embed(e, outcome))


@election.command(name="results", description="Show the result of a closed election")
@app_commands.describe(election_id="The election number",
                       compare="For ranked elections: also show how OTHER rules would decide")
async def results(interaction: discord.Interaction, election_id: int, compare: bool = False):
    e = await _get(interaction, election_id)
    if not e:
        return
    if e.status == "cancelled":
        return await interaction.response.send_message("That election was cancelled.", ephemeral=True)
    if e.is_open:
        return await interaction.response.send_message(
            "Results stay hidden until the election is closed (`/election close`).", ephemeral=True)
    await interaction.response.defer()
    outcome = await asyncio.to_thread(tally, e)
    embeds = [results_embed(e, outcome)]
    if compare:
        if e.ballot_kind != "ranking":
            embeds.append(discord.Embed(
                description="Comparison is only available for ranked elections, because those ballots "
                            "contain enough information to run most rules.", color=GREY))
        else:
            res = await asyncio.to_thread(v.compare_rankings, list(e.ballots.values()), e.candidates)
            embeds.append(compare_embed(e, res))
    await interaction.followup.send(embeds=embeds)


@election.command(name="cancel", description="Cancel an open election without counting")
async def cancel(interaction: discord.Interaction, election_id: int):
    e = await _get(interaction, election_id)
    if not e:
        return
    if not can_manage(interaction, e):
        return await interaction.response.send_message(
            "Only the creator or someone with **Manage Server** can do that.", ephemeral=True)
    if not e.is_open:
        return await interaction.response.send_message("That election is already finished.", ephemeral=True)
    e.status = "cancelled"
    await store.save()
    await _refresh_poll_message(interaction.client, e)
    await interaction.response.send_message(f"Election #{e.id} cancelled.", ephemeral=True)


@election.command(name="list", description="List recent elections on this server")
async def list_(interaction: discord.Interaction):
    items = store.in_guild(interaction.guild_id)[:15]
    if not items:
        return await interaction.response.send_message("No elections yet. Try `/election create`.",
                                                       ephemeral=True)
    icon = {"open": "🟢", "closed": "🔴", "cancelled": "⚫"}
    lines = [f"{icon[e.status]} **#{e.id}** — {e.title[:60]} · {v.RULES[e.rule_key].label} · "
             f"{len(e.ballots)} ballots" for e in items]
    await interaction.response.send_message("\n".join(lines), ephemeral=True)


@election.command(name="rules", description="Explain every available voting rule")
async def rules(interaction: discord.Interaction):
    groups: dict[str, list[v.RuleSpec]] = {}
    for s in v.RULES.values():
        groups.setdefault(s.group, []).append(s)
    em = discord.Embed(title="Available voting rules", color=COLOR,
                       description="Ballot type is shown in brackets. Powered by the *whalrus* library.")
    names = {"single": "pick one", "veto": "veto one", "ranking": "ranking", "approval": "approve any",
             "grades": "grades"}
    for g, specs in groups.items():
        em.add_field(name=g, inline=False, value="\n".join(
            f"**{s.label}** [{names[s.ballot]}] — {s.blurb}" for s in specs)[:1024])
    await interaction.response.send_message(embed=em, ephemeral=True)


bot.tree.add_command(election)


@bot.tree.error
async def on_tree_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    log.exception("command error", exc_info=error)
    msg = "Something went wrong on my side. Please try again."
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)


def main():
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        raise SystemExit("Set DISCORD_TOKEN (environment variable or .env file).")
    logging.basicConfig(level=logging.INFO)
    bot.run(token, log_handler=None)


if __name__ == "__main__":
    main()
