The Stats and Logs tabs of the container page show a container's resource readings and its output. Both need read access to the container ([Access control](Usage-Access-Control#roles)).

## Stats

The Stats tab shows one reading, refreshed while the tab is on screen.

| Value | Content |
|---|---|
| CPU | Percent of host CPU; `—` when the reading has no previous frame to compare against |
| Memory | Used (excluding inactive file cache), limit and percent; `no limit set` when the limit is zero |
| Network | Bytes received and sent, summed over all interfaces |
| Block I/O | Bytes read and written |
| Processes | Current process count |
| Read at | Time of the reading |

With JavaScript the tab draws four charts above the readings.

| Chart | Series |
|---|---|
| CPU | Percent of host CPU |
| Memory | Used, and the limit as a dashed line when one is set |
| Network | Bytes per second received, and sent (dashed) |
| Block I/O | Bytes per second read, and written (dashed) |

- A chart holds the newest 90 readings since the tab was opened. Leaving the tab discards them; nothing is stored on the server.
- Each chart's heading reads `max` and its ceiling. Each chart's latest values appear in its legend.
- A gap of more than 10 seconds between readings breaks the line.
- While the container is not running the tab reads `The container is not running, so there are no readings to show.`
- Live views are limited per user and per instance ([Limits](Reference-Limits-Containers)). Stats, log views and log downloads share the limit.

## Logs

The Logs tab shows the output of a container. Every user who can see the container can read its logs, including standard users in a local socket environment. Reading logs records no activity row.

- The containers of a Compose stack are read together on the stack's Logs tab ([Stack logs](Usage-Stacks-Deploy#stack-logs)).
- `container-log-exporter` copies the new lines of chosen containers, or of the tasks of chosen Swarm services, to a bucket as NDJSON ([Subsystems](Reference-Subsystems#registered-subsystems)). The record format is in [Log format](Reference-Log-Format#container-log-record).

## Log selection

| Control | Rule |
|---|---|
| Newest lines | Whole number from 0 to 10000. The form offers 100, 200, 500, 1000, 5000 and 10000 and selects 200. A download also accepts `all` |
| Since (UTC) | Blank or `all` starts at the beginning. Otherwise a time value |
| Until (UTC) | Blank reads up to now. Otherwise a time value. Setting it turns Follow off |
| Filter | Up to 128 plain characters. Case-insensitive substring of the line's text |
| Streams | `stdout` and `stderr`, both on by default. At least one is required |
| Show timestamps | On by default |
| Follow new output | On by default. Off, and disabled, when the container is not running or Until is set |
| Keep at most | 1000, 5000 (default) or 20000 lines held in the page. The oldest lines are discarded beyond it |
| Jump to latest | Appears when the output is scrolled away from the end |

`Apply` clears the output and reads again. Changing Show timestamps or Filter changes what is displayed without reading again. An invalid field is marked and no stream starts; the messages are in [Troubleshooting](Troubleshooting-Containers).

| Time value | Examples | Rule |
|---|---|---|
| Duration back from now | `30s`, `15m`, `6h`, `7d` | One to four digits, then `s`, `m`, `h` or `d` |
| Unix time | `1760884200`, `1760884200.5` | Up to 12 digits of seconds and up to 9 of fraction. Before the year 2200 |
| ISO 8601 | `2026-10-19T14:30`, `2026-10-19T14:30:00+02:00` | Read as UTC when it names no zone |

A value is at most 40 characters.

## Live output

With JavaScript the page appends output as it arrives.

| Status line | Meaning |
|---|---|
| `Paused while this tab is not visible.` | The browser tab is hidden. Showing it again resumes |
| `Not following. Turn on Follow new output to continue.` | Follow is off. Turning it on resumes after the last line shown |
| `End of the log.` | The container is not running; the history was read once |
| `The container stopped.` | The container stopped while following. Follow is switched off and disabled |
| `Reached the end of the selected range.` | Until was reached |

| Display | Detail |
|---|---|
| Timestamp | `YYYY-MM-DD HH:MM:SS.mmm`, UTC |
| stderr lines | Marked by colour and by a hidden `stderr` label for screen readers |
| Scrolling | The view follows new output while scrolled to the end. Scrolling up stops it and shows `Jump to latest` |
| Filter | Lines that do not match are hidden. The filter does not change what is read |
| Count | `{N} lines`, or `{N} of {M} lines contain the filter`, with `The oldest {N} were discarded to stay within the line budget` once lines have been discarded |

| Input | Result |
|---|---|
| Line over 16 KiB | Cut at 16 KiB and ends with `…[line truncated]` |
| ANSI escape sequences | Removed |
| Other control characters except tab, and invalid UTF-8 | Replaced with `�` |

## Download

The `Download text` and `Download NDJSON` links on the tab download the whole selection, with the newest-lines setting treated as `all`. Follow is ignored.

| Item | Detail |
|---|---|
| Text file | One log line per line, oldest first: `[stdout \|stderr ][timestamp ]text`. The stream label is written only when both streams are selected. The timestamp is omitted when Show timestamps is off |
| NDJSON file | One JSON object per line, oldest first ([Log format](Reference-Log-Format#container-log-record)) |
| Filter | Applied on the server before a line is counted |
| File name | `{name}-{12-character id}-{UTC time}.log`, or `.ndjson`, with the time as `YYYYMMDDTHHMMSSZ` |

A file stops at the first cap reached and ends with a line that says so:

| Cap | Value | Last line of the file |
|---|---|---|
| Lines written | 100,000 | `[output stopped at the 100000-line limit]` |
| Size | 32 MiB | `[output stopped at the 32 MiB limit]` |
| Time | 120 seconds | `[output stopped at the 120-second limit]` |
| Host stops answering after the file has started | | `[output stopped: the Docker host stopped answering]` |

A file that ends with one of these lines is incomplete. In an NDJSON file each of these lines is a notice object. When the host fails before the first line there is no file ([Troubleshooting](Troubleshooting-Containers)).

## See also

- [Containers](Usage-Containers)
- [Troubleshooting containers](Troubleshooting-Containers)
- [Log format](Reference-Log-Format)
- [Limits](Reference-Limits)
- [Stack logs](Usage-Stacks-Deploy#stack-logs)
