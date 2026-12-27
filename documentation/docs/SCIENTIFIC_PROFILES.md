# Documenting scientific profiles

Pair the reported quantities with a read-only viewer, an input contract and a known example. The scientific template owns the reusable viewer. Each case keeps its source revision, axes, units, stored fields and evidence with its results. Applications can use the same viewer in their own interface.

## mBLA hollow-fibre profiles

Read the [validation scope](../../wb-mbla/modern-lv2/docs/VALIDATION.org) and the [reference data description](../../wb-mbla/modern-lv2/docs/PROFILE_EXPLORER.md) before interpreting the stored comparison. The eight eligible cases compare all 200 stored axial stations over `0 ≤ z/L ≤ 1` and 400 separately stored radial concentration samples at the outlet, `z/L = 1`.

Open the [profile explorer](../../wb-mbla/modern-lv2/tools/profile-explorer.html) to inspect the embedded `CUSTOM_DATA.json` inside the HTML. It starts at the reference's recorded initial case, CASE2 at nominal 1.15 kPa and `b = 1`. Select a case, quantity and stored sample. The coordinates come from the data. `z/L` is the axial position, `y/R` is the distance inward from the membrane wall and `r/R = 1 - y/R` is the radius from the axis. The radial probe also gives `y/δ_CP` using the fixed reference length derived from the matched input. The axial and outlet charts stay visible together. Case labels identify the nominal TMP and the `b = 1` convention for CASE2. Cases with more than half the membrane covered by cake have mean permeate velocity and cake coverage only. The numerical comparison includes the inlet. The model's physical interpretation omits finite inlet development.

Choose **Site hollow-fibre reference** to review the graded cutaway and both profile directions for concentration and one velocity component. This second view uses the saved site suspension at nominal TMP 5 kPa and its own fixed CP scale. The validation view compares the recorded wall and outlet sections. Its cutaway colours only those strips.

Use the saved CASE1 and CASE2 rows to verify stored values, plot axes, units and residual precision. The [input guide](../../wb-mbla/modern-lv2/docs/PROFILE_EXPLORER.md) describes the accepted data and coordinate conventions.

## BD–MC example routes

The [equilibrium EOS guide](../../wb-bd-mc/docs/EQUILIBRIUM_EOS.org) explains the offline pressure and near-contact comparison. The [diffusion guide](../../wb-bd-mc/docs/DIFFUSION.org) distinguishes self and collective observables, their scales and the required finite-size checks. Put future reusable readers and sample inputs alongside the corresponding scientific template. Report the actual estimator, parameter range and run evidence with each derived comparison.

For downloadable figures use the owning plot preset. In wb comparisons use the named personal monochrome style for the reference and red for the candidate when appropriate. Render symbols and subscripts through the plot math engine, and check the same assets in the report and slides.

Project Director: Gunwoo Park.
