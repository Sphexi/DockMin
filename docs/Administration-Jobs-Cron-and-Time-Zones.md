A cron schedule is a five-field expression evaluated in a time zone. The Jobs page and the automation form accept the same expressions.

## Cron expressions

A cron expression has five fields separated by spaces, at most 128 characters. Runs of whitespace count as one space.

| Field | Values |
|---|---|
| Minute | 0-59 |
| Hour | 0-23 |
| Day of month | 1-31 |
| Month | 1-12, or `JAN` to `DEC` |
| Day of week | 0-7 (0 and 7 are Sunday), or `SUN` to `SAT` |

| Element | Meaning |
|---|---|
| `*` | Every value of the field |
| `N` | One value |
| `A-B` | A range, inclusive. `A` must not exceed `B` |
| `*/S` | Every `S`-th value of the field |
| `A-B/S` | Every `S`-th value of the range |
| `N/S` | Every `S`-th value from `N` to the end of the field |
| `a,b,c` | A list of any of the elements above |

- Names are case-insensitive and are valid in lists and ranges, for example `MON-FRI`, `JAN,JUL`.
- A step is a whole number from 1 to the field's highest value.
- A cron schedule is described as `<expression> (<time zone>)`.

Day of month and day of week combine as in Vixie cron:

| Fields | A day fires when |
|---|---|
| Neither field begins with `*` | Either field matches |
| At least one begins with `*` | Both fields match |

Macros are case-insensitive and stored in lower case:

| Macro | Equals |
|---|---|
| `@hourly` | `0 * * * *` |
| `@daily`, `@midnight` | `0 0 * * *` |
| `@weekly` | `0 0 * * 0` |
| `@monthly` | `0 0 1 * *` |
| `@yearly`, `@annually` | `0 0 1 1 *` |

Refused:

| Input | Reason |
|---|---|
| Six fields, or any count other than five | Seconds are not supported |
| `?`, `L`, `W`, `#`, such as `L`, `15W`, `MON#2` | Not supported |
| `@reboot` and any other macro | Not supported |
| Empty list items, a missing value, a step of 0 | Malformed |
| A value outside its field's range, an unknown name | Out of range |
| A range that runs backwards, such as `FRI-MON` | Malformed |
| An expression with no matching date within five years, such as `0 0 31 2 *` | Never fires. A leap-day expression such as `0 0 29 2 *` is accepted |
| More than 128 characters | Too long |

## Time zones

A cron expression is evaluated in the schedule's time zone, on local wall-clock minutes.

| Item | Rule |
|---|---|
| Value | An IANA zone name such as `Europe/London` or `America/New_York`. Case-sensitive. At most 64 characters |
| Default | `UTC` |
| Source | The zone database installed with dockmin, not the host's |
| Refused | A name not in the database. The pseudo-zones `localtime`, `Factory`, `posixrules`, `posix`, `right`, and any name beginning `posix/`, `right/` or `SystemV/` |
| Jobs without an automation | Always `UTC` |

### Daylight saving time

| Local time | Behaviour |
|---|---|
| Does not exist (clock moves forward) | Fires at the instant the gap ends. Several times inside one gap fire once |
| Occurs twice (clock moves back) | Fires once, at the first occurrence |

- An hourly cron job in a zone whose clock moves back therefore skips the repeated hour.
- Use `UTC`, or an interval, for a job that must fire at a fixed spacing.

## See also

- [Jobs](Administration-Jobs#schedules)
- [Job runs](Administration-Jobs-Runs)
- [Automation](Operations-Automation#schedules)
