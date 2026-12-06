## Description

Extracts train ticket prices

## Configuration

The ntfy watch (`python -m train_ticket_prices.ntfy_watch`) reads its settings from environment variables. All three
are required; the program fails at startup if any is missing:

| Variable | Purpose |
| --- | --- |
| `SERVICE__CONFIG__GETTER__GETTERS` | JSON list of config getters, asked in order (see below). The config is alert lines, each `origin->destination;start->end;threshold`, for example `warszawa-centralna->krakow-glowny;2026-11-23T06:00->2026-11-23T12:00;50`. |
| `SERVICE__NOTICE` | Optional. JSON with `reader` (the config topic) and `notifier` (where notices are posted, with `topic`). Without it no notice is sent. |
| `SERVICE__HISTORY__TOPIC` | Ntfy topic whose recent messages list drops already sent. Read in a 12-hour window. |
| `SERVICE__NOTIFIER_FACTORY__NOTIFIER__TOPIC` | Ntfy topic that new drops are posted to. |

The topics can all be the same, which is what the workflow does with the `NTFY_TOPIC` secret. Use a separate
topic for notifications if you want the config topic to hold only alert lines.

Each config getter returns the parsed config: the list of price alerts. Getters are tried in order. The first one that
has a config wins. A failing one, such as an ntfy message with an invalid alert, is logged and skipped:

| Getter `type` | Gets |
| --- | --- |
| `ntfy_message` | The newest message containing `;` on `reader.topic`, parsed into alerts. Ntfy keeps messages for 12 hours. |
| `file` | The config saved as JSON at `path` (default `.price-watch/config.json`). |
| `git_branch` | The config saved as `config.json` on the `price-watch-state` branch of the `origin` remote. |

The config found is then given to every saver in `SERVICE__CONFIG__SAVER__SAVERS` (a JSON list, default empty), so a
getter later in the list can stand in once ntfy has dropped the message. A failing saver is logged and skipped:

| Saver `type` | Saves |
| --- | --- |
| `file` | Writes the config as JSON to `path` (default `.price-watch/config.json`). |
| `git_branch` | Force-pushes `config.json` as a single commit with no parent to the `price-watch-state` branch, only when the config changed. |

### Config examples

Send the config as one ntfy message to the config topic, one alert per line. Times are Warsaw time, and stations are the
slugs of the `Station` enum in `train_ticket_prices/stations`. Each alert below is `origin->destination;departure;threshold`:

```text
warszawa-centralna->krakow-glowny;2026-12-20T06:00->2026-12-20T12:00;50
krakow-glowny->warszawa-centralna;2026-12-27T15:30;60
wroclaw-glowny->poznan-glowny;2026-12-23;35
```

1. Trains leaving between 06:00 and 12:00 on 20 December that cost under 50 PLN.
2. With no end, the range runs to 23:59 on the start day, so this is trains leaving from 15:30 on 27 December.
3. With only a date, the range is the whole day.

Alerts can also be separated by spaces, which is what the ntfy app sends when you type newlines. Words without `;` are
skipped. The newest message containing `;` replaces the whole config, so send every alert you still want each time. A
message with an invalid alert is not used and the previous config stays in use. The watch then posts a notice to the
notifier topic, once per invalid message, with the message, the error and the format to send. To stop watching, send a
single alert dated in the past. Notices start with `Price watch notice:` and are never read as config. A notice is only
posted when `SERVICE__NOTICE` is set, and it is skipped when the notifier topic already holds it. Keep the config and
notifier topics the same, as the workflow does, or the notice repeats on every run for as long as the bad message stays
in ntfy.

From a shell:

```sh
curl -d 'warszawa-centralna->krakow-glowny;2026-12-20T06:00->2026-12-20T12:00;50
krakow-glowny->warszawa-centralna;2026-12-27T15:30;60' https://ntfy.sh/my-config-topic
```

The file and git_branch savers store the parsed config as JSON, so the first two alerts above are saved as:

```json
{
  "alerts": [
    {
      "origin": "warszawa-centralna",
      "destination": "krakow-glowny",
      "departure": {"start": "2026-12-20T06:00:00+01:00", "end": "2026-12-20T12:00:00+01:00"},
      "threshold_pln": "50"
    },
    {
      "origin": "krakow-glowny",
      "destination": "warszawa-centralna",
      "departure": {"start": "2026-12-27T15:30:00+01:00", "end": "2026-12-27T23:59:00+01:00"},
      "threshold_pln": "60"
    }
  ]
}
```

Getter and saver combinations:

```sh
# Ntfy only: no alerts once ntfy drops the message after 12 hours.
SERVICE__CONFIG__GETTER__GETTERS='[{"type": "ntfy_message", "reader": {"topic": "my-config-topic"}}]'

# Ntfy, falling back to a local file that every run updates.
SERVICE__CONFIG__GETTER__GETTERS='[{"type": "ntfy_message", "reader": {"topic": "my-config-topic"}}, {"type": "file"}]'
SERVICE__CONFIG__SAVER__SAVERS='[{"type": "file"}]'

# What the workflow does: ntfy, falling back to the price-watch-state branch that every run updates.
SERVICE__CONFIG__GETTER__GETTERS='[{"type": "ntfy_message", "reader": {"topic": "my-config-topic"}}, {"type": "git_branch"}]'
SERVICE__CONFIG__SAVER__SAVERS='[{"type": "git_branch"}]'

# Only a hand-written JSON file, with no ntfy at all.
SERVICE__CONFIG__GETTER__GETTERS='[{"type": "file", "path": "my-config.json"}]'

# Another branch or remote for the stored config.
SERVICE__CONFIG__GETTER__GETTERS='[{"type": "ntfy_message", "reader": {"topic": "my-config-topic"}}, {"type": "git_branch", "branch": "my-state"}]'
SERVICE__CONFIG__SAVER__SAVERS='[{"type": "git_branch", "stored_config": {"branch": "my-state"}}]'
```

Optional:

| Variable | Default | Purpose |
| --- | --- | --- |
| `LOGGING_LEVEL` | `20` (INFO) | Python logging level number, for example `10` for DEBUG. |

To run one check locally:

```sh
SERVICE__CONFIG__GETTER__GETTERS='[{"type": "ntfy_message", "reader": {"topic": "my-config-topic"}}, {"type": "file"}]' \
SERVICE__CONFIG__SAVER__SAVERS='[{"type": "file"}]' \
SERVICE__HISTORY__TOPIC=my-topic \
SERVICE__NOTIFIER_FACTORY__NOTIFIER__TOPIC=my-topic \
uv run python -m train_ticket_prices.ntfy_watch
```

## Scheduling

The `price-watch` GitHub workflow does the checking. GitHub's cron is best-effort and often never fires, so the workflow
has no `schedule` trigger. Instead, Google Cloud Scheduler dispatches it every 5 minutes, 08:00-23:55 Warsaw time.
Both stay within their free tiers. The workflow needs the `NTFY_TOPIC` repository secret.

The workflow gets the config from ntfy, falls back to the `price-watch-state` branch, and saves the config it found to
that branch, which always holds a single commit. Don't merge that branch or base work on it.

Ntfy is called from GitHub, not from Google Cloud: ntfy.sh rate-limits free use per IP, and Google Cloud's
outgoing IPs are shared and already over that limit.

Setup, from Google Cloud Shell or anywhere `gcloud` is logged in to a project with billing linked:

1. Create a fine-grained GitHub token for this repository with **Actions: Read and write**.
2. Run `PROJECT_ID=my-project GITHUB_TOKEN=github_pat_... deploy/scheduler.sh`. Re-run it when the token expires.

Trigger a run now with `gcloud scheduler jobs run price-watch-github --location europe-west1`.
