# Expected observations for the synthetic table

| Preparation | Lag (ms) | Observed | Missing | Mean of observed responses |
|---|---:|---:|---:|---:|
| A | 1 | 2 | 0 | 0.75 |
| A | 4 | 1 | 1 | 0.40 |
| B | 1 | 2 | 0 | 0.65 |
| B | 4 | 2 | 0 | 0.40 |

**Observable.** A self correlation could follow a tagged particle. A collective correlation could follow density fluctuations of many particles. Each requires a definition of the measured field and its normalization. For example, record particle trajectories and compare a self intermediate scattering function with a coherent density correlation at the same wavevector and lags. The scalar column and its two lags do not distinguish these measurements. More lags, including late times, would test whether an early decay persists. Inferring an interaction mechanism would also require an independently discriminating measurement or intervention.

**Coordinates and identifiability.** For a one-dimensional separation with Euclidean distance, 2 µm is 2,000 nm. Writing the coordinate as a multiple of 0.5 µm gives 4. A unit difference in that dimensionless coordinate represents 0.5 µm in the physical metric. All three descriptions give the same physical separation. As a *hypothesis* about the observation, take two component correlations in [0,1] and let the instrument report their arithmetic mean. Both (0.8, 0.8) and (0.6, 1.0) give the first row's 0.8. Measuring one component independently would determine the other under that map. Unit conversion alone supplies no such observation.

**Sampling.** Average observed frames within each preparation and then weight the two preparations equally. This gives 0.70 at 1 ms and 0.40 at 4 ms. The latter is descriptive for the available frames. Using it for the complete-frame estimand assumes the missing A observation is adequately represented by its observed peer. If the missing value were 0 or 1, the complete-frame estimate at 4 ms would be 0.30 or 0.55 respectively, assuming the bounded response scale in this example. For a held-out comparison, put all A frames in training and all B frames in evaluation, or reverse the split. Using frames from A on both sides leaks preparation-specific information. At 1 ms the two group estimates span 0.65–0.75, with a descriptive standard error of 0.05 (sample standard deviation divided by √2). Two groups cannot support a stable estimate of performance on future preparations. At 4 ms, equal observed group means conceal the missing-frame uncertainty.

These are calculations and possible interpretations of the supplied fixture. A researcher chooses the operational definition and acceptance criteria for an actual experiment.
