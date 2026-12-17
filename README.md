# BallotBot: a Discord voting bot powered by [whalrus](https://github.com/francois-durand/whalrus)

Every tally is computed by whalrus. The bot only collects ballots and displays results.
**23 voting rules** are available, grouped by the kind of ballot they need.

| Ballot | Rules |
|---|---|
| Pick one | Plurality |
| Veto one | Veto |
| Approve any | Approval |
| Grades | Range voting, Majority Judgment |
| Ranking | Borda, k-Approval, custom Positional, Bucklin (instant / by rounds), IRV, Two-round, Coombs, Baldwin, Nanson, Kim-Roush, Condorcet, Copeland, Maximin, Schulze, Ranked Pairs, Black, Simplified Dodgson |

## Setup
1. Create an application at https://discord.com/developers/applications, add a **Bot**, copy its token.
2. Invite it with the scopes `bot` + `applications.commands`, with permissions *Send Messages* and *Embed Links*.
   No privileged intents are required.
3. ```bash
   pip install -r requirements.txt
   cp .env.example .env     # then paste your token
   python bot.py
   ```
   Global slash commands can take a while to appear. Set `DEV_GUILD_ID` for instant sync on one server.

## Commands
- `/election create title candidates rule [k] [points] [max_grade] [duration_minutes]`
- `/election close <id>` (or the **Close & tally** button) reveals the result
- `/election results <id> compare:True` re-runs *all* ranking rules on the same ballots and groups them by winner
- `/election list`, `/election cancel <id>`, `/election rules`

Candidates are comma-separated (2–25). They can't be purely numeric or contain `> = ~ : ;`.

## Voting
- **Ranking rules** open a form. Type e.g. `2 > 1 = 3 > 4`, using numbers, names or unique prefixes.
  `=` marks ties, and unlisted candidates are ranked below everyone listed (tied).
  `k-Approval` and `Positional` need strict, complete rankings.
- **Grade rules** show a form pre-filled with `Candidate: ` lines. Fill in the numbers.
- Re-voting replaces your earlier ballot until the election closes.

## Design notes
- **Ties:** whalrus reports all co-winners and the bot announces ties instead of picking randomly.
  Internal elimination ties (e.g. two candidates tied for last in IRV) are broken alphabetically,
  so results are reproducible.
- **Exhausted ballots:** in IRV, Two-round, Coombs and Kim-Roush, a ballot with no usable top/bottom choice
  (all listed candidates eliminated, or a tie) abstains for that round, rather than being broken arbitrarily.
- **Secrecy:** ballots are never shown by the bot, and counts are public. User IDs are stored only to
  stop double voting, so whoever hosts `elections.json` can technically read them.
- **Persistence:** elections live in `elections.json`. Buttons keep working after restarts.
- Whalrus is GPLv3, so distributing this bot together with it carries that license.

## Tests
```bash
python fuzz.py      # every rule vs 300 random, messy electorates
python test_bot.py  # drives the UI classes with mock interactions
```
