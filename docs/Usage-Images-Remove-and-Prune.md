Removal of one image, of several selected images, and of unused images. All three are administrator-only and name the exact targets before acting. Bindings are kept by every removal.

## Remove an image

Removal deletes an image and every reference to it.

1. On the image page or list, select `Remove`.
2. Read the confirmation: the environment, the image, every reference (at most 100, then `and N more`), the size and the containers using it.
3. Select `Remove image`. For an image a container uses, select `Continue to force removal` and then `Force remove image`.
4. The list opens with `Image removed.`

| Item | Value |
|---|---|
| Not in use | Each reference is removed by name, only while the name still belongs to this image, then the image by id and the layers no other image shares. Containers are not affected |
| In use | The first confirmation only leads to a second, the forced confirmation |
| Force | The image is removed by id in one call, whatever its references. Docker refuses a forced removal while a running container uses it |
| Bindings | Kept |
| Reviewed state | The confirmation carries a digest of the references and the number of containers using the image. A difference refuses the removal |

| Result | Message |
|---|---|
| Removed | `Image removed.` on the list |
| In use, not forced | `The image is used by one or more containers.` |
| Other images are built on it | `Other images are built on this one. Remove them first.` |
| References or container count changed | `This image changed since you reviewed it; nothing was changed.` |
| Changed while the removal ran | `This image changed while the action ran, and part of it may already be done. Review the image and try again.` |
| Another action holds the image | The busy message of a [pull or push](Troubleshooting-Images-and-Registries#pull-and-push) |
| Image gone | `The image no longer exists.` |
| Docker refused | `Docker refused the action.` |
| Host unavailable | The host message ([Troubleshooting environments](Troubleshooting-Environments)) |

Docker's own error text is never shown.

## Bulk removal

Bulk removal deletes several images in one reviewed step.

1. Tick the `Select` checkbox of each image on the list (1 to 25).
2. Select `Remove selected...`. The confirmation lists each image and whether it is removed or kept.
3. Select `Remove {N} images`. The result page lists one row per image.

| Item | Value |
|---|---|
| Selection | 1 to 25 images: `Select at least one image.` and `Select at most 25 images.` |
| Confirmation | Lists each image: its first reference, short id, size, the other references (at most 100, then `and N more references`) and whether it is removed or kept. Nothing changes |
| Left out | A selected id that is not an image of the host is counted and reported as left out |
| In use | An image a container uses is named and kept. The confirmation lists the containers the viewer may see, counts the rest, and links `Force remove...` to the forced confirmation of that image |
| Force | Not available in bulk |
| Run | Each image is removed on its own, in the order submitted, as a removal without force. A refusal or failure on one image is that image's result and does not stop the others. Nothing is rolled back |
| Reviewed state | The references and the use count are read again for each image. A difference skips it |
| Result | `{N} of {M} images removed`, `Up to {size} freed` and one row per image. Layers shared with other images are not counted twice by Docker, so the real figure can be lower |

| Result per image | Message |
|---|---|
| `Removed` | `Removed.` |
| `Kept: in use` | `In use by a container. Remove it on its own page to force.` Links to the forced confirmation |
| `Skipped: changed since you reviewed it` | `This image changed since you reviewed it; nothing was changed.` |
| `Skipped: busy` | `Another action on this image is in progress.` |
| `Already gone` | `Not found, or already removed.` |
| `Unreachable` | The host message |
| `Failed` | `Other images are built on this one. Remove them first.`, `Docker refused the action.` or `The image could not be removed.` |

Each removal records its own activity row marked as part of a batch ([Image events](Reference-Activity-Events-Usage#images)).

## Prune

Pruning removes unused images in bulk.

1. Select `Prune images` on the image list.
2. Choose `Dangling images` or `Unused images` under `What to prune` and select `List the images`.
3. Read the heading `{N} images would be removed` and the list of exactly those images. With no candidates the page reads `Nothing to prune.`
4. Select `Remove {N} images`. The result page shows each image's outcome and `Up to {size} freed`.

![Prune confirmation for unused images](images/Usage-Images-2.webp)

| Mode | Selects |
|---|---|
| `dangling` | Images with no tag that no container uses |
| `unused` | Every image no container uses, tagged or not |

| Item | Value |
|---|---|
| Limit | At most 100 images, largest first. The list, its count and the button name only the images in this prune |
| Notice | The rest: `{N} more images are not in this prune. Run it again afterwards for the rest.` (`1 more image is not in this prune.`) |
| Run | The candidates are read again. An image that changed since the listing is skipped. Each image is removed on its own, without force, and a failure does not stop the others |
| Freed | `Up to {size}`. Layers shared with images that stay are not freed |
| Bindings | Kept |

| Result per image | Meaning |
|---|---|
| `Removed` | Gone |
| `Skipped: changed since you reviewed it` | References changed, or no longer a candidate |
| `Skipped: a container uses it now` | A container uses the image now |
| `Skipped: another operation is running on it` | Another operation is running on the image |
| `Already gone` | The image is gone |
| `Failed` | Docker refused or the host failed |

## See also

- [Images](Usage-Images)
- [Credential bindings](Usage-Images-Credential-Bindings)
- [Containers](Usage-Containers)
- [Removal of replaced images](Operations-Automation-Container-Updater-Holds-and-Cleanup#removal-of-replaced-images)
