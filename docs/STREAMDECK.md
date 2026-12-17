# Stream Deck deploy button

One button on a Stream Deck triggers `deploy-static-site.yml`. The button runs [`scripts/streamdeck-deploy.sh`](../scripts/streamdeck-deploy.sh), which calls `gh workflow run` and shows a macOS notification.

## Prerequisites

```bash
brew install gh
gh auth login      # GitHub.com, then HTTPS or SSH
gh auth status     # check it worked
```

Test the script before wiring up the button:

```bash
/Users/w20kilja/Github/jkcoukblog/scripts/streamdeck-deploy.sh
```

It should print `✅ Workflow triggered successfully!` and show a notification.

## Button setup

| Option | Stream Deck action | Setting |
|---|---|---|
| **Run the script** (recommended) | System → Open | App/File: `/Users/w20kilja/Github/jkcoukblog/scripts/streamdeck-deploy.sh` |
| Open the workflow page, then click "Run workflow" yourself | System → Website | URL: `https://github.com/jameskilbycloud/jkcoukblog/actions/workflows/deploy-static-site.yml` |
| Deploy and watch | Multi Action | The Open action above, then the Website action after a 2-second delay |

Give it a title such as "Deploy Site". A custom icon is in [`assets/streamdeck-deploy-icon.svg`](assets/streamdeck-deploy-icon.svg).

The script also works from a keyboard shortcut (Automator or BetterTouchTool).

## Customising the script

- **Open the browser automatically:** uncomment the `open "https://github.com/$REPO/actions/…"` line.
- **Notification sound:** change `sound name "Glass"` in the `osascript` line. The available sounds are in `/System/Library/Sounds/`.

## What happens after the press

1. The workflow starts. The build takes about 5–15 minutes: generate, optimise, validate, then force-push to the `site` branch. See [DEPLOYMENT.md](DEPLOYMENT.md).
2. Cloudflare Pages deploys the new `site` commit in about 1–2 minutes.

Monitor it with `gh run list --workflow=deploy-static-site.yml --limit 1` and `gh run watch`, or on the [Actions page](https://github.com/jameskilbycloud/jkcoukblog/actions).

## Troubleshooting

| Problem | Fix |
|---|---|
| `gh: command not found` | `brew install gh` |
| Not authenticated, or the trigger fails | `gh auth login`, then `gh repo view jameskilbycloud/jkcoukblog` to confirm access |
| Button does nothing | Check the script is executable (`ls -la scripts/streamdeck-deploy.sh` shows `-rwxr-xr-x`), run it by hand, and check Stream Deck's Help → Show Logs |
| No notification | System Settings → Notifications: allow Script Editor or Terminal |
