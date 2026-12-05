# NER
landslide monitoring system for NER

## Email OTP on Vercel

Configure these Vercel environment variables and redeploy:

- `EMAIL_MODE=brevo_api`
- `BREVO_API_KEY` with a Brevo API key
- `EMAIL_FROM` with a sender verified in Brevo

The Brevo HTTPS API is used instead of SMTP for serverless deployments. Other
hosts that allow outbound SMTP can use `EMAIL_MODE=smtp` with the SMTP settings
in `env.example`.

## Location search and map

Location search is worldwide. The map shows a 10 km estimated landslide-risk
zone, recent hazard alerts, and community reports within 25 km of the selected
location. A report's entered place is geocoded and marked immediately as
unverified; administrators can verify or reject it, and rejected reports are
removed from the map. Reports and alert zones refresh every 30 seconds as a
fallback. Nearby hospitals and fire stations come from OpenStreetMap and
refresh every 15 minutes. Road reports come from this app's community
submissions; this is not an authoritative live road-closure feed.
