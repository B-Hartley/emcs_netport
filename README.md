# EMCS NetPort Alarm

Monitor an alarm in Home Assistant using the event history from the [EMCS NetPort portal](https://www.emcs-netport.com). Each account provides one read-only alarm panel and three binary sensors. You cannot arm, disarm, or silence the alarm from Home Assistant.

**Use this for supplementary monitoring only.** Updates depend on the portal, the polling interval, and the available history. Events may be delayed or missed. Keep using your alarm panel and monitoring service for safety decisions.

## Install and connect

You need a Home Assistant installation that supports custom components, internet access to the NetPort portal, and a web account with readable history. Check that you can sign in and see events before setup. This integration has been tested against Home Assistant 2026.10.4 with simulated portal responses.

### Install with HACS

1. [Add EMCS NetPort Alarm to HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=B-Hartley&repository=emcs_netport&category=integration). Alternatively, open **HACS → ⋮ → Custom repositories**, enter `https://github.com/B-Hartley/emcs_netport`, select **Integration**, and choose **Add**.
2. Search HACS for **EMCS NetPort Alarm**, select **Download**, and choose the latest stable release.
3. Restart Home Assistant. If you already configured NetPort, check that your existing entities update. Otherwise continue to account setup.

For future updates, open **Settings → System → Updates**, select the EMCS NetPort update, install it, and restart Home Assistant. Back up your configuration first.

### Install manually

1. Download the source archive from the [latest release](https://github.com/B-Hartley/emcs_netport/releases/latest), extract it, and copy the entire `custom_components/emcs_netport` directory into `custom_components` under your Home Assistant configuration directory. The manifest should be at `config/custom_components/emcs_netport/manifest.json`.
2. Restart Home Assistant.

### Account setup

1. Go to **Settings → Devices & services → Add integration** and search for **EMCS NetPort Alarm**.
2. Complete both fields and select **Submit**.

   | Required field | What to enter |
   | --- | --- |
   | Username | The web user ID you use to sign in to the NetPort portal. |
   | Password | The current password for that web account. Keep your alarm panel PIN private. |

Home Assistant checks that it can read events before saving the account. Add each account once. User IDs are compared without surrounding spaces or differences in case.

## What the entities show

| Entity | Meaning |
| --- | --- |
| Alarm panel | Shows triggered first. Otherwise, the latest Signal Close means armed away and Signal Open means disarmed. |
| Armed | Tracks the latest open or close event independently of an active alarm. |
| Triggered | A recognized alarm such as fire, tamper, or intruder is newer than the most recent restore, or no restore was found. |
| Trouble | A recognized fault, zone omission, or service event is active under the same restore rule and the alarm is not triggered. |

The panel and Armed sensor can show **Unknown** when no open or close event is in the fetched history. A restore can clear indications for unrelated events. The portal reports times to the minute, so an alarm and restore in the same minute can appear cleared. Event times use Europe/London. Panel attributes include event details that may be sensitive and can be stored in Home Assistant history.

## Adjust polling

Open **Settings → Devices & services → EMCS NetPort Alarm** and select **Configure** for the account. Saving changes reloads the entry. Existing installations keep their polling settings and entity unique IDs on upgrade.

- **Polling interval** defaults to 60 seconds and accepts 15 to 3600 seconds. All four entities share one update. Shorter intervals increase portal traffic.
- **Extra history pages** defaults to 0 and accepts 0 to 10. Increase it if frequent events push the most recent open or close off the first page. Each additional page requires another request.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Home Assistant asks you to sign in again | Open the reauthentication prompt under **Settings → Devices & services**. Enter the current portal password for the same account. Home Assistant checks the password before saving it and keeps your entities and polling settings. |
| All four entities are unavailable | Check that you can sign in to NetPort and see events. Home Assistant retries temporary failures automatically. The coordinator logs the outage once and logs recovery when polling succeeds again. If the portal works but polling keeps failing, the page layout may have changed. |
| The panel or Armed sensor shows Unknown | Check for a Signal Open or Signal Close in recent history. Increase **Extra history pages** if the latest one is on an older page. |
| A disarm action fails | Home Assistant offers this action for all alarm panels. This integration rejects it locally. Use your physical alarm panel to disarm. |

If you [report an issue](https://github.com/B-Hartley/emcs_netport/issues), include the Home Assistant version and the error message. Remove credentials, cookies, account identifiers, and alarm history before sharing logs.

## Remove

1. Go to **Settings → Devices & services → EMCS NetPort Alarm**.
2. Open the three-dot menu for the account, select **Delete**, and confirm. Repeat for any other accounts you want to remove.
3. To uninstall completely, remove the `custom_components/emcs_netport` directory after deleting all entries and restart Home Assistant. Your NetPort account is unaffected.

## Development

The [Bronze and Silver checklist](custom_components/emcs_netport/quality_scale.yaml) tracks the [Home Assistant quality rules](https://developers.home-assistant.io/docs/core/integration-quality-scale/rules/). This is a self-assessment. Home Assistant displays third-party integrations as **custom**. Local brand icons are supported from Home Assistant 2026.3.

Run these commands from the repository root with Python 3.14 and uv. The tests run locally without NetPort credentials. Check the coverage row for each module. Silver requires more than 95% coverage per module, and the configuration flow requires 100%.

```sh
uv venv --python 3.14
source .venv/bin/activate
uv pip install -r requirements-test.txt
python -m pytest -q --cov=custom_components/emcs_netport --cov-branch --cov-report=term-missing
python -m coverage report --include='*/config_flow.py' --fail-under=100
ruff check .
ruff format --check .
```
