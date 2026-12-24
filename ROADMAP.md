# Roadmap

What to do next on DOVE, in order, for whoever picks it up (human or agent). `CLAUDE.md` has the rules and commands; the GitHub issues have the details. This file only gives the order, what is blocked, and what isn't obvious from either.

Written on 24 December 2026. Check it against `gh issue list` and `gh pr list` before starting, and trust GitHub if they disagree.

## 1. Ship `fix/closing-results`

One branch with all the audit fixes and new features, 27 issues in total. If it is already merged, go to step 2.

- Only the owner merges it: merging to `main` deploys to production.
- The live Discord tests don't run on pull requests. Run them locally on the last commit before the merge (`README_TESTING.md`). If they fail on `main`, nothing is deployed.
- Once merged, check that the release workflow deployed, and that the issues listed in the pull request are closed.

## 2. Decisions only the owner can make

Don't choose for them, and don't write code for these first. Ask, with a recommendation.

| Issue | Decision needed |
|---|---|
| #116 | How tied and unlisted options count in Bucklin, IRV and two-round (and Coombs and Kim-Roush) |
| #117 | Which version of Majority Judgment, Nanson, Coombs and Schulze to use. The issue suggests one for the first two |
| #102 | The operator's identity, contact address, host and country, for `PRIVACY.md` and `TERMS.md`. Never fill these in from Git history or an account's email |
| PR #131 | An outside contributor's fix for #91, which `fix/closing-results` also fixes. The owner decides whether to merge, credit or close it |
| French text | A native speaker should read `i18n.py`: every message was rewritten |

#102 is the most pressing: the bot is in production and people have no address for a data request.

## 3. Voting rules, once decided (#116, then #117)

Do both on one branch, since they touch the same rules in `voting.py`.

- First add fixed examples with winners checked by hand for all 23 methods. `fuzz.py` only checks that there is a winner. This part needs no decision and can start now, except for the cases the two issues dispute.
- Results are computed again from the ballots each time they are shown. Changing a rule can therefore change the winner of a poll that is already closed. Agree with the owner how to handle old polls before changing a rule.
- Describe the chosen version in `/election learn`, in both languages, and fix the Copeland description (#117).

## 4. Dependency updates (#120 to #124)

Five GitHub Actions updates, all major versions. Combine them in one pull request, because each merge deploys. Read the release notes first: pull requests skip the publish and deploy jobs, so passing checks there don't prove that those jobs still work.

## 5. Gaps left by `fix/closing-results`

- **Live tests** don't call these commands: `edit`, `export`, `cancel`, `delete`, `decline_proxy`, `retention`, `/privacy export` and `/privacy erase`. They are only tested with a simulated Discord. Start with `delete` and `/privacy erase`, which can't be undone.
- **#106** left out two optional parts: a minimum time on the server, and turnout in the results. Open a new issue if the owner wants them.

## Limits to know before adding a command

- `/election` has 24 of the 25 subcommands Discord allows, and about 7,700 of the 8,000 characters. A unit test fails when either limit is passed. Put new commands in `/settings`, `/privacy` or a new group.
- The bot deletes polls by itself in two cases: the `/settings retention` period, and 30 days after a server removes the bot. Both go through `services.expired_elections`. Treat any change there as high risk, and test which polls are kept as well as which are deleted.

## How to work through this

- Use one branch per step, with one pull request to `main` and one commit per issue where practical.
- Add a test with each fix, and check that it fails without the fix.
- Have the full diff reviewed once before opening the pull request.
- Update this file in the same pull request: remove what is done and add what you left out.
