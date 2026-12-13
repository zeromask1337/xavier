//! Only preflight and settlement take the ledger writer lock. During the HTTP
//! request a shared OS lock keeps this process's estimate visible to peers.
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

use chrono::Utc;
use fs4::{FileExt, TryLockError};

use crate::cost::{format_usd, round_usd};
use crate::dates::format_duration_seconds;
use crate::errors::{AppError, ErrorCode, Result};
use crate::ledger::{self, BudgetCheck, LedgerEntry, Writer};
use crate::storage;

pub(crate) struct Reservation {
    path: PathBuf,
    _lease: File,
    ledger_len: u64,
    check: BudgetCheck,
}

impl Drop for Reservation {
    fn drop(&mut self) {
        // After a crash or a failed unlink the next preflight reclaims the
        // unlocked file. Its contents alone never count as a reservation.
        let _ = fs::remove_file(&self.path);
    }
}

impl Reservation {
    pub(crate) fn reserve(ledger: &Path, window: u64, budget: f64, estimate: f64) -> Result<Self> {
        let io_error = |error| ledger_error(ledger, error);
        // Also verify that appending is possible before sending the request.
        let writer = Writer::open(ledger).map_err(io_error)?;
        let ledger_len = writer.len().map_err(io_error)?;
        let directory = ledger.with_extension("reservations");
        fs::create_dir_all(&directory).map_err(io_error)?;
        let pending = active_estimates(&directory).map_err(io_error)?;
        let since = ledger::window_start(Utc::now(), window);
        let spent = ledger::spend_from_file(ledger, since).map_err(io_error)?;
        let check = BudgetCheck::from_spend(spent, window, budget, estimate);
        if check.unknown_cost_runs > 0 {
            return Err(AppError::budget(
                format!(
                    "Cannot verify budget: {} unknown cost(s) in the last {}.",
                    check.unknown_cost_runs,
                    format_duration_seconds(window)
                ),
                "Reconcile the unknown charges in the ledger or wait until they leave the budget window.",
            ));
        }
        if check.exceeded_with_pending(pending) {
            return Err(AppError::budget(
                format!(
                    "budget exceeded: {} spent in the last {}, {} reserved and a {} estimate exceed {}.",
                    format_usd(Some(check.spent_usd)),
                    format_duration_seconds(window),
                    format_usd(Some(pending)),
                    format_usd(Some(estimate)),
                    format_usd(Some(budget))
                ),
                "Wait for pending requests to finish, inspect spend with `xavier stats` or raise --budget-usd.",
            ));
        }

        static COUNTER: AtomicU64 = AtomicU64::new(0);
        let id = COUNTER.fetch_add(1, Ordering::Relaxed);
        let path = directory.join(format!("{}-{id}.pending", std::process::id()));
        let mut file = storage::private_file()
            .read(true)
            .write(true)
            .create_new(true)
            .open(&path)
            .map_err(io_error)?;
        write!(file, "{estimate}").map_err(io_error)?;
        FileExt::lock_shared(&file).map_err(io_error)?;
        Ok(Self {
            path,
            _lease: file,
            ledger_len,
            check,
        })
    }

    pub(crate) fn settle(self, ledger: &Path, entry: &LedgerEntry) -> io::Result<Option<String>> {
        let mut writer = Writer::open(ledger)?;
        let unchanged = writer.len()? == self.ledger_len;
        let check = self.check;
        writer.append(entry)?;
        // Another preflight must see either the reservation or the ledger row.
        drop(self);
        drop(writer);
        let Some(cost) = entry.cost_usd else {
            return Ok(Some("Unknown cost recorded. Further budgeted requests will be refused while it is in the budget window.".to_string()));
        };
        // With no intervening appends, expiring older charges can only lower this total.
        if unchanged && round_usd(check.spent_usd + cost) <= check.budget_usd {
            return Ok(None);
        }
        let since = ledger::window_start(Utc::now(), check.window_seconds);
        let spent = ledger::spend_from_file(ledger, since)?;
        Ok((spent.usd > check.budget_usd).then(|| format!(
            "budget exceeded after this run: {} spent in the last {} (budget {}). Further budgeted requests will be refused.",
            format_usd(Some(spent.usd)), format_duration_seconds(check.window_seconds),
            format_usd(Some(check.budget_usd))
        )))
    }
}

fn active_estimates(directory: &Path) -> io::Result<f64> {
    let mut total = 0.0;
    for item in fs::read_dir(directory)? {
        let path = item?.path();
        if path.extension().is_none_or(|ext| ext != "pending") {
            continue;
        }
        let mut file = match fs::OpenOptions::new().read(true).write(true).open(&path) {
            Ok(file) => file,
            Err(error) if error.kind() == io::ErrorKind::NotFound => continue,
            Err(error) => return Err(error),
        };
        match FileExt::try_lock(&file) {
            Ok(()) => {
                drop(file);
                let _ = fs::remove_file(path);
            }
            Err(TryLockError::WouldBlock) => {
                let mut amount = String::new();
                file.read_to_string(&mut amount)?;
                total += amount
                    .parse::<f64>()
                    .ok()
                    .filter(|value| value.is_finite() && *value >= 0.0)
                    .ok_or_else(|| io::Error::other("invalid budget reservation"))?;
            }
            Err(TryLockError::Error(error)) => return Err(error),
        }
    }
    Ok(round_usd(total))
}

pub(crate) fn ledger_error(ledger: &Path, error: io::Error) -> AppError {
    AppError::new(
        ErrorCode::Ledger,
        format!("Could not access ledger {}: {error}", ledger.display()),
    )
    .with_hint(
        "Check --ledger-dir permissions and reconcile any unrecorded charge before retrying.",
    )
}
