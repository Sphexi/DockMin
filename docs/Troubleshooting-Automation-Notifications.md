Messages and symptoms of notification channels: test results, delivery failures, stored secrets and channel forms.

## Notification delivery

| Symptom | Cause | Next step |
|---|---|---|
| Test reads `Failed` | A test error | Read the text, correct the address or credential, save, test again ([Test](Administration-Notifications#test)) |
| `Last error` is set and no message arrives | Three attempts failed | Fix the cause. New events are delivered; the removed entries are not resent |
| A channel receives nothing | No event type ticked, the channel is `Disabled`, or the environment scope excludes the event | [Event types](Administration-Notifications-Event-Types#event-types) |
| `Stored secrets of this channel cannot be opened with the current key` | The key that sealed the secrets is not loaded | [Encryption](Administration-Encryption); enter each secret again |
| `Changed since it was reviewed; nothing was saved.` | The channel changed after the form loaded | Open the channel again and repeat the edit |
| A message reads `Output recorded; open the event to read it` | `Include command output` is off for the channel | [Command output](Administration-Notifications#command-output) |
| New events are not sent after a failure | The channel waits 120 s or 480 s before its next attempt | Wait, or correct the channel and save it ([Delivery](Administration-Notifications#delivery)) |
| A container restart by an automation gives no message | The channel is not subscribed to `Container restarted by an automation` | [Event types](Administration-Notifications-Event-Types#event-types) |
| Messages wait and nothing is sent | The sender's job is paused, disabled or its subsystem is off | [Pause, resume and switches](Administration-Jobs#pause-resume-and-switches) |

## Delivery error texts

The channel page and the activity row show these texts. The activity row also holds the code as its reason. No text from the receiver is kept.

| Message | Cause | Fix |
|---|---|---|
| `This address is on this server or a link-local network. Set DOCKMIN_PERMITTED_INTERNAL_NETWORKS to allow it.` | Code `address_refused`: the receiver is on this server or a link-local network | [Address policy](Reference-Security#address-policy) |
| `The host name of the receiver could not be resolved.` | Code `dns` | Correct the address or credential, save, test again ([Test](Administration-Notifications#test)) |
| `A connection to the receiver could not be made, or it was lost.` | Code `tcp` | Correct the address or credential, save, test again ([Test](Administration-Notifications#test)) |
| `The TLS connection to the receiver could not be established.` | Code `tls`. For an email channel on `STARTTLS`, also a server that does not offer STARTTLS | Correct the address or credential, save, test again ([SMTP](Administration-Notifications#channel-types)) |
| `The certificate of the receiver was not accepted.` | Code `certificate` | Correct the address or credential, save, test again ([Test](Administration-Notifications#test)) |
| `The receiver did not answer in time.` | Code `timeout` | Correct the address or credential, save, test again ([Delivery](Administration-Notifications#delivery)) |
| `The receiver sent a reply that could not be understood.` | Code `protocol` | Correct the address or credential, save, test again ([Test](Administration-Notifications#test)) |
| `The address or credentials stored for this channel are not usable.` | Code `invalid_target` | Correct the address or credential, save, test again ([Channel types](Administration-Notifications#channel-types)) |
| `The mail server refused the user name or password.` | Code `smtp_auth` | Correct the address or credential, save, test again ([Channel types](Administration-Notifications#channel-types)) |
| `The mail server refused the message.` | Code `smtp_refused` | Correct the address or credential, save, test again ([Test](Administration-Notifications#test)) |
| `The receiver answered with HTTP status <nnn>.` | Code `status_<nnn>`: any status outside 200 to 299 | Correct the address or credential, save, test again ([Test](Administration-Notifications#test)) |

## Channel form messages

| Message | Cause | Fix |
|---|---|---|
| `Enter a name.` | The channel name is empty | [Channels](Administration-Notifications#channels) |
| `The name is at most 100 characters.` | The channel name is over 100 characters | [Channels](Administration-Notifications#channels) |
| `The name may not contain control characters.` | The channel name has a control character | [Channels](Administration-Notifications#channels) |
| `A channel with this name already exists.` | Another channel has the name, ignoring case | [Channels](Administration-Notifications#channels) |
| `At most 200 channels can be configured.` | 200 channels exist | [Channels](Administration-Notifications#channels) |
| `The destination changed, so enter this again.` | A required secret was left blank after the address, the secret header name, the server address or the mail server changed | [Secrets](Administration-Notifications#secrets) |
| `The stored secrets cannot be read with the current encryption key. Enter them again.` | The key that sealed the secrets is not loaded. A save or a test is refused until each stored secret is entered again or removed | [Secrets](Administration-Notifications#secrets) |
| `Changed since it was reviewed; nothing was deleted.` | The channel changed after the delete confirmation page opened | [Delete a channel](Administration-Notifications#delete-a-channel) |
| `Choose an event type from the list.` | A test named an event type that is not in the list | [Test](Administration-Notifications#test) |
| `Choose event types from the list.` | A subscription save named an event type that is not in the list | [Event types](Administration-Notifications-Event-Types#event-types) |
| `Choose all environments or the listed ones.` | A subscription save chose neither scope | [Event types](Administration-Notifications-Event-Types#event-types) |
| `An environment was deleted. Review the list again.` | A listed environment no longer exists | [Event types](Administration-Notifications-Event-Types#event-types) |
| `More environments exist than are listed. Only the ones listed can be ticked.` | The subscriptions page lists up to 500 environments, sorted by name | [Event types](Administration-Notifications-Event-Types#event-types) |
| `Enter an absolute http or https address with no query or fragment, up to 512 characters.` | The link base URL is not an absolute address of that form | [Link base URL](Administration-Notifications-Messages#link-base-url) |

## See also

- [Notifications](Administration-Notifications)
- [Encryption](Administration-Encryption)
- [Address policy](Reference-Security#address-policy)
- [Jobs](Administration-Jobs)
- [Troubleshooting automation](Troubleshooting-Automation)
