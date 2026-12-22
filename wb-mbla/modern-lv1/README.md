# mBLA C++ — Level 1 Modernization

[AI-generated text](#diagram-credit) · Project direction by **Gunwoo Park**

A C++17 template for Gunwoo Park's cross-flow ultrafiltration solver, preserving
its hollow-fibre concentration-polarization and cake-resistance calculations.
This standalone edition includes the C++ source, CMake and Make build entry
points, local CLI installation, unit comparisons and frozen regression cases.
The inherited Level 1 implementation provides owned matrix storage and
validated configuration and tables.
See [license scope](LICENSE), [notices](NOTICE) and
[third-party evidence](THIRD_PARTY_NOTICES.org).

The pressure equation uses a second-order FDM. With prescribed inlet
pressure, the solver reconstructs inlet axial velocity with a second-order
forward difference by default. Frozen original-source outputs use
`inlet_velocity_order=1` to select the historical first-order reconstruction. The quickstart input uses the verified 49 × 240
grid at nominal TMP 5 kPa. [Validation and legacy replay](docs/VALIDATION.org)

From this folder, build, test and install into a new directory. The standard
workflow uses a C++17 compiler, CMake 3.16+, GSL 2+, Python 3 and GNU Make.

```sh
work_dir="$(mktemp -d "${TMPDIR:-/tmp}/mbla-lv1.XXXXXX")"
make test install BUILD_DIR="$work_dir/build" PREFIX="$work_dir/install"
mkdir "$work_dir/run"
cp examples/pressure-inlet.inp "$work_dir/run/case.inp"
(cd "$work_dir/run" && "$work_dir/install/bin/mbla" case.inp)
```

`make install` installs the CLI and notices, defaulting to `BUILD_DIR/install`.
Use `make test` to run the standard checks before installation. For a CLI-only
build, CMake can be used directly with `-DBUILD_TESTING=OFF`. That route needs
the C++ compiler, CMake and GSL.

```sh
cmake -S . -B "$work_dir/cli-build" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
cmake --build "$work_dir/cli-build" --parallel 2
cmake --install "$work_dir/cli-build" --prefix "$work_dir/cli-install"
```

## What the tests compare

- `mbla_units` checks matrix ownership and bounds, and compares LU, osmotic
  pressure, dilute transport, cake resistance and pressure boundary solutions
  against specified values or independent formulas.
- `mbla_regression` uses historical first-order inlet axial velocity reconstruction to compare the
solver's ten-column outputs for non-cake,
  mild-cake and demanding-cake cases with frozen original-source fixtures
  under the declared common floating-point policy. The documented output
  precision determines the regression allowance.
- `mbla_input_contract` and `mbla_output_contract` check the CLI's input and
  output behavior, including errors and sidecars.

The [pre-correction package check receipt](provenance/PACKAGE_CHECKS.json) records the tested
toolchain, benchmark outcomes and checks through the installed executable.

## Explore saved profiles interactively

Open [the profile explorer](tools/profile-explorer.html) in a local browser.
It starts with synthetic data. Use **Open profile data** to load selected
precomputed profiles, then choose grids and an axial node to compare the
radial curves. [Data format and use](docs/PROFILE_EXPLORER.md)

## Inspect a result

`fout=result.dat` is resolved against the run directory and overwritten. A
completed run prints `MBLA_STATUS=converged`; this names the inherited stopping
criterion. Inspect conservation before interpreting its predictions. Run
`tools/inspect_output.py` from the copied template with the resulting table:

```sh
python3 tools/inspect_output.py "$work_dir/run/result.dat" \
  --radius 0.0005 --permeability 6.7e-10 --csv "$work_dir/run/result.csv"
```

The examples distinguish a non-cake case, a mild cake case, and a demanding
cake regression. The latter exposes substantial particle-flux error; the mild
case also lacks a successful refined-grid confirmation. These are useful
engineering and numerical diagnostics, **not grid-converged cake validation**.
The inherited output has mixed normalization in its cake column; read the
[scientific/I/O guide](docs/SCIENTIFIC_GUIDE.org) before using it.

[Fixed-point method](docs/FIXED_POINT_METHOD.org) explains the history-dependent
cake safety rule and the researcher-stated limit for non-monotonic wall profiles.
[Validation](docs/VALIDATION.org) describes the inlet axial velocity checks
and the historical first-order velocity reconstruction used by the frozen fixtures. The 1 kPa
comparison uses a separate semi-analytic Python solver for non-cake
conditions. The Level 2 Python/Numba implementation covers the inner
cake search.

## How do I check a baseline replay?

Use the declared build and frozen case. Use inlet_velocity_order set to 1 for historical replay and check the saved observables. Compare the output under the declared tolerances.

<!-- wb:diagram mbla-cpp-modern-lv1 -->
```mermaid
flowchart TD
    accTitle: How do I check a baseline replay?
    n_input["Frozen Level 1 case"]
    n_same{"Matching solver and inlet convention?"}
    n_no["Identify the right case first"]
    n_run["Replay in a fresh directory"]
    n_compare["Compare with the frozen reference"]
    n_done["Report deviations and tolerances"]
    n_input --> n_same
    n_same -->|No| n_no
    n_same -->|Yes| n_run
    n_run --> n_compare
    n_compare --> n_done
```
<!-- /wb:diagram -->

Keep the comparison fixtures unchanged. Later numerical corrections require a separate comparison against their own stated reference.

[Mermaid source](diagrams/mbla-cpp-modern-lv1.mmd)

## Diagram credit

OpenAI Codex (GPT-6) assisted with the English decision guide and drawing on 22 December 2026. Preserve the component license and the notices for any tools you redistribute. GitHub selects its Mermaid renderer.
