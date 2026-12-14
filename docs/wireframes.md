# Wireframe notes - desktop and mobile

Phase 1 ships one screen with two modes: the file manager and Trash. Phase 2
adds the editor beside it. The notes below describe what the build does today,
not an aspiration.

## Desktop (>= 861 px)

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ☰  Fono                                            [ vault name ]           │ 56px top bar
├───────────────┬──────────────────────────────────────────────────────────────┤
│ VAULT         │ vault / Projects / Project Alpha                             │ breadcrumbs
│               │                                                              │
│ ▾ All files   │ [New file] [New folder] [Rename] [Move] [Copy] [Delete]      │ toolbar
│   ▸ Home      │                                  Select an item to rename…   │
│   ▸ Notes     │ ┌──────────────────────────────────────────────────────────┐ │
│   ▾ Projects  │ │ NAME ▲        │ TYPE       │ SIZE │ MODIFIED  │         │ │
│     ▸ Alpha   │ │ DIR assets    │ Folder     │  —   │ 2 min ago │   ⋮     │ │
│   ▸ Tables    │ │ MD  index.md  │ Page       │ 8 B  │ 2 min ago │   ⋮     │ │
│               │ │ MD  plan.md   │ Page       │ 6 B  │ 2 min ago │   ⋮     │ │
│               │ └──────────────────────────────────────────────────────────┘ │
│               │ [Previous] [Next]  Page 1 of 1 · 3 items   Per page [25 ▾]  │ pager
│ Trash         │                                                              │
│ Rescan Vault  │                                                              │
│ Change Vault  │                                                              │
└───────────────┴──────────────────────────────────────────────────────────────┘
  280px fixed                     flexible, min 0
```

Notes:

- Sidebar is 280 px and sticky; it scrolls independently of the list.
- The tree shows **folders only**, loaded one level per expansion. `▸` appears
  only when a folder has child folders.
- Breadcrumbs are the primary way back up; the tree is the shortcut.
- The toolbar is the discoverable path for every action. The `⋮` row menu repeats
  the same actions for the row under the pointer, so nothing depends on hover.
- Column headers are sort buttons with `aria-sort`; clicking toggles ascending /
  descending and resets to page 1.
- The list is paginated (25/50/100 per page), never virtualised, because one page
  is small by construction.
- `index.md` carries an `index` badge so a folder-backed page is recognisable.
- Files that are not folders show `has_children: null`; the row menu drops
  "Open" for them.

## Mobile (<= 860 px)

```
┌──────────────────────────────┐        ┌──────────────────────────────┐
│ ☰  Fono          [ vault ]   │        │ ☰  Fono          [ vault ]   │
├──────────────────────────────┤        ├──────────────────────────────┤
│ vault / Projects             │        │ VAULT                        │
│                              │        │ ▾ All files                  │
│ [New file] [New folder]      │        │   ▸ Home                     │
│ [Rename] [Move] [Copy]       │        │   ▸ Notes                    │
│ [Delete]                     │        │   ▾ Projects                 │
│                              │        │     ▸ Alpha                  │
│ ┌──────────────────────────┐ │        │   ▸ Tables                   │
│ │ NAME ▲        │ MODIFIED │ │        │                              │
│ │ DIR Alpha     │ 1 min    │⋮│        │ Trash                        │
│ └──────────────────────────┘ │        │ Rescan Vault                 │
│ [Prev] [Next] 1 of 1 · 1     │        │ Change Vault                 │
│ Per page [25 ▾]              │        └──────────────────────────────┘
└──────────────────────────────┘         drawer over a dimmed scrim
        main view                              drawer open
```

Notes:

- Below 860 px the sidebar becomes a drawer: `transform: translateX(-102%)` until
  the hamburger opens it, with a scrim behind. The drawer closes on scrim tap,
  Escape, or any navigation inside it.
- The table drops the Type and Size columns; Name and Modified stay, and every
  row keeps its `⋮` button so no action depends on hover.
- Toolbar buttons wrap onto two or three rows and stay at least 38 px tall for
  touch.
- Dialogs are native `<dialog>` elements sized `min(520px, 100vw - 24px)`, so they
  never overflow a phone.
- The folder picker (move/copy) is a walk-in list with a breadcrumb line and one
  primary button ("Move here"), which works with a thumb and avoids a drag target.

## States

| State | What the user sees |
| --- | --- |
| First run | Centred setup card: explain the Vault, one path field, one primary button, the hint that the folder must already exist |
| Loading | Six shimmering placeholder rows inside the list shell, plus a screen-reader "Loading items…" line |
| Empty folder | Dashed panel: "This folder is empty", one sentence, and a **New file** button |
| Empty Trash | Dashed panel: "Trash is empty" with a **Back to files** button |
| Error | Red-tinted panel with the server's message, a hint about removable drives, and **Try again** |
| Unavailable Vault | The same error panel, from `409 vault_unavailable`, with the same retry path |
| Busy | Toolbar buttons disable while a request runs; the list keeps its last content until the new page arrives |
| Toast | Bottom centre, 3.2 s for success, 7 s for errors, readable on a phone |

## Interaction and accessibility

- Rows are `tabindex="0"`; Enter opens a folder, `F2` renames, `Delete` deletes.
  None of these is required: every one also exists as a button.
- Selection is `aria-selected` on the row and is mirrored in the toolbar note.
- Dialogs trap focus (native `<dialog>`), close on Escape, and focus the input.
- The sort buttons expose `aria-sort`; the tree exposes `role="treeitem"` and
  `aria-expanded`.
- Colour is never the only signal: the selected row also has a left accent bar,
  and the `index` badge carries text.
- `prefers-color-scheme: dark` is supported through CSS custom properties, and
  `prefers-reduced-motion` disables the skeleton animation.

## Not in this phase

Tabs, the editor pane, the properties panel, search, and the command palette
belong to later phases. The layout reserves no space for them yet, so the file
manager stays a clean single-column workspace until the editor arrives.

## Editor panel (Phase 2)

Opening a file replaces the list with the editor; the sidebar and breadcrumbs
stay, so the way back is always visible.

```
┌───────────────┬──────────────────────────────────────────────────────────────┐
│ VAULT         │ vault / Notes                                                │
│               │ ┌──────────────────────────────────────────────────────────┐ │
│ ▾ All files   │ │ Back to files  Ideas.md        [All changes saved] [Save]│ │
│   ▸ Home      │ │                Notes/Ideas.md · Page · 54 B · just now   │ │
│   ▾ Notes     │ ├──────────────────────────────────────────────────────────┤ │
│   ▸ Projects  │ │ [B][I][H2][List][Todo][Quote][Link][Image]   [Edit|Split|Preview] │
│   ▸ Tables    │ ├───────────────────────────┬──────────────────────────────┤ │
│               │ │ # Ideas                   │ Ideas                        │ │
│               │ │                           │                              │ │
│               │ │ - one                     │ • one                        │ │
│               │ │ - two                     │ • two                        │ │
│               │ │                           │                              │ │
│               │ │ ## Details                │ Details                      │ │
│               │ │                           │                              │ │
│               │ │ Some **bold** text.       │ Some bold text.              │ │
│               │ └───────────────────────────┴──────────────────────────────┘ │
│ Trash         │  editor (mono)              preview (rendered)               │
│ Rescan Vault  │                                                              │
│ Change Vault  │                                                              │
└───────────────┴──────────────────────────────────────────────────────────────┘
```

- **Save state** is always on screen: *All changes saved*, *Unsaved changes*,
  *Saving…*, *Save failed*, *Changed on disk*. It is a label, not a colour alone.
- **Conflict banner** spans the panel under the header with two buttons:
  *Reload from disk* and *Save mine anyway*. It appears when the version poll or
  a save finds the file changed underneath.
- **Modes**: Split is the desktop default; on a phone the default is Edit and the
  switcher has two options, because two panes do not fit.
- **CSV** replaces the panes with a grid: a header row of inputs (rename in
  place), a `⋮` per column and per row for insert / move / delete / sort, a filter
  box, and Import/Export in the toolbar. Cells are textareas so a quoted field
  with a newline can be edited without being flattened; the grid scrolls
  horizontally on a phone instead of collapsing into cards.
- **HTML** shows code beside a preview iframe with `sandbox=""` (no scripts, no
  same-origin). Nothing from the page can run in the app.
- **Images** open as a centred preview with size and type; other binaries show a
  details panel with a download link.
- Leaving a dirty editor asks before discarding, and closing the tab warns.

