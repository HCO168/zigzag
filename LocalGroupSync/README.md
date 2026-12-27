# Local native tab group sync (experimental)

This fork pairs selected, open Chrome groups on one Mac with native groups in a dedicated Zigzag Dev profile. It does not use bookmarks, the clipboard or remote cloud APIs. It is separate from the bookmark relay. It cannot enumerate saved Chrome groups that are not open in a window.

## Set up

1. Build the Debug application described in the project contribution guide. Use your own bundle identifier ending in `.dev`. Keep the normal browser separate. Use one regular window and its first space. Close the dev app while configuring it.
2. With Python 3.10 or later, run the following commands from this directory. Substitute exact, distinct group names for the examples. Pass a single quoted '*' to opt in to all named groups, including future ones. This also expands an existing installation while preserving its tokens. Use HTTPS pages only. Start with small, non-sensitive groups.
   ```sh
   python3 install.py "Research" "Reading"
   root="$HOME/Library/Application Support/LocalGroupSync"
   mkdir -p "$HOME/Library/LaunchAgents"
   install -m600 "$root/local.zigzag.tabgroups.plist" "$HOME/Library/LaunchAgents/"
   launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/local.zigzag.tabgroups.plist"
   ```
3. Start Zigzag Dev, then use Chrome's extension manager in the intended profile to load the generated unpacked `Extension` subfolder of `root`. Do not load the repository itself. Do not allow incognito mode. The first browser to publish a group supplies its initial contents. If a group with the same name but different pages already exists on the other side, resolve it manually.
4. Chrome watches group and tab events and polls approximately every 30 seconds. Zigzag checks approximately every 8 seconds. Browser sleep and OS scheduling may delay this. The Chrome extension badge shows a group count, ? for a failed exchange or ! for a conflict. Check chrome.status and zigzag.status for pending changes, conflicts, blocked groups and last contact. Both clients must run for live propagation.
5. Stop with `launchctl bootout "gui/$(id -u)/local.zigzag.tabgroups"` and disable the extension. Remove the launch agent plist to prevent automatic startup at next login.

## Behavior and privacy

- Group membership, ordering (including repeated URLs), and names travel both ways. Folding stays local. A closed group appears under the Zigzag Dev sidebar + → Synced Tab Groups or in the Chrome extension popup. Only selecting a group creates its tabs. Prefer Chrome’s own saved-group menu for groups already saved in Chrome to avoid creating a second copy. A name selects a group initially. Local identifiers continue to track it after a rename. No attempt is made to synchronize colors, site storage, cookies, page content, form fields, tab history, media state, or saved groups that Chrome does not expose.
- Newly mirrored Zigzag tabs use the session restore path without loading every page. Chrome may load a new background URL immediately. Moving a page out of a group does not close it remotely. Navigating to another URL can leave the former page ungrouped. Closing an entire group does not close its counterpart. Reopen it to resume. Concurrent edits to different fields merge. Conflicting edits to the same field pause propagation until manually reconciled.
- Chrome collaborative groups and groups with filtered URLs publish only eligible pages and do not accept edits from Zigzag. Editing these copies may cause a conflict. Private windows, pinned, split and nested tabs are excluded. The relay and clients filter non-HTTPS URLs, numeric hosts, embedded credentials and common authentication parameters. This heuristic cannot recognize all secret links. Do not enroll groups with sensitive URLs. Chrome can sync its own groups to Google according to existing account settings.
- Tokens, current state and up to 30 previous states are user-private files on the Mac, not separately encrypted. Never upload or share the generated directory. Chrome's tabs permission enables access to tab metadata. The extension has no content scripts. Requests use separate bearer credentials for each client and a loopback-only endpoint on port 18649. The generated extension is restricted to that destination with CSP.
- Run `python3 -m unittest -v test_relay` for relay checks. An isolated browser smoke test should use separate data directories, a temporary relay and disposable groups. Never run two relays on the same port.
