# wb research-ui entry

Read README.md and docs/CONTRACT.org before changes. JSON tokens and math-config
own their declared settings; CSS variables are generated from the tokens. Keep
application API/state/permissions separate from these reusable view components.
All source HTML, code, Org directives and Babel stay inert. Workspace links and
images use only application-injected, authorized callbacks; never direct file://
URLs or automatic external loads. Source editing delegates to a version-checked
application callback and grants no filesystem permission by itself. Do not introduce
dangerouslySetInnerHTML, remote math/font loaders, automatic dependency execution
or source/provider transmission. Preserve raw source versions, original TeX and
deterministic line/equation IDs; coordinate algorithm changes with backend validators.
Run meaningful parser/selection/math safety tests and the consuming browser checks.
Use the org-workspace contract for optional reader, dialog and print entry points.
Keep Jupyter, editor grants, storage, network and transfers in the host adapter.
Exercise the standalone example and the affected consuming applications.
No private source examples, Profiles, site content or datasets belong here.
Third-party libraries keep their own source/license/notice scopes. No publication.
