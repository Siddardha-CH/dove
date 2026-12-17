# DOVE — Discord Options & Voting Engine

## Français

DOVE est un bot Discord de sondage et de dépouillement, propulsé par la bibliothèque [whalrus](https://github.com/francois-durand/whalrus). Il propose 23 règles de vote. Chaque serveur peut choisir sa langue avec `/settings language`.

Copyright © 2026 DOVE contributors ([project contributors]). DOVE est distribué sous licence [GNU GPLv3](LICENSE).

### Installation

1. Créez une application dans le [portail développeur Discord](https://discord.com/developers/applications), ajoutez un bot et copiez son jeton.
2. Invitez-le avec les portées `bot` et `applications.commands`, ainsi que les permissions *Envoyer des messages* et *Intégrer des liens*. Aucun intent privilégié n'est requis.
3. Exécutez `pip install -r requirements.txt`, copiez `.env.example` vers `.env`, renseignez `DISCORD_TOKEN`, puis lancez `python bot.py`.
   Définissez `DEV_GUILD_ID` pour synchroniser rapidement les commandes sur un serveur de développement.

Si les commandes slash n'apparaissent pas, vérifiez que `.env` contient exactement `DEV_GUILD_ID=ID_NUMERIQUE_DU_SERVEUR`, redémarrez DOVE et regardez le journal de démarrage : il indique le serveur auquel les commandes ont été synchronisées. Le bot doit avoir été invité avec la portée `applications.commands`. `/settings language` n'est visible/utilisable qu'aux membres ayant **Gérer le serveur**. Sans `DEV_GUILD_ID`, Discord peut mettre du temps à propager les commandes globales.

### Déploiement Docker

Les images sont publiées sur `ghcr.io/b0gz1b/dove`. La branche `main` met à jour `latest` ; un tag de version `vMAJOR.MINOR.PATCH` publie également les tags de version et crée une GitHub Release après réussite des tests. Les demandes de fusion exécutent les tests et construisent l'image sans la publier.

1. Installez Docker Engine et le plugin Docker Compose sur un hôte toujours en ligne. Créez un répertoire pour le déploiement.
2. Créez un fichier `.env` dans ce répertoire avec `DISCORD_TOKEN=...`. Ajoutez `DEV_GUILD_ID=...` uniquement si vous souhaitez synchroniser les commandes avec un serveur de développement. Gardez ce fichier secret.
3. Enregistrez le fichier `compose.yaml` du dépôt dans ce répertoire, puis lancez `docker compose pull && docker compose up -d`.
4. Vérifiez le démarrage avec `docker compose logs -f dove`. Les données sont conservées dans le volume nommé `dove-data` lors des mises à jour et redémarrages.

Pour mettre à jour l'image `latest`, relancez `docker compose pull && docker compose up -d`. Pour déployer une version déterminée, remplacez `latest` dans `compose.yaml` par le tag, par exemple `v1.2.3` (ou `1.2.3`). Sauvegardez régulièrement les données : arrêtez DOVE avec `docker compose stop dove`, archivez le volume `dove-data`, puis redémarrez le service. Ne supprimez pas ce volume avec `docker compose down -v`, car il contient les élections et bulletins.

Pour publier une version, poussez un tag de version depuis le dépôt : `git tag v1.2.3 && git push origin v1.2.3`. Après réussite du workflow CI, l'image versionnée et la GitHub Release seront disponibles. Le propriétaire du dépôt doit rendre le package GHCR public pour permettre le téléchargement sans authentification ; sinon, connectez le compte de l'hôte à `ghcr.io` avec un jeton disposant de `read:packages`.

### Commandes

- `/settings language` définit l'anglais ou le français pour tout le serveur ; la permission **Gérer le serveur** est requise.
- `/election create` crée un sondage. Les options sont séparées par des virgules (2 à 25).
- `/election close <id>` clôture le vote et affiche le résultat ; le créateur ou une personne autorisée peut aussi utiliser le bouton **Clore et dépouiller**.
- `/election results <id>` affiche un résultat déjà dépouillé. `compare:True` compare les règles applicables aux bulletins classés.
- `/election learn <rule>` présente le fonctionnement d'une règle, un exemple de bulletin et un lien Wikipédia.
- `/election ballots <id> identified:False` publie les bulletins anonymisés après clôture ; seul le créateur ou une personne ayant la permission **Gérer le serveur** peut les publier.
- L'option `public_ballots:True` à la création autorise aussi le créateur ou la personne autorisée à publier les bulletins avec l'identité Discord des votants (`identified:True`). Sans cette option, seuls les bulletins anonymisés peuvent être publiés.
- `/election list`, `/election cancel <id>` et `/election rules` permettent de gérer et consulter les sondages.

Le code source de DOVE et la bibliothèque whalrus sont distribués sous licence GNU GPLv3 ; consultez [LICENSE](LICENSE).

Les classements utilisent `>` ; `=` ou `~` indique une égalité. Les règles exigeant un classement strict demandent de classer toutes les options. Les règles par notes demandent une note pour chaque option.

### Confidentialité et documents juridiques

Les bulletins restent privés par défaut. La publication après clôture est limitée au créateur ou aux personnes ayant la permission **Gérer le serveur**. Elle est anonymisée par défaut ; l'identité des votants ne peut être incluse que si `public_ballots:True` a été choisi à la création. Même anonymisés, les choix peuvent rester identifiables par déduction. Les identifiants des votants sont conservés dans le fichier JSON pour empêcher les votes multiples et permettre la consultation de son propre bulletin.

Consultez les [Conditions d'utilisation](TERMS.md) et la [Politique de confidentialité](PRIVACY.md), disponibles en français et en anglais. Ce sont des modèles à compléter et faire vérifier : notamment, l'identité et les coordonnées du responsable ainsi que la durée de conservation doivent être définies avant le déploiement.

### Tests

```bash
python fuzz.py
python test_bot.py
```

---

Every tally is computed by [whalrus](https://github.com/francois-durand/whalrus). DOVE collects ballots and displays results.
**23 voting rules** are available. The bot supports English and French; each server can choose its language with `/settings language`.

Copyright © 2026 DOVE contributors ([project contributors]). DOVE is distributed under the [GNU GPLv3](LICENSE).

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

If slash commands are missing, check that `.env` contains exactly `DEV_GUILD_ID=NUMERIC_SERVER_ID`, restart DOVE, and inspect its startup log, which reports the target server for command sync. The bot must have been invited with the `applications.commands` scope. `/settings language` is restricted to members with **Manage Server**. Without `DEV_GUILD_ID`, Discord may take time to propagate global commands.

## Docker deployment

Images are published to `ghcr.io/b0gz1b/dove`. Changes pushed to `main` update `latest`; pushing a `vMAJOR.MINOR.PATCH` tag also publishes version tags and creates a GitHub Release after tests pass. Pull requests run tests and build the image without publishing it.

1. Install Docker Engine and the Docker Compose plugin on an always-on host, then create a deployment directory.
2. Create `.env` in that directory with `DISCORD_TOKEN=...`. Add `DEV_GUILD_ID=...` only if you want to sync commands to a development server. Keep this file private.
3. Copy the repository's `compose.yaml` into that directory, then run `docker compose pull && docker compose up -d`.
4. Follow startup with `docker compose logs -f dove`. Election data is stored in the named `dove-data` volume and survives container upgrades and restarts.

To update the `latest` image, run `docker compose pull && docker compose up -d`. To pin a deployment, replace `latest` in `compose.yaml` with a version tag, such as `v1.2.3` (or `1.2.3`). Back up the data regularly: stop DOVE with `docker compose stop dove`, archive the `dove-data` volume, and then restart the service. Do not remove the volume with `docker compose down -v`; it contains elections and ballots.

To publish a release, push a version tag from the repository: `git tag v1.2.3 && git push origin v1.2.3`. Once CI succeeds, the versioned image and GitHub Release will be available. The repository owner must make the GHCR package public for unauthenticated pulls; otherwise, authenticate the host to `ghcr.io` with a token that has `read:packages`.

## Commands
- `/election create title candidates rule [k] [points] [max_grade] [duration_minutes]`
- `/election close <id>` (or the **Close & tally** button) reveals the result
- `/election results <id> compare:True` re-runs *all* ranking rules on the same ballots and groups them by winner
- `/election list`, `/election cancel <id>`, `/election rules`
- `/election learn <rule>` explains a rule and links to its Wikipedia article
- `/election create ... public_ballots:True` allows voter identities to be included when publishing ballots after the tally; anonymized publication is available regardless
- `/election ballots <id> identified:False` publishes anonymized ballots after closure; only the poll creator or someone with **Manage Server** may publish them
- Setting `public_ballots:True` at creation also allows that authorized person to publish ballots with voter identities using `identified:True`. Without it, publication is anonymized only.
- `/settings language language:Français` sets DOVE's language for the whole server (requires **Manage Server**)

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
- **Privacy:** ballots are private by default. After closure, the poll creator or someone with **Manage Server** may publish anonymized ballots. If `public_ballots` was enabled at creation, they may additionally choose identified publication. Individual choices may still be inferable from context. User IDs are stored privately to prevent duplicate voting and support **My ballot**; whoever hosts `elections.json` can read them.
- **Persistence:** elections live in `elections.json`. Buttons keep working after restarts.
- DOVE and whalrus are distributed under GNU GPLv3; see [LICENSE](LICENSE). The whalrus copyright and license notices remain applicable.

## Terms and privacy

See [Terms of Service](TERMS.md) and [Privacy Policy](PRIVACY.md). These are bilingual draft templates, not a legal compliance certification. Before deployment, the operator must replace the controller/contact placeholders and confirm lawful bases, retention, hosting/transfer details, and applicable Discord and French/EU requirements.

## Tests
```bash
python fuzz.py      # every rule vs 300 random, messy electorates
python test_bot.py  # drives the UI classes with mock interactions
```
