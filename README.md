# EMCS NetPort Alarm

Monitor an alarm in Home Assistant using the event history from the [EMCS NetPort portal](https://www.emcs-netport.com). Each account provides one read-only alarm panel, 17 binary sensors, eight timestamp sensors and a failed poll counter. You cannot arm, disarm, or silence the alarm from Home Assistant.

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

## Supported systems and uses

The integration reads the English-language event history of an EMCS NetPort web account. Each account appears as one service in Home Assistant. It does not connect to individual panel models, discover equipment on your network, or expose separate zones or sites. Accounts requiring interactive sign-in beyond a username and password are unsupported.

Use the panel on a dashboard to check whether a site was set after closing. Use the Triggered sensor to flag an alarm or the Trouble sensor to create a maintenance reminder. For multiple accounts, rename each service in Home Assistant so you can tell sites apart.

### Change the saved password

After changing your password on NetPort, open **Settings → Devices & services → EMCS NetPort Alarm**, then select **⋮ → Reconfigure** for the account. Enter the new portal password. Home Assistant verifies it before replacing the old password. To monitor another username, add another entry.

## What the entities show

| Entity | Meaning |
| --- | --- |
| Alarm panel | Shows triggered first. Otherwise, the latest Signal Close means armed away and Signal Open means disarmed. |
| Armed | Tracks the latest open or close event independently of an active alarm. |
| Triggered | Any active fire, intruder, confirmed intruder or tamper alarm, subject to the optional fire test setting. |
| Trouble | Any active fault, zone omission or overdue restore, including during alarms. |
| Fire alarm / Fire fault | Channels 1 and 2 respectively. A fire restore clears only the fire alarm. |
| Intruder alarm / Confirmed intruder / Tamper alarm | Channels 3, 7 and 8 respectively. |
| Zone omitted | Channel 5. |
| System fault | Channel 6. The portal does not identify the cause as a power failure. |
| ADSL fault / Mobile fault / Central polling fault | Independent IP LAN/WAN, GPRS and central polling failures with matching restores. |
| Restore overdue | The portal reported an overdue restore. It does not identify the channel, so the warning clears after a channel restore leaves no outstanding channel conditions. |
| Fire test | A Category 6 temporary service window. Fire signals remain visible and trigger the panel by default. |
| Monitoring suspended | A customer-wide temporary service window, independent of a fire test. |

The panel lists active alarms and faults in `active_conditions`. It also retains the latest service change and report. The individual condition sensors show the latest matching title, detail, time and, where available, channel and transport. Trouble and the individual problem sensors appear under **Diagnostic**.

Timestamp sensors show the last event, alarm, fault, arming, disarming, reported fire test start and test end. **Last successful update** records each successful poll, including when no event changed. If previously disabled, enable it in the entity settings. **Latest data update failed** and **Consecutive failed polls** remain available during temporary outages after initial setup. A successful poll resets the counter. A short alarm that clears between polls can still appear in Last alarm.

### Service windows and restorations

The [reference messages](reference/messages.json) illustrate the supported portal format. A service change marker alone gives no duration. The integration reads the start, end and source from the service report. It uses Europe/London time, including the start and excluding the end. Timers update the window sensors between polls. The weekday has no effect.

Portal order decides which event is newer within the same minute. A generic restore needs a recognized channel. Deleted alarm records clear their corresponding indication. An Intruder + Tamper rule confirmation without a channel clears when an intruder or tamper restore leaves neither active. A separate Channel 7 confirmation has its own restore.

## Known limitations

The channel assignments and Category 6 interpretation come from the supplied site history. Check these against your own monitoring agreement. Keep independent fire warning systems active at all times.

Home Assistant derives state from the history it can read. A private per-account snapshot in Home Assistant storage keeps the last event for each condition, including potentially sensitive event details. It is removed with the entry. After a restart, cached evidence is reused only when the new history includes the previous latest event. After a gap, individual conditions without evidence show **Unknown**. Triggered and Trouble summarise observed active conditions. Off on a summary does not confirm every channel is clear. Armed and the panel can show **Unknown** without an open or close event. Increase history depth for busy accounts. Panel and sensor attributes can include sensitive event details stored by the recorder.

## Upgrading to 0.8.0

The migration preserves legacy Work Alarm IDs when there is an unambiguous match and no existing target. Existing duplicates, power failure and generic system test entries require manual review. Check references before removing old entries. A customer monitoring suspension need not be a system test. No supplied message identifies a dedicated mains failure and restore pair.

## How updates work

Home Assistant signs in and polls the portal every 60 seconds by default. It reads the newest history page first and can request older pages. All entities use the same result. A refresh times out after 30 seconds. Changes appear after the portal records an event and a poll succeeds. A short alarm that clears between polls may never appear as active.

### Configure the account

Open **Settings → Devices & services → EMCS NetPort Alarm** and select **Configure** for the account. Saving changes reloads the entry. Existing installations keep their polling settings and entity unique IDs on upgrade.

- **Polling interval** defaults to 60 seconds and accepts 15 to 3600 seconds. All entities share one update. Shorter intervals increase portal traffic.
- **Extra history pages** defaults to 0 and accepts 0 to 10. Increase it if frequent events push the most recent open or close off the first page. Startup and reload request at least one additional page when available. Routine polls use your configured depth. Each additional page requires another request.

### Keep test signals out of critical alerts

Under **Configure**, enable **Suppress panel fire triggers during fire tests** for the account. It defaults to off. Use the **Triggered** sensor turning on or the alarm panel entering **triggered** for your critical notification. Automations listening directly to **Fire Alarm** or **Last alarm** still receive test signals.

During a timed Category 6 test, a new fire signal turns **Fire Alarm** on and sets the panel attribute `fire_alarm_suppressed` to true. The panel keeps its usual armed, disarmed or unknown state unless another alarm triggers it. A fire already active before the test continues to trigger the panel. If a fire remains active at the end, the panel and **Triggered** update immediately, even between polls.

**A genuine fire starting during a test looks the same as a test signal.** Only enable this if you have independent fire warnings. A customer-wide suspension or an untimed marker alone never suppresses an alarm. If the portal reports a fire before the test window is available, an alert can still go out.

## Automation examples

Paste each example into the YAML editor for a separate automation. Replace the example entity IDs with those shown under **Settings → Devices & services → Entities**. Existing installations may retain older IDs.

### Notify when an alarm is triggered

This creates a notification in Home Assistant when the Triggered sensor turns on. It also catches an active alarm when the connection recovers.

```yaml
alias: NetPort alarm notification
triggers:
  - trigger: state
    entity_id: binary_sensor.emcs_netport_alarm_triggered
    to: "on"
actions:
  - action: persistent_notification.create
    data:
      title: NetPort alarm
      message: Check the alarm panel and follow your monitoring procedure.
```

### Flag a persistent fault

Wait five minutes before reporting a problem to avoid reminders for brief faults.

```yaml
alias: NetPort maintenance reminder
triggers:
  - trigger: state
    entity_id: binary_sensor.emcs_netport_alarm_trouble
    to: "on"
    for: "00:05:00"
actions:
  - action: persistent_notification.create
    data:
      title: NetPort trouble
      message: Review recent faults and service events in the NetPort portal.
```

## Troubleshooting

<details>
<summary>Home Assistant asks you to sign in again</summary>

NetPort rejected the saved credentials or returned a sign-in page. Open the repair under **Settings → System → Repairs** and follow the sign-in prompt for the same account. A successful sign-in clears the issue and preserves your entities and options.

</details>

<details>
<summary>All entities are unavailable</summary>

Home Assistant could not retrieve usable history. Check that the portal opens, that you can sign in and see events, and that Home Assistant has internet access. Home Assistant retries temporary failures automatically and records outages and recoveries in the log. If the portal works but polling keeps failing, its page layout may have changed.

</details>

<details>
<summary>The panel or Armed sensor shows Unknown</summary>

The retrieved pages lack a Signal Open or Signal Close event. Check the portal history and increase **Extra history pages** if the most recent one is on an older page.

</details>

<details>
<summary>A disarm action fails</summary>

Home Assistant offers this action for all alarm panels. This integration rejects it locally because the portal connection is read-only. Use your physical alarm panel to disarm.

</details>

### Download diagnostics

Open **Settings → Devices & services → EMCS NetPort Alarm** and select **⋮ → Download diagnostics** on the account. The integration reports the polling interval, extra page setting, latest update success, and event count from the last successful refresh. It excludes account identifiers, credentials, alarm states, event details, and timestamps. Review the complete Home Assistant download before sharing it.

If you [report an issue](https://github.com/B-Hartley/emcs_netport/issues), include the Home Assistant version and the error message. Remove credentials, cookies, account identifiers, and alarm history before sharing logs.

## Remove

1. Go to **Settings → Devices & services → EMCS NetPort Alarm**.
2. Open the three-dot menu for the account, select **Delete**, and confirm. Repeat for any other accounts you want to remove.
3. To uninstall completely, remove the `custom_components/emcs_netport` directory after deleting all entries and restart Home Assistant. Your NetPort account is unaffected.

## Development

The [Platinum checklist](custom_components/emcs_netport/quality_scale.yaml) tracks the [Home Assistant quality rules](https://developers.home-assistant.io/docs/core/integration-quality-scale/rules/). This is a self-assessment. Home Assistant displays third-party integrations as **custom**. Local brand icons are supported from Home Assistant 2026.3.

The NetPort client uses asynchronous HTTP. Home Assistant supplies a separate session for each account because the portal authenticates with cookies. Each session shares Home Assistant's connection pool. Temporary login sessions detach after validation, and Home Assistant releases the account session on unload.

Strict mypy checks cover every module in `custom_components/emcs_netport`, including the client and configuration flows. The integration includes a `py.typed` marker.

Run these commands from the repository root with Python 3.14 and uv. The tests run locally without NetPort credentials. Check the coverage row for each module. Silver requires more than 95% coverage per module, and the configuration flow requires 100%.

```sh
uv venv --python 3.14
source .venv/bin/activate
uv pip install -r requirements-test.txt
python -m mypy
python -m pytest -q --cov=custom_components/emcs_netport --cov-branch --cov-report=term-missing
python -m coverage report --include='*/config_flow.py' --fail-under=100
ruff check .
ruff format --check .
```
