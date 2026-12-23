# Building list (daily update)

A GitHub job reads the game's building data from your API once a day. It builds
a small list of buildings and publishes it as two files on the GitHub release
named "catalog". The app downloads those two files to learn new buildings. The
big game export is never stored on GitHub. The job also reads the API's picture
map (`/data/forgehx`) and stores each building's picture path in the list; the
app downloads a picture from the game's CDN only when it shows it. If the
picture map can't be read, the previous pictures are kept.

Use **Force** to rebuild both datasets when a publisher change requires it.

The list also keeps which buildings upgrade automatically with the player's age.
It comes from the same export, so it needs no extra API call.

On main the game data and statistics checks are independent. If neither source
changed, only the status and statistics manifest requests are needed.
A published list made before the upgrade flag existed is rebuilt once.

## One-time setup

1. In your API, create a new key that can only read. Use it only for this job.
2. In the repository on GitHub, go to Settings -> Secrets and variables -> Actions.
   Click "New repository secret". Name it `FOE_API_KEY` and paste the key as the value.

## Run it by hand

1. Go to the Actions tab of the repository.
2. Click "Building list" in the left column.
3. Click "Run workflow". Tick "force" if you want a rebuild even when nothing changed.

## Check that it worked

1. Open the repository's Releases page and find the release "Building list" (tag `catalog`).
2. Its assets `catalog.json.gz` and `catalog-manifest.json` should show a fresh date.
3. If the run turned red, open it in the Actions tab and read the failing step.
   A message "API update failed" means your API's own last update failed; nothing was published.

Keep the existing release on download or quota failures. All private API
downloads and checks complete before the first release upload. If GitHub
itself interrupts an upload, inspect the asset pair before retrying.

## Request budget and HTTP 429

Deploy the API version with quota headers first. The normal main workflow
reads the remaining quota from the manifest response, after both initial
requests. Forced runs still respect quota. The API key stays in Actions.

| Work on main | Private API calls for 32,154 records |
| --- | ---: |
| Both datasets unchanged | 2 |
| Geometry only | 5 |
| Statistics only | 35 |
| Both rebuilt | 38 |

The calculation uses the manifest row count and pages of up to 1,000 records.
Totals exclude retries. If there are too few slots, the job stops before the
large downloads. It checks again between requests because other clients can
consume quota. A server without quota headers can still return HTTP 429.

For HTTP 429 the job retries the same GET once if Retry-After specifies a
wait of at most 60 seconds. Longer or unknown waits and repeated throttling
stop the job and report the reason in the Actions summary. A newly available
slot may be insufficient for a full refresh.

On the API server, run `python3 auth.py stats --id 3 --need 38` with the
actual numeric key ID to estimate when a complete run fits. Then rerun
Building list. A key with a limit below the required batch size needs a
larger quota before a full refresh can succeed.

GitHub pauses scheduled workflows after 60 days without repository activity.
If updates stop, open Actions -> "Building list" -> "Enable workflow".
