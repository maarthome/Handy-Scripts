# LV2-scripts

## lv2-dedupe-CLAUDE.sh

Finds LV2 plugins installed twice (same plugin URI **and** same plugin name in more than one `.lv2` folder) and removes the oldest
bundle. Removed bundles go into one backup, `/OLD_PLUGINS.tar.gz`. If a file in the folder to be removed has
the same date and time as, or is newer than, the one kept, nothing is removed automatically: both folders
are listed and you choose which to remove, or no action.

Preview first (changes nothing), then run:

    ./lv2-dedupe-CLAUDE.sh -n
    ./lv2-dedupe-CLAUDE.sh

Restore: `sudo tar -xzf /OLD_PLUGINS.tar.gz -C /`
