# Publication presets

Use one of these JSON sidecars with `wb-publish plan --instructions`.
Keep a copy under a declared input root, alongside the document sources.

| Preset | Configuration |
|---|---|
| [Scientific lecture](scientific-lecture.json) | Reveal.js and editable PPTX for graduate students. Incremental Reveal slides and supplementary notes. |
| [Research presentation](research-presentation.json) | Reveal.js and editable PPTX for a seminar. The Reveal footer and provenance notes use the declared project labels and link. |
| [Research website](research-website.json) | Static HTML for research readers. |

The `application` field selects the document layout family. `execution`
and `deployment` record the preset's rendering boundaries. See the
[settings contract](../docs/USER_GUIDE.org) for fields and defaults.
The current WB Publication Support procedure owns when to select a preset.
Project direction: Gunwoo Park.
