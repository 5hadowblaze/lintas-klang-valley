# Static browser computation

Build the Pages payload from a checkout containing the prepared regional data. The command uses the Python standard library and bundled archives.

```sh
python3 scripts/build_pages_model.py --output dist/pages-model
```

A module web worker loads Pyodide 314.0.8 and unpacks the regional model into an in-memory filesystem. Its runtime files, codecs and model inputs are served from the site's own base path. A warm worker reuses Python's regional assignment caches. The static deployment needs HTTPS or localhost for the browser's checksum API. Each page session retains its own worker.

Use `callPagesModel(operation, payload)` from `src/pages_model_client.js`. An arbitrary regional run returns `{result,reference}`. Journeys and population exports accept the run's `effectiveScenario` so imported controls and future land use propagate to the output. Population returns an ArrayBuffer containing the ZIP. Import accepts `{kind,filename,file}`, an ArrayBuffer under `buffer`, or CSV `text`. Returned datasets carry `id`, `kind`, `metadata` and normalized `rows`. Retain the dataset locally and supply it in the next run's `datasets` array. CSV and Parquet imports use the local API's row, unit and provenance checks. Parquet uses the original file checksum when recording its source.

Matched prepared MATSim and R5 products keep their original evidence. Other edits run the regional assignment in the browser. A forecast supplied with a matching SILO housing result uses its native controls. Other forecasts identify the regional accessibility and housing approximation in `landUseSource`. The local Python and Java launch remains available for new native engine runs.

## Bundled inputs

`manifest.json` identifies every file in `regional.zip`, its SHA-256, the runtime files and the four source archive checksums. The ZIP contains the regional Python sources, zone controls, parameters, gateway assumptions, prepared network and active-mode paths, and matched engine products. Imported personal evidence stays in the browser. The developer build reads the four pinned archives from `sources/vendor/pages_model_*.tgz`. No CDN or package registry is needed at launch or build time.

The browser Parquet module combines hyparquet 1.34.1, hyparquet-compressors 1.1.3 and fzstd 0.1.1. Their MIT licences ship with the module. The CPython WebAssembly distribution ships the Pyodide MPL-2.0 licence. The original sources are preserved in the checksummed archives. To rebuild the Parquet module, unpack the three source archives under directories `hyparquet`, `codecs` and `fzstd`, stripping the leading `package/`. Put `pages_model_parquet_entry.mjs` next to those directories and run the project's esbuild binary with `--bundle --format=esm --minify --target=es2022 --outfile=pages_model_parquet.mjs`. [Pyodide](https://github.com/pyodide/pyodide/tree/314.0.8) · [hyparquet](https://github.com/hyparam/hyparquet) · [hyparquet-compressors](https://github.com/hyparam/hyparquet-compressors) · [fzstd](https://github.com/101arrowz/fzstd)
