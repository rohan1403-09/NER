# Trail Sense

Trail Sense is a real-time landslide and road-hazard awareness app. It uses
Supabase as its only persistent database, an email OTP after password sign-in,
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
     your SMTP provider.
   - `GEOCODER_USER_AGENT` — include a contact email for map search.

   Keep `.env` local and out of GitHub. Use GitHub Actions secrets for CI
   credentials.

3. Install dependencies, then import the supplied CSV reference data:

   ```powershell
   pip install -r requirements.txt
   python -m database.import_landslide_data
   ```

   The importer is safe to rerun. The map's History control groups records by
   state and uses an approximate state-reference point because the CSVs do not
   provide coordinates for individual incidents.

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
not an official road-closure feed. The History control displays state-level
records imported from the supplied CSVs; its markers are approximate references,
not incident coordinates or current alerts.

Registration stores the account in Supabase and saves only a bcrypt password
hash. Subsequent logins use the account email and a one-time verification code.
