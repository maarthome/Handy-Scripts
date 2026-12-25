# LV2-scripts

## lv2-dedupe-CLAUDE.sh

Finds LV2 plugins installed twice (same plugin URI **and** same plugin name in more than one `.lv2` folder) and removes the oldest
bundle. Removed bundles go into one backup, `/OLD_PLUGINS.tar.gz`. If a file in the folder to be removed has
the same date and time as, or is newer than, the one kept, nothing is removed automatically: both folders
are listed and you choose which to remove, or no action.

How doubles are found: with `lv2ls` / `lv2info` (lilv, the same code the hosts use) when they are installed, otherwise
with a built-in reader. A double is the same plugin URI **and** the same plugin name in two bundles that each carry
their own binary. Complement bundles (`omx-complement-*`, which only add a MOD-GUI and point to the binary of
another bundle) are never doubles, and a bundle whose files another bundle uses is never removed.

Searched folders (plugin folders only, `$LV2_PATH` is not used): `/usr/lib/lv2`, `/usr/lib/<arch>/lv2`,
`/usr/local/lib/lv2`, `/usr/local/lib/<arch>/lv2`, `~/.lv2`, `/zynthian/zynthian-plugins/lv2`.
Other folders can be given as arguments.

Preview first (changes nothing), then run:

    ./lv2-dedupe-CLAUDE.sh -n
    ./lv2-dedupe-CLAUDE.sh

Restore: `sudo tar -xzf /OLD_PLUGINS.tar.gz -C /`

## MOD-UI versions are never removed

`omx-complement-*` bundles (and any bundle that is the only one of a pair with a `modgui`) are the MOD-UI version of a
plugin. They are listed as "kept" and are never removed, even when the other bundle of the pair is older.
