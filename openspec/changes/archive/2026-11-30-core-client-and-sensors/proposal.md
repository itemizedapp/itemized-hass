# Proposal

## Why

Home Assistant users need a supported way to monitor an itemized server's pantry and expiration state without manually querying its API. This first change establishes the installable integration, authenticated server connection, and core summary sensors needed by the later calendar, todo, and Assist changes.

## What Changes

- Scaffold a HACS-compatible custom integration under `custom_components/itemized/`, including repository metadata, installation documentation, licensing, Python tooling, and GitHub Actions for linting, tests, hassfest, and HACS validation.
- Add an asynchronous itemized API client using Home Assistant's shared `aiohttp` session, normalized server URLs, typed error handling, API version/capability checks, and read methods for integrations, summary, categories, and locations.
- Add config, options, and reauthentication flows for server URL, personal API token, SSL verification, polling interval, and future default category/location selections; prevent duplicate servers and reload entries after options updates.
- Add a typed config-entry runtime and polling coordinator that retrieves summary data, preserves integration metadata, and surfaces authentication and update failures through Home Assistant's standard mechanisms.
- Represent the itemized server as one device and expose due-soon, overdue, shopping-list, and in-stock-item count sensors, including lightweight product attributes where supplied by the summary API.
- Add automated tests for the client, all flows, coordinator behavior, sensor states and attributes, authentication failure, and clean entry unload.
- Keep calendar entities, todo entities, shopping-list mutations, item/product resolution, and custom Assist actions out of this change; the client and configuration only provide extension points for those later changes.

## Capabilities

### New Capabilities

- `server-connection`: Configures and maintains an authenticated, compatible connection to one itemized server, including options and reauthentication behavior.
- `summary-monitoring`: Polls itemized summary data and exposes consistent server device metadata and pantry summary sensors in Home Assistant.

### Modified Capabilities

None.

## Impact

- Creates the initial integration package, API client, config entry lifecycle, coordinator, sensor platform, localization resources, and typed runtime data.
- Consumes itemized API v1 endpoints `GET /api/integrations`, `GET /api/summary`, `GET /api/categories`, and `GET /api/locations`; no backend changes are required.
- Adds no external runtime Python dependencies beyond Home Assistant's bundled libraries. Development tooling adds Ruff, pytest, async test support, and Home Assistant custom-component test support.
- Adds repository-level HACS metadata, documentation, licensing, and CI validation. Later changes can extend the same client, runtime, and stored defaults without changing the Change #1 sensor contract.
