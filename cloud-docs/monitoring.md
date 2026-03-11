# GCP Monitoring Setup Guide

## Prerequisites

Before starting, ensure you have:

- A Google Cloud project with billing enabled
- A Compute Engine VM running your API
- Your API exposes a `/health` endpoint
- Python `logging` module configured with `logger.exception()` in your except blocks
- Your log file path (e.g., `/var/log/myapp/app.log`)
```bash
sudo mkdir -p /var/log/myapp
sudo chown <your-app-user> /var/log/myapp
```

---

## Part 1: Uptime Checks with Email Alerts

### Step 1: Create an Email Notification Channel

1. Go to **Google Cloud Console** → **Monitoring** → **Alerting**
2. Click **Edit Notification Channels** (top right)
3. Under **Email**, click **Add New**
4. Enter your email address and a display name (e.g., "Ops Team Email")
5. Click **Save**
6. You'll receive a verification email — click the link to confirm

### Step 2: Create the Uptime Check

1. Go to **Monitoring** → **Uptime Checks**
2. Click **Create Uptime Check**
3. Configure the following:

**Protocol & Target:**
- **Protocol:** HTTP (or HTTPS if your API uses TLS)
- **Resource Type:** Instance
- **Applies To:** Single
- **Instance:** Select your Compute Engine VM
- **Path:** `/health`
- **Check Frequency:** 5 minutes

**Regions:**
- Select at least 3 regions (e.g., USA, Europe, Asia Pacific)
- Or simply select **Global** to check from all regions

**Response Validation (optional but recommended):**
- **Response Code:** 200
- Optionally add content matching if your `/health` endpoint returns a specific body like `{"status": "ok"}`

**Alert & Notification:**
- Toggle **Create an alert** to ON
- **Name:** e.g., "API Health Check Alert"
- **Duration:** Set how long the check must fail before alerting (e.g., 1 minute)
- **Notification Channel:** Select the email channel you created in Step 1

4. Click **Test** to verify the check works
5. Click **Create**

### Step 3: Verify It Works

- Go to **Monitoring** → **Uptime Checks** to see your new check
- After a few minutes, you should see green checkmarks indicating success
- To test the alert: temporarily stop your API service on the VM. Within a few minutes you should receive an email notification

---

## Part 2: VM Health Monitoring + Python Log Monitoring

### Step 4: Install the Ops Agent on Your VM

SSH into your Compute Engine VM and run:

```bash
# Download and install the Ops Agent
curl -sSO https://dl.google.com/cloudagents/add-google-cloud-ops-agent-repo.sh
sudo bash add-google-cloud-ops-agent-repo.sh --also-install
```

Verify the agent is running:

```bash
sudo systemctl status google-cloud-ops-agent
```

You should see `active (running)` in the output.

Once installed, the Ops Agent **automatically** starts collecting VM-level metrics:
- CPU usage
- Memory (RAM) usage
- Disk usage and I/O
- Network traffic

These metrics will appear in Cloud Monitoring within a few minutes — no extra configuration needed for this part.

### Step 5: Configure the Ops Agent to Tail Your Python Logs

Create or edit the Ops Agent config file:

```bash
sudo nano /etc/google-cloud-ops-agent/config.yaml
```

Add the following configuration (replace the log path with your actual path):

```yaml
logging:
  receivers:
    myapp_logs:
      type: files
      include_paths:
        - /var/log/myapp/app.log
      record_log_name: myapp
  service:
    pipelines:
      myapp_pipeline:
        receivers:
          - myapp_logs
```

Restart the Ops Agent to apply changes:

```bash
sudo systemctl restart google-cloud-ops-agent
```

Verify logs are flowing:

```bash
sudo journalctl -u google-cloud-ops-agent -f
```

Look for messages indicating it is successfully tailing your log file.

### Step 6: Verify Logs in Cloud Logging

1. Go to **Cloud Console** → **Logging** → **Logs Explorer**
2. In the query box, enter:

```
resource.type="gce_instance"
log_id("myapp")
```

3. Click **Run Query**
4. You should see your Python application logs appearing

If your logs are not showing up, check:
- The file path in the config matches your actual log file
- The Ops Agent has read permissions on the log file
- The Ops Agent restarted successfully after config change

### Step 7: Enable Error Reporting

Cloud Error Reporting is automatically enabled when it detects stack traces in Cloud Logging. Since you're using `logger.exception()`, Python tracebacks will be forwarded by the Ops Agent.

To verify:

1. Trigger a test exception in your API
2. Go to **Cloud Console** → **Error Reporting**
3. You should see the error listed, grouped by exception type

If errors are not appearing, ensure your Python logging outputs full tracebacks. Test by adding a temporary endpoint:

```python
@app.route('/test-error')
def test_error():
    try:
        raise ValueError("Test exception for Error Reporting")
    except Exception:
        logger.exception("Test error occurred")
        return "Error logged", 500
```

### Step 8: Create Alert for High CPU Usage

1. Go to **Monitoring** → **Alerting** → **Create Policy**
2. Click **Add Condition**
3. Configure:
   - **Select a metric:** Search for `CPU utilization` → select **VM Instance → Cpu → CPU utilization**
   - **Filter:** (optional) filter to your specific VM instance
   - **Condition type:** Threshold
   - **Condition:** is above
   - **Threshold:** `0.85` (i.e., 85%)
   - **For:** 5 minutes (this means it must stay above 85% for 5 mins before alerting)
4. Click **Next**
5. **Notification Channel:** Select your email channel
6. **Name the policy:** e.g., "High CPU Alert"
7. Click **Create Policy**

### Step 9: Create Alert for High Memory (RAM) Usage

1. Go to **Monitoring** → **Alerting** → **Create Policy**
2. Click **Add Condition**
3. Configure:
   - **Select a metric:** Search for `memory utilization` → select **VM Instance → Memory → Memory utilization**
   - **Condition type:** Threshold
   - **Condition:** is above
   - **Threshold:** `85` (i.e., 85%)
   - **For:** 5 minutes
4. Click **Next**
5. **Notification Channel:** Select your email channel
6. **Name the policy:** e.g., "High Memory Alert"
7. Click **Create Policy**

> **Note:** The Memory utilization metric requires the Ops Agent to be installed (which you did in Step 4). The default Compute Engine metrics only include CPU — the Ops Agent adds memory, disk, and other system metrics.

### Step 10: Create Alert for Python Exceptions (Log-Based Alert)

1. Go to **Logging** → **Logs Explorer**
2. Enter this query to find error-level logs:

```
resource.type="gce_instance"
log_id("myapp")
severity>=ERROR
```

3. Click **Run Query** to verify it captures your error logs
4. Click **Create Alert** (above the results)
5. Configure:
   - **Alert name:** e.g., "API Exception Alert"
   - **Notification period:** How often to be notified (e.g., every 5 minutes)
   - **Incident autoclose duration:** e.g., 7 days
   - **Notification Channel:** Select your email channel
6. Click **Create Alert**

Now any time your Python app logs an exception (via `logger.exception()`), you'll receive an email.

---

## Summary

| What's Monitored         | How                            | Alerts Via |
|--------------------------|--------------------------------|------------|
| API reachability         | Uptime Check (every 5 min)     | Email      |
| CPU usage                | Ops Agent → Cloud Monitoring   | Email      |
| RAM usage                | Ops Agent → Cloud Monitoring   | Email      |
| Python exceptions        | Ops Agent → Cloud Logging → Error Reporting | Email |

---

## Useful Dashboards

After setup, check these pages regularly:

- **Monitoring → Uptime Checks** — see uptime history and latency
- **Monitoring → Dashboards → VM Instances** — CPU, memory, disk overview
- **Logging → Logs Explorer** — search and filter your app logs
- **Error Reporting** — grouped exceptions with frequency and stack traces
- **Monitoring → Alerting** — view all active alert policies and incidents