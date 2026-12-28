import { defineRailway, project, service } from "railway/iac";

// Railway Infrastructure as Code for the Tippet web service.
// Preview: railway config plan · Apply: railway config apply
// Requires Railway CLI 5.63+ and `npm install` in the repo root.
export default defineRailway(() => {
  const web = service("Tippet", {
    build: "python manage.py collectstatic --noinput",
    preDeploy: "python manage.py migrate --noinput",
    start: "gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --threads 4",
    healthcheck: "/health/",
    healthcheckTimeout: 30,
  });

  return project("Tippet", {
    resources: [web],
    // Secrets and DATABASE_URL stay in the Railway dashboard / Doppler.
    variables: { managed: false },
  });
});