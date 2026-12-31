# Design sources and licences

The four repositories were cloned and their skill files read. No code, tokens, copy or assets were copied from them, and none was installed into this project.

| Resource | Licence (read in repo) | What it changed here |
|---|---|---|
| [design-motion-principles](https://github.com/kylezantos/design-motion-principles) (Kyle Zantos) | MIT | Its CREATE workflow set the weighting (restraint first, polish second) and its audit and anti-checklists removed: pulsing status dots, fade-up entrances on every section, stagger on lists, springs with bounce on controls, bare `ease`. Exits are quicker and quieter than entrances. |
| [taste-skill](https://github.com/Leonxlnx/taste-skill) | MIT | "Start inside the task" for the dashboard, one dominant idea in the opening, live product evidence instead of decoration. Dropped: small caps labels over headings, one italic word in the headline, card trios. |
| [ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | MIT | Its search tool was run for this product. Accessibility and focus rules were applied; its navy and gold palette was not, because the brief fixes the palette. |
| [awesome-claude-design](https://github.com/VoltAgent/awesome-claude-design) | MIT | The section structure for a design brief. It holds one-line descriptions of other companies' systems; none was imitated. |
| "Design Andy Chrome" | n/a | Searched for; no resource by that name could be identified. Nothing was installed. |

**Direction.** The contract is the protagonist. Its words are always set in Newsreader; the interface is Instrument Sans; Instrument Serif is for titles; IBM Plex Mono is for machine output. One line, from a finding to the words it rests on, recurs from the landing page to the workspace. Colour means severity, state or selection and nothing else.

**Motion.** 110 to 170 ms for presses and hovers, 260 ms for panels, 300 ms for pages, 420 ms for the graph. Two things loop, both only while work is running: the progress bars. `prefers-reduced-motion` turns off movement and the automatic replay.

**Departures from the brief.** `#777873` is 4.1:1 on `#F7F6F2`, under the 4.5:1 minimum, so text uses `#6D6E69` and `#595A56`. No photographs are used: none could be licensed from the build environment, and the pages show real product output instead.

**Libraries.** React, Motion, React Flow, TanStack Query, Radix (all MIT); fonts Instrument Sans, Instrument Serif, Newsreader, IBM Plex Mono (SIL OFL 1.1), bundled locally.
