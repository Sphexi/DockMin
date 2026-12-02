A terminal starts a new process in a running container and connects it to the browser. Attach connects the browser to the container's main process instead. Both need JavaScript; without it the terminal page reads `JavaScript is required` and links to a new form.

## Who may open a terminal

| Condition | Result |
|---|---|
| Administrator | May open a terminal in any running container, local socket environments included |
| Standard user | Needs write access to the container in a remote environment |
| Standard user with read access only | Refused. This includes every container of a local socket environment |
| Container the user may not see | Not found |
| The container dockmin runs in, any role | Refused. Exec and attach are both refused ([dockmin's own container](Usage-Containers#dockmins-own-container)) |
| Standard user, container uses [administrator-only options](Usage-Containers-Create#options-restricted-to-administrators) | Refused. A configuration that cannot be read counts as using an unrecognised option |
| Container not running | Refused |
| Container held by an action ([Busy containers](Usage-Containers-Lifecycle#busy-containers)) | Refused until the action finishes |
| No terminal free | Refused ([Limits](Reference-Limits-Containers)) |

The form page shows a refusal in place of the form. A refusal on open names the reason and links back to the container. The messages are in [Troubleshooting](Troubleshooting-Containers#terminal-and-attach).

## Open a terminal

1. Open a running container's page and select `Open terminal`.
2. Set the command (default `/bin/sh`), the working directory and, for administrators, the user. Select `Open terminal`.
3. The terminal page connects. The status line reads `Connecting.` and then `Connected.`.
4. Type in the terminal. `Ctrl+Shift+F6` moves focus out ([Leave the terminal](#leave-the-terminal)).
5. If the page shows a refusal or an ending message, match it in [Troubleshooting](Troubleshooting-Containers#terminal-and-attach).

Opening the form changes nothing. The connection starts the process and records the session ([Activity](Reference-Activity-Events-Containers#terminal-and-attach)). The terminal has a pseudo-terminal and fits the browser window, resizing with it.

## Terminal form

| Field | Accepted values | Default | Effect | Who may set it |
|---|---|---|---|---|
| Command | Up to 1024 characters and 64 words; no null characters. Split into words before it is sent | `/bin/sh` (a blank field uses it) | The program started in the container | All |
| Quick choices | `/bin/sh`, `/bin/bash`, `/bin/ash` | None | Buttons with JavaScript, suggestions in the field without | All |
| Working directory | An absolute path of up to 1024 characters | The container's own | Directory the process starts in | All |
| User | `name` or `uid`, optionally `:group` or `:gid`; up to 256 characters of letters, digits, `_`, `.` and `-` | The container's user | User the process runs as | Administrators |

The field is not offered to a standard user. An invalid form is shown again with every value kept; the messages are in [Troubleshooting](Troubleshooting-Containers#terminal-and-attach).

### Command splitting

| Rule | Detail |
|---|---|
| Splitting | POSIX shell quoting: single quotes, double quotes and backslash escapes |
| Execution | The words are sent to the Engine as an argument list. No shell runs the command |
| Not interpreted | Pipes, redirection, `&&`, `;`, `$VARIABLE`, globbing and `~` reach the program as literal text |
| Using a shell | `/bin/sh -c 'ls /etc \| head'` |

## Leave the terminal

`Ctrl+Shift+F6` moves focus from the terminal to the link `Back to the container`. Every other key goes to the terminal. Closing the page or following a link closes the session.

The terminal page states the escape above the screen: `Press Ctrl+Shift+F6 to move focus out of the terminal. Every other key goes to the terminal.`

## Screen readers

| Item | Behaviour |
|---|---|
| Output | Terminal output is exposed to assistive technology as text rows in every session |
| Status line | A polite live region: `Connecting.`, `Connected.` and the ending message |
| End of session | Input is disabled. If focus was in the terminal, it moves to `Open a new terminal` |

## Processes that outlive a terminal

**A command can keep running in the container after its session ends.** The session closing does not stop an exec process, whatever the reason: closing the page, an idle or session-length limit, a lost connection or lost access. Only a program named `sh`, `bash`, `ash` or `dash` receives a hang-up.

| Item | Detail |
|---|---|
| Programs hung up | `sh`, `bash`, `ash` and `dash`, by the name of the program's file. Every other program is unchanged |
| Start | The shell runs with `-c`, prints a marker, `ESC ] 5379 ; <pid> BEL`, and replaces itself with the command |
| Marker | Removed from the start of the output before the browser sees it. The output is held for at most 32 bytes and 1 second while it could still be the marker |
| Signal | When the session ends and the process is still running, a second exec in the same container sends `SIGHUP` to the process group of the recorded process id, as the user the session chose, or the container's default user |
| Not sent | The process already exited, the container stopped, the environment closed, or no marker was read |
| Not stopped | A process that ignores `SIGHUP`, or that left the process group |
| Page | `The session ended, but the command may still be running in the container.` Shown when the process is still running after the hang-up, or when no hang-up applies |
| Detection | After the session closes, dockmin asks the Engine for up to 1 second whether the process is still running |
| Stopping it | Open a new terminal and stop it, or [stop or kill](Usage-Containers-Lifecycle#lifecycle-actions) the container |

A process that has exited is not flagged. The activity rows record `hangup_ready` when the command was wrapped, `hangup_sent` when a hang-up was attempted, and whether the process was still running ([Activity](Reference-Activity-Events-Containers#terminal-and-attach)).

## Attach

Attach connects the browser to the container's main process.

1. Open a running container's page. `Attach` is shown only when the container qualifies.
2. Select `Attach`, then `Connect`.
3. Type in the terminal. `Ctrl+C` or `Ctrl+D` goes to the main process and can stop the container.
4. Close the page, or press the detach keys, to leave the container running.

| Rule | Detail |
|---|---|
| Offered | The container is running with a terminal and open standard input (started with the `-i` and `-t` options), and no other session is attached. The access conditions of [Who may open a terminal](#who-may-open-a-terminal) apply |
| Not offered | A container without a terminal and open standard input, or one that closes standard input when a session detaches, which usually stops it. Open a terminal instead |
| One attach per container | Across all users |
| Form | A `Connect` button. There is no command, working directory or user |
| Detach | Closing the page detaches and leaves the container running. The detach keys `Ctrl+@`, `Ctrl+^`, `Ctrl+@`, `Ctrl+^`, pressed in turn, also detach |
| Resize | Resizes the container's own terminal |
| Container busy | Refused while an action holds the container. Attach itself takes no hold |
| Limits, re-checks, leaving the terminal | As for exec |

The attach form states that the activity log records that a session was attached and for how long, and that what is typed and printed is not recorded. The refusal messages are in [Troubleshooting](Troubleshooting-Containers#terminal-and-attach).

## Session endings

The terminal page shows one message when a session ends. After any ending the page offers `Open a new terminal` and `Back to the container`.

| Ending | Shown as |
|---|---|
| The process exited, the session detached, or the container stopped | Neutral status |
| The browser closed the connection | Nothing; the page is gone |
| An idle, session-length or access ending, an expired sign-in, a host or connection error | Error |
| An ending whose process may still run | Warning |

The messages are in [Troubleshooting](Troubleshooting-Containers#terminal-and-attach).

| Limit | Value |
|---|---|
| Terminals per user | 2 |
| Terminals per instance | 16 |
| Idle | 15 minutes without input. At 14 minutes the page reads `This terminal closes in one minute unless you type.` Typing clears the warning. Output does not count as activity |
| Session length | 4 hours |
| Scrollback | 5000 lines |

The server checks the session and the user's write access every 60 seconds. The session ends within about 60 seconds when the user signed out or was disabled, the user was an administrator when the terminal opened and is not now, write access to the container was lost, or the browser session expired. Input in the terminal extends the browser session's inactivity expiry at each check; output does not. Three checks in a row that cannot be completed also end the session.

## See also

- [Containers](Usage-Containers)
- [Troubleshooting containers](Troubleshooting-Containers)
- [Limits](Reference-Limits)
- [Security](Reference-Security)
- [Accessibility conventions](Contributing-Frontend-Conventions-Accessibility)
