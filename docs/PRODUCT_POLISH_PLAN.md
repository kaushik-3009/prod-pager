# Product polish plan

Audit of https://prod-pager.vercel.app, 2026-11-14. Captured the live landing and workspace at 390, 768 and 1440 px, plus the product documentation and workspace interaction states, in `runtime/polish-screenshots/` (local, ignored). No horizontal page overflow was detected at those widths.

## Priorities

1. **Give the landing page a product story.** The current hero has an inert, mostly empty incident card and jumps directly into a full working interface. On mobile the card disappears entirely. Replace it with a compact, interactive evidence preview; explain the workflow and practical uses before inviting people into a dedicated workspace.
2. **Make the workspace feel like a destination.** The embedded workspace is squeezed into a marketing section, particularly on mobile, where the incident list becomes a horizontally clipped strip and the timeline is very faint. Give it a focused page, readable evidence states, clear navigation and a direct path back to the product site. Preserve the real replay, citations, tabs and exports.
3. **Make getting started actionable.** The current “portfolio ZIP” is buried at the bottom and does not explain the platform choice. Surface a Download Pager action with platform-specific packages and a clear workspace entry point.
4. **Remove repeated caveats from the primary experience.** Recorded/demo/read-only labels recur in the hero, workspace introduction, app chrome and individual case. Keep a concise replay state where it communicates how the interface works; retain detailed research and limitations in documentation.
5. **Unify visual and interaction details.** The documentation uses a different logo mark, while tiny low-contrast labels, oversized empty card space, inconsistent button treatments and dense mobile controls weaken the experience. Align the brand, improve contrast and responsive spacing, and make selected, hover and focus states legible.
6. **Verify the entire journey.** Rebuild locally, inspect screenshots at the same three widths, and exercise incident selection, search/filter, replay, evidence inspection, report/decision tabs, exports, documentation navigation and download links. Check console errors, overflow and keyboard focus.

The marketing copy must describe the available saved investigations accurately, with no unsupported adoption, model performance, live connection or action-approval claims.

## Implementation and verification

- [x] Replaced the empty hero card with an interactive signal/change/finding preview, visible on mobile. Compare `live-1440.png` and `after-landing-1440.png`, or `live-390.png` and `after-landing-390.png`.
- [x] Moved the full investigation into a dedicated workspace; made the mobile incident list vertically scrollable and raised timeline contrast. Compare `live-workspace-390.png` and `after-workspace-390.png`.
- [x] Added a platform download selector and portable workspace entry; linked the landing to product documentation.
- [x] Simplified workspace copy and moved detailed decision output into an expandable view; retained real incident findings, meaningful unknowns and replay state.
- [x] Aligned the landing, workspace and documentation marks, and added visible keyboard focus styles.
- [x] Local browser checks at 390, 768 and 1440 px covered preview controls, download menu, replay, evidence inspection and report/decision tabs; no page errors or horizontal overflow. Search, filters, selection and Markdown export were also exercised. Live docs were captured at all three widths.
- [x] Repeated the journey against the built site: all five download URLs returned 200; all seven incidents, three views, JSON exports, search and filters passed. Captured `final-landing-*`, `final-workspace-*` and `final-doc-*`; checked five docs at all three widths. The offline file opening check is handled separately by the package integration.
- [x] Improved the final use-case copy and download menu Escape/outside-click behavior; see `final-landing-390.png` before and `after-final-copy-390.png` after. Mobile keyboard and focus behavior passed.
- [x] Replaced the raw architecture code block with the rendered SVG diagram and integrated the final copy/menu changes.
- [x] Fixed the shared download anchor and preserved the older workspace URL entry point.
