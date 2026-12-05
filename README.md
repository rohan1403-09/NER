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
zone and verified road-blockage reports within 25 km of the selected location.
Road reports come from this app's verified community submissions; this is not
an authoritative live road-closure feed.
