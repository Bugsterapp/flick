use std::io::{self, Write};
use std::time::Duration;

use console::Term;
use indicatif::{ProgressBar, ProgressStyle};
use owo_colors::OwoColorize;

/// Branded prefix for Flick CLI output.
const PREFIX: &str = "◆";

/// Print a branded log message to stderr.
pub fn log(msg: &str) {
    eprintln!("{} {}", PREFIX.dimmed(), msg);
}

/// Print a success message to stderr.
pub fn success(msg: &str) {
    eprintln!("{} {}", PREFIX.green(), msg.green());
}

/// Print a warning message to stderr.
pub fn warn(msg: &str) {
    eprintln!("{} {}", "!".yellow().bold(), msg.yellow());
}

/// Print an error message to stderr.
pub fn error(msg: &str) {
    eprintln!("{} {}", "✖".red().bold(), msg.red());
}

/// Print an error with a hint underneath.
pub fn error_with_hint(msg: &str, hint: &str) {
    error(msg);
    eprintln!("  {} {}", "hint:".dimmed(), hint.dimmed());
}

/// Create a spinner that appears after a short delay (300ms).
/// Returns a ProgressBar that must be finished when done.
pub fn spinner(msg: &str) -> ProgressBar {
    let pb = ProgressBar::new_spinner();
    pb.set_style(
        ProgressStyle::default_spinner()
            .tick_strings(&["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"])
            .template(&format!("{{spinner:.cyan}} {}", msg))
            .expect("invalid spinner template"),
    );
    pb.enable_steady_tick(Duration::from_millis(80));
    pb
}

/// Print the bug report body with section highlighting.
/// Sections starting with ## get colored, code blocks get dimmed.
pub fn print_bug_report(body: &str) {
    let stdout = io::stdout();
    let mut out = stdout.lock();

    let mut in_code_block = false;

    for line in body.lines() {
        if line.starts_with("```") {
            in_code_block = !in_code_block;
            let _ = writeln!(out, "{}", line.dimmed());
        } else if in_code_block {
            let _ = writeln!(out, "{}", line.dimmed());
        } else if line.starts_with("## ") {
            let _ = writeln!(out, "{}", line.cyan().bold());
        } else if line.starts_with("**Bug:**") || line.starts_with("**Severity:**") {
            // Highlight key metadata lines
            let _ = writeln!(out, "{}", line.bold());
        } else if line.starts_with("---") {
            let _ = writeln!(out, "{}", line.dimmed());
        } else if line.starts_with("Fix the following bug:") {
            let _ = writeln!(out, "{}", line.yellow().bold());
        } else {
            let _ = writeln!(out, "{}", line);
        }
    }
}

/// Check if output is a TTY (for deciding whether to use colors/spinners).
pub fn is_tty() -> bool {
    Term::stderr().is_term()
}
