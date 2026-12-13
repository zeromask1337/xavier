use std::fs::{self, File, OpenOptions};
use std::io;
use std::path::Path;

pub(crate) fn private_file() -> OpenOptions {
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        let mut options = OpenOptions::new();
        options.mode(0o600);
        options
    }
    #[cfg(not(unix))]
    OpenOptions::new()
}

/// Keep the file in place so waiters always lock the same inode. Closing the
/// handle releases the OS lock, even if the process exits unexpectedly.
pub(crate) fn lock(path: &Path) -> io::Result<File> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let file = private_file()
        .read(true)
        .write(true)
        .create(true)
        .open(path)?;
    fs4::FileExt::lock(&file)?;
    Ok(file)
}
