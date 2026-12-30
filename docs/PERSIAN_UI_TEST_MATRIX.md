# Persian and Mixed-Direction UI Test Matrix

Use Chrome or Edge with the React application running. Test once on desktop and once at a mobile
viewport. These checks are manual because the project currently has no browser automation setup.

| Area | Input or content | Expected result |
| --- | --- | --- |
| Empty input | Empty textarea | LTR placeholder is left-aligned. |
| Persian input | `ترافیک روزانه اصفهان را به PB نمایش بده` | Direction becomes RTL; text is right-aligned; `PB` keeps its character order. |
| Mixed input | `سهم ترافیک 5G اصفهان در تاریخ 2026-06-08` | Persian flow is RTL; `5G` and the date remain readable and unreversed. |
| English input | `Daily traffic of Esfahan in PB` | Direction remains LTR and text is left-aligned. |
| Direction switch | Enter Persian text, select all, replace it with English | Alignment switches to LTR without losing focus or selection. |
| Caret | Move with Left/Right and Ctrl+Left/Ctrl+Right through Persian plus `PB` | Browser-native visual movement works and the technical token is traversable. |
| Selection | Drag across Persian, `4G`, and a date; use Shift+Arrow | Selection follows the visible text and copy/paste preserves content. |
| Enter | Press Enter with Persian input | Analysis submits once; no newline is inserted. |
| Shift+Enter | Press Shift+Enter with Persian input | A newline is inserted and no request is submitted. |
| Markdown | Render a Persian report containing `PB`, `Mbps`, `%`, and `2026-06-08` | Paragraphs are RTL while technical tokens and dates remain readable. |
| Markdown table | Render Persian headers/cells mixed with English units and numbers | Each cell resolves its own direction and columns retain their intended order. |
| SQL | Open technical details for a Persian answer | SQL is LTR, left-aligned, and identifiers/operators retain their order. |
| Evidence table | Inspect Persian values under English column names | Column names stay LTR; each value resolves RTL or LTR from its own content. |
| History | Reopen a Persian briefing | The question remains readable and reopening does not alter its content. |

Record browser/version, viewport, and any failing row when performing this matrix.
