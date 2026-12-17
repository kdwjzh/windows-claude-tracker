# 0011 One service order for the widget and the Usage page

- Status: accepted
- Date: 2026-12-17

## Context

v2.3.0 added card order to the dashboard's Usage page, saved as `usage_order` (settings v3). The widget columns and the tray tooltip kept following `providers`, which the app always re-sorted as Claude / Codex / Antigravity when a service was turned on or off. So the widget's order could never be changed, and it could differ from the Usage page the user had arranged. The maintainer wanted the widget to follow their own order.

## Decision

- Settings keep a single order: `providers`. `usage_order` is removed (settings v4). The v3 → v4 migration sorts `providers` by `usage_order`, with services it doesn't list after them in their old order, so the Usage page looks the same after updating; the widget may change to match it
- Turning a service on appends it at the end of `providers`; turning one off removes it and leaves the rest in place. Turning a service off and on again does not remember its old place
- Dragging a card on the Usage page, or moving it with its "⋯" menu, rewrites `providers`, so the widget columns and the tray tooltip lines change with it. "Restore default order" sorts the enabled services as Claude / Codex / Antigravity
- The on/off lists (widget and tray context menus, Settings → AI services to monitor) stay in the fixed Claude / Codex / Antigravity order

## Reasons

- One order means the widget and the Usage page never disagree, and the Usage page's drag-and-drop already gives a way to arrange it, so the widget needs no ordering UI of its own
- Appending a newly enabled service is what "the order I turned them on" means, and needs no extra state
- A fixed order in the on/off lists keeps each service in the same place there, so it is easy to find

## Alternatives

- Keep `usage_order` and make the widget follow it too: two settings that must stay in step, and `providers` would still be re-sorted
- An ordering control in the "AI services to monitor" list: a second way to do what dragging cards already does
- Remember a disabled service's place and put it back there: more state for little benefit (maintainer's choice)
