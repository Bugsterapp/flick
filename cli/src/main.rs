use anyhow::{bail, Context, Result};
use clap::{Parser, Subcommand};
use reqwest::StatusCode;

/// Fetch Flick bug reports for coding agents.
#[derive(Parser)]
#[command(name = "flick-cli", version, about)]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand)]
enum Commands {
    /// Fetch a formatted bug report for an issue group
    GetIssue {
        /// Flick project UUID
        project_id: String,

        /// Issue group UUID (visible in the Flick dashboard URL as ?issue=<group_id>)
        group_id: String,

        /// Backend API base URL
        #[arg(long, env = "FLICK_API_URL", default_value = "http://localhost:8000")]
        api_url: String,

        /// Supabase auth token (get from browser session or Flick UI).
        /// Can also be set via FLICK_TOKEN env var.
        #[arg(long, env = "FLICK_TOKEN", hide_env_values = true)]
        token: Option<String>,
    },
}

fn main() {
    let cli = Cli::parse();

    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .expect("Failed to create tokio runtime");

    if let Err(e) = rt.block_on(run(cli)) {
        eprintln!("Error: {e}");
        std::process::exit(1);
    }
}

async fn run(cli: Cli) -> Result<()> {
    match cli.command {
        Commands::GetIssue {
            project_id,
            group_id,
            api_url,
            token,
        } => {
            let token = token.context(
                "Auth token required. Set FLICK_TOKEN env var or pass --token.\n\
                 You can get your token from the Flick web app (browser dev tools → Application → supabase auth token)."
            )?;

            get_bug_report(&api_url, &project_id, &group_id, &token).await
        }
    }
}

async fn get_bug_report(api_url: &str, project_id: &str, group_id: &str, token: &str) -> Result<()> {
    let url = format!(
        "{}/api/projects/{}/issue-groups/{}/bug-report",
        api_url.trim_end_matches('/'),
        project_id,
        group_id
    );

    let client = reqwest::Client::new();
    let resp = client
        .get(&url)
        .header("Authorization", format!("Bearer {}", token))
        .send()
        .await
        .context("Failed to connect to Flick API")?;

    let status = resp.status();
    match status {
        StatusCode::OK => {
            let body = resp.text().await.context("Failed to read response body")?;
            print!("{}", body);
            Ok(())
        }
        StatusCode::UNAUTHORIZED => {
            bail!(
                "Authentication failed (401). Your token may be expired.\n\
                 Get a fresh token from the Flick web app and set FLICK_TOKEN."
            )
        }
        StatusCode::NOT_FOUND => {
            bail!(
                "Issue group not found (404). Check your project_id and group_id.\n\
                 These are UUIDs from the Flick dashboard URL:\n\
                 https://app.flickai.co/dashboard/<project_id>/issues?issue=<group_id>"
            )
        }
        _ => {
            let body = resp.text().await.unwrap_or_default();
            bail!("API request failed with status {}: {}", status, body)
        }
    }
}
