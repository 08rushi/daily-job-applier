# Cloud Job Watcher (Runs Daily Even When Laptop Is Off)

Automated daily job discovery, ≥50% skill matching, salary filtering (≥12 LPA), Pune/Remote prioritization, deduplication, and Email/Telegram digest delivery via **GitHub Actions**.

## Important Note on Portal Auto-Applying
This workflow runs on GitHub's cloud servers at **9:00 AM IST daily (`30 3 * * *` UTC)** even when your laptop and Antigravity are turned off. It automatically **fetches, filters, scores, deduplicates, and sends you ready-to-apply links** from public job feeds and company ATS boards (Greenhouse, Lever, Ashby, plus optional Adzuna India). It does **not** bypass logins, 2FA, or CAPTCHAs on LinkedIn/Naukri.

## 3-Minute Cloud Setup (Free on GitHub)

1. **Create a private GitHub repository** (e.g., `daily-job-watcher`).
2. **Push this folder** to that private repository:
   ```bash
   git init
   git add .
   git commit -m "Initial cloud job watcher"
   git branch -M main
   git remote add origin https://github.com/<your-username>/daily-job-watcher.git
   git push -u origin main
   ```
3. **Add notification secrets** in GitHub → **Settings → Secrets and variables → Actions → New repository secret**:
   - **Option A — Gmail / Email Digest:**
     - `SMTP_HOST`: `smtp.gmail.com`
     - `SMTP_PORT`: `587`
     - `SMTP_USER`: `rushibarawkar98@gmail.com`
     - `SMTP_PASS`: Your Gmail 16-character **App Password**
     - `NOTIFY_EMAIL`: `rushibarawkar98@gmail.com`
   - **Option B — Telegram Bot Digest:**
     - `TELEGRAM_BOT_TOKEN`: Token from `@BotFather`
     - `TELEGRAM_CHAT_ID`: Your numeric Telegram chat ID
   - **Optional — Adzuna India (adds broader Indian job-board coverage in Pune/Remote):**
     - `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` (free developer tier at developer.adzuna.com)
4. **Test immediately:** Open the **Actions** tab → **Daily Cloud Job Digest** → **Run workflow**.

## Customizing Sources
Edit `sources.json` to add or remove Greenhouse, Lever, or Ashby company slugs for any companies you want to monitor daily.
