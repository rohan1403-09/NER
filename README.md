# Trail Sense

Trail Sense is a real-time landslide and road-hazard awareness app. It uses
Supabase as its only persistent database, an email OTP on sign-up and after
password sign-in,
and interactive GIS layers for alerts, reports, risk zones, hospitals, and fire
stations. Signed-in non-admin users can view active alerts and verified reports
on the map; alert publishing and report review remain admin-only.

## First-time setup

1. Set up the GitHub Actions deployment before pushing to `main`:

   - Add the repository variable `SUPABASE_PROJECT_ID` with the project ref
     from your Supabase project URL.
   - Add repository secrets `SUPABASE_ACCESS_TOKEN` and
     `SUPABASE_DB_PASSWORD`.
   - The workflow applies `supabase/migrations/` to the linked project when
     migration files change on `main`. The initial migration creates the
     tables and row-level security policies for an empty database.

   For manual setup instead, run `database/schema.sql` in the Supabase SQL
   Editor. Do not manually apply the schema and then run the initial migration.

2. Copy `env.example` to `.env` and fill in every value below:

   - `JWT_SECRET` — at least 32 random characters.
   - `ADMIN_API_KEY` — protects alert publishing and report review routes.
   - `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` — backend only; never add
     the service-role key to browser JavaScript.
   - `EMAIL_MODE=smtp`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USERNAME`,
     `EMAIL_PASSWORD`, and `EMAIL_FROM` — `EMAIL_FROM` must be verified by
     your SMTP provider. A real email provider is required when Supabase
     returns an immediate sign-up session so the app can send its own OTP.
   - `GEOCODER_USER_AGENT` — include a contact email for map search.

   Keep `.env` local and out of GitHub. Use GitHub Actions secrets for CI
   credentials.

3. Install dependencies. Import CSV reference data into Supabase only if another
   integration needs those rows:

   ```powershell
   pip install -r requirements.txt
   python -m database.import_landslide_data
   ```

   The importer is safe to rerun. The map's History control reads the supplied
   CSV files directly and does not depend on this import.

4. Start the app:

   ```powershell
   python -m uvicorn main:app --host 127.0.0.1 --port 4000 --reload
   ```

5. Open `http://127.0.0.1:4000`.

## Optional integrations

- Weather and terrain endpoints use keyless Open-Meteo/NASA services.
- Twilio or MSG91 enables SMS for high-risk alerts.
- IMD configuration enables the optional city-weather provider.

## Map behaviour

The map shows a weather-modelled 10 km risk area, nearby active alerts,
community reports, and nearby hospitals/fire stations. Reports are marked as
unverified until an administrator verifies them. Community road reports are
not an official road-closure feed. The History control groups event and regional
rows from CSVs 1, 5, 6, and 7 into approximate state-reference markers; these
are not exact incident coordinates, road paths, or current closures. Other CSVs
contain predictor definitions, soil thresholds, temperature guidance, and warning
signs rather than located incidents, so they are not plotted as event markers.
Cross-state corridor rows without a single mapped state are left unplotted
rather than assigned to an arbitrary marker.
The live heuristic risk score is displayed on a 0–50 scale, with the original
severity tiers retained (blue low, yellow moderate, red high/critical).

Registration stores the account in Supabase and saves only a bcrypt password
hash. Subsequent logins use the account email and a one-time verification code.
