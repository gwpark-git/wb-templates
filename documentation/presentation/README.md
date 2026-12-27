# Documentation presentation layout

A reusable Quarto design layer for a paired **Reveal.js + editable PowerPoint** publication. Reveal keeps a vertical **On this page** outline visible at the upper right, marks the current section and displays the slide position. PPTX uses native text section labels and page numbers. The footer is `wb Docs`.

Use the existing scientific-publishing template to `create_plan` and `generate` first. Preserve that managed package. Copy it to a separate editing directory, review the generated configuration, then call `layout.prepare_layout(project, sections=..., deck_title=..., quarto=...)`. A section has `label`, `target` and `slide_ids` from the publication plan. Run the selected existing Quarto explicitly for each required format with `--no-execute`. Call `postprocess_pptx` with the title-and-content section labels. No new compiler or model service is supplied.

This layer copies generic SCSS, writes the bounded outline initializer and creates a fresh PPTX reference from the selected Pandoc's default resource. Native PPTX styling retains text, tables, figures, speaker notes and OfficeMath. Simple run-only OfficeMath receives an editable text fallback for readers that ignore the Office extension. Complex equations require a separately reviewed fallback; they are refused rather than silently flattened. PowerPoint/LibreOffice behavior must be inspected independently of browser output.

The template contains no private source deck, screenshot, dataset or developer path. Content, source receipts, actual rendering and privacy review belong to the receiving publication. Its layout is scoped for compact ten-content-slide documentation decks; arbitrary long scientific slides need their own review.

Python 3.11+ and the separately selected Quarto/Pandoc are required. The helper uses the Python standard library. Copy this directory with LICENSE and NOTICE. Generated products belong outside maintained source. Local preparation does not publish, install a service, grant source access or execute document code.

Project direction: Gunwoo Park. [License](LICENSE) / [Provenance and terms](NOTICE.org)
