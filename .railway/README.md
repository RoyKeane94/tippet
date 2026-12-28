# Railway Infrastructure as Code

This file describes the **Tippet** web service for the linked Railway environment.

1. Install dependencies: `npm install` (repo root)
2. Link the project: `railway login` then `railway link`
3. Preview changes: `railway config plan`
4. Apply after review: `railway config apply`

Railway does not read this file during deploys. `railway config apply` writes these settings to the service. Add PostgreSQL and environment variables in the Railway dashboard (see the main README).