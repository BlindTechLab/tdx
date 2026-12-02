# Tongdaxin Helper

Version 1.0 (2026-12-01). For NVDA 2026.3.1 (minimum 2023.1), mainly used with the Tongdaxin finance terminal V7.622.

Note: this add-on was formerly named liuTools. From this version it is renamed to "Tongdaxin Helper" and the version restarts at 1.0. The internal add-on ID is unchanged, so upgrading from liuTools 1.1.1 or earlier is a plain overwrite install; bound custom regions and customised gestures are kept.

Tongdaxin's watchlist table and analysis charts are self-drawn, so NVDA's native browse cursor does not match the on-screen rows and columns. This add-on organises content by the actual position of on-screen text:

1. **Row/column browsing**: the window's text is split into a grid; browse and read it cell by cell with the numpad, with mouse click/right-click on the current cell.
2. **Watch announcements**: watch up to 9 cells (e.g. prices); changed values are announced. A watch overview key reports what is being watched at any time.
3. **Chart region keys**: one key reads one chart region (top data, main pane, sub panes, OHLC row, five-level order book). Any lines can also be marked as a custom region bound to a key; a region overview key reports the bindings.

The add-on only reads on-screen text, splits it and speaks it. It never simulates cursor keys or operates the target window; the only exception is the numpad slash/asterisk mouse clicks below.

## Install

Open the "通达信辅助-1.0.nvda-addon" file and confirm, or use "Install from external source" in NVDA's Add-on Store, then restart NVDA. NumLock must be on.

## Row/column browsing mode

Toggle: **NVDA+Z**. On: "行列浏览开", position at the first cell. Off: all watch points are cleared.

In mode: numpad 7 = first cell, 1 = last cell, 8/2 = previous/next row (reads the row name), 9/3 = up/down within the column, 6/4 = next/previous cell (crossing rows at edges), 5 = re-read current cell, slash = click, asterisk = right-click. Only the cell content is spoken (no column names or coordinates). Every key press re-reads the screen live.

## Watching (9 slots + overview key)

Slot keys: **Shift+Windows+numpad 1..9** (mode only, act on press; key auto-repeat while held is ignored). Pressing a slot key with the cursor on a cell: empty slot = start watching and announce "监视 N, name, value"; slot holding another cell = replace it; slot already watching this cell = stop it; cell watched by another slot = announces which slot.

Watch overview key: **Shift+Windows+numpad Plus**. Single press: announces the overview in slot order, e.g. "共 3 个监视点。1号槽，…，29.05；…" or "目前没有监视点". Long press (about 0.6 s): stops all watching (a 1200 Hz beep confirms; "全部监视已停止" is announced on release).

Values are compared every 3 seconds; only changes are announced. Turning the mode off clears all watch points.

## Chart region keys and custom regions

Region keys: **NVDA+Shift+numpad 1..9** (Tongdaxin in foreground; mode not required). Defaults: 1 top data, 2 main pane, 3-6 sub panes 1-4, 7 OHLC data row, 8 five-level order book (price and quantity per level, all ten levels or nothing), 9 no default ("区域9未绑定" until bound).

Region overview key: **NVDA+Shift+numpad Plus**, single press announces the custom-region bindings (read-only). Long press enters region-delete state (announces the bindings); then pressing a region key deletes that binding, or press Plus again to cancel.

Custom regions: in browsing mode, NVDA+Shift+numpad Divide sets the start line, NVDA+Shift+numpad Multiply sets the end line, then press a region key (1..9) to bind. Binding over an existing region replaces it. Regions are stored as window-relative proportions in liuToolsRegions.json in the NVDA configuration directory, so they survive upgrades and resolution changes.

All keys except the in-mode numpad keys can be remapped under NVDA Preferences > Input gestures, category "行列浏览". Never remap watch keys to numpad Delete: on common keyboards that key is Delete, which deletes watchlist stocks in Tongdaxin.

NVDA+Shift+K and NVDA+Shift+Q are no longer bound (Q was the old region-delete entry, replaced by long-pressing Plus).

## Version history (brief)

- liuTools 1.0/1.0.1 (2026-11-30): row/column browsing, watching, seven chart region keys, custom regions; 1.0.1 fixed custom regions reading a neighbouring row.
- liuTools 1.1/1.1.1 (2026-12-01): nine watch slots (Shift+Win+numpad 1..9); custom regions extended to 9 slots; five-level order book key (NVDA+Shift+numpad 8); 1.1.1 added prices to the order book readout.
- Tongdaxin Helper 1.0 (2026-12-01): renamed, version reset. Watch overview key (Shift+Win+numpad Plus: single press overview, long press stop all); slot keys act on press without long-press; region overview key (NVDA+Shift+numpad Plus single press); region delete moved to long-pressing NVDA+Shift+numpad Plus; NVDA+Shift+Q removed.
