#[allow(dead_code)]
mod ui;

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
        ui::error(&format!("{e}"));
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

    let spinner = if ui::is_tty() {
        Some(ui::spinner("Fetching bug report…"))
    } else {
        None
    };

    let client = reqwest::Client::new();
    let resp = client
        .get(&url)
        .header("Authorization", format!("Bearer {}", token))
        .send()
        .await
        .context("Failed to connect to Flick API")?;

    if let Some(sp) = &spinner {
        sp.finish_and_clear();
    }

    let status = resp.status();
    match status {
        StatusCode::OK => {
            let body = resp.text().await.context("Failed to read response body")?;
            if ui::is_tty() {
                ui::print_bug_report(&body);
            } else {
                print!("{}", body);
            }
            Ok(())
        }
        StatusCode::UNAUTHORIZED => {
            ui::error_with_hint(
                "Authentication failed (401).",
                "Your token may be expired. Get a fresh one from the Flick web app and set FLICK_TOKEN.",
            );
            bail!("authentication failed")
        }
        StatusCode::NOT_FOUND => {
            ui::error_with_hint(
                "Issue group not found (404).",
                "Check your project_id and group_id — these are UUIDs from the Flick dashboard URL.",
            );
            bail!("issue group not found")
        }
        _ => {
            let body = resp.text().await.unwrap_or_default();
            bail!("API request failed with status {}: {}", status, body)
        }
    }
}
