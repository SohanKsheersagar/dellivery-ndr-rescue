# Reviewer host

Use a single Lightsail Ubuntu server in Mumbai with 2 GB RAM, 1 GB swap and
one voice container. Keep SQLite on the server across container replacements.
Only synthetic shipments belong here. No telephone provider is configured.

- Build the Dockerfile's voice target using the model directories in the main README.
- Keep the runtime environment in a root-only file outside the build context.
  Set a random OPS_PASSWORD, EVAL_HOOKS=1, the Mumbai Bedrock token,
  AWS_REGION=ap-south-1, TMS_POLL=0 and the dedicated synthetic TMS_API_KEY.
  Start review cases via the assessment hook with that same tenant key.
  Other tenants must repeat the start request after a restart.
- Bind port 8080 to loopback only. Mount /srv/accio owned by 65534 with mode
  0700 at /data. Run with restart policy unless-stopped and a 1650 MiB memory
  limit plus 800 MiB swap allowance. Preserve /data when rolling back.
  The 110-attempt limit is per database. Never run two workers or reset the ledger.
- Restrict SSH to the administrator's address. Allow HTTP for ACME validation
  and HTTPS for the app. Obtain a short-lived IP certificate with Certbot
  webroot /var/www/html. Substitute the server IPv4 address for REVIEW_IP
  in reviewer.nginx. Validate with nginx -t before reloading.
- Run certbot renew every eight hours with a deploy hook to reload nginx.
  Test with certbot renew --dry-run --run-deploy-hooks. Stopping and starting
  the instance may change the IP and require a new certificate and link.
- Check /api/metrics returns 401 without credentials. Log in as desk to check
  usage. Resume an idle chat before choosing Simulate voice call. Browser
  audio stays on the host for processing. Only send reviewed synthetic text.
- The one-time EventBridge schedule accio-review-expiry targets DeleteInstance
  at midnight Asia/Kolkata on February 1, 2027. The instance and SQLite data
  will be deleted. Check the Lightsail inventory after expiry. If deletion
  failed, delete only accio-review after checking its identity. Stopping it
  does not end billing. The IAM role and imported SSH public key can then
  be removed. The project-wide USD 20 budget email is an alert only.
