# Tests

See [TEST_PLAN.md](../TEST_PLAN.md) for the testing strategy. Run with `make check`.

## Intentionally not tested

- Real PixInsight execution: needs a licensed PixInsight install. `subprocess.run` is mocked.
- The progress polling loop in `monitor_pixinsight_progress_two_phase`: timing-dependent, covered only by its stop and completion paths.
- Real FITS/XISF header writing: `ap_common` functions are mocked.
