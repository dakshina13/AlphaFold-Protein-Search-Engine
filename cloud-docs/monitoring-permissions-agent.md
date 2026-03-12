# Permissions for google cloud agent
That journalctl output means the Ops Agent is running, but the **VM’s service account doesn’t have permission to write metrics and logs** to Google Cloud:

- `MonApiPermissionErr`: missing `roles/monitoring.metricWriter`
- `LogApiPermissionErr`: missing `roles/logging.logWriter`

Until those IAM roles are granted to the **service account attached to the VM**, the agent cannot push telemetry to Cloud Monitoring/Logging.

## 1) Identify which service account your VM is using
Run on the VM:

```bash
curl -H "Metadata-Flavor: Google" \
  "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/email"
```

This prints something like:
- `PROJECT_NUMBER-compute@developer.gserviceaccount.com` (default compute SA), or
- a custom service account email.

## 2) Grant the required roles to that service account
Do this in **IAM & Admin → IAM** in the Cloud Console (or via `gcloud` if you prefer):

Assign these roles to the VM’s service account:
- **Logs Writer** (`roles/logging.logWriter`)
- **Monitoring Metric Writer** (`roles/monitoring.metricWriter`)

(Optional but commonly used with Ops Agent)
- **Monitoring Viewer** (`roles/monitoring.viewer`) — lets the agent read some metadata/checks; not always required, but helpful.

### gcloud way (replace placeholders)
```bash
PROJECT_ID="$(gcloud config get-value project)"
SA_EMAIL="YOUR_VM_SERVICE_ACCOUNT_EMAIL"

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:$SA_EMAIL" \
  --role="roles/logging.logWriter"

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:$SA_EMAIL" \
  --role="roles/monitoring.metricWriter"
```

## 3) Restart the agent and confirm the permission errors are gone
```bash
sudo systemctl restart google-cloud-ops-agent
sudo journalctl -u google-cloud-ops-agent -n 100 --no-pager
```

You should no longer see `LogApiPermissionErr` / `MonApiPermissionErr`.

## 4) Confirm logs are arriving
Append a test line and then search in Logs Explorer:

```bash
echo "OPS_AGENT_TEST $(date -Is) permissions-fixed" | sudo tee -a /var/log/myapp/server.log
```

In **Logs Explorer** query:
```
resource.type="gce_instance"
"OPS_AGENT_TEST"
```

If you paste the service account email from step (1) and tell me whether you’re using the default Compute Engine service account or a custom one, I can tell you exactly where in the Console to edit it (and what to watch out for if the VM is running with limited “access scopes”).
