use std::path::Path;

fn main() {
    // The board's data (shortlists/, career-data/data/) is gitignored and exists only in the main checkout, so a build
    // made inside a worktree under .claude/worktrees/ still points the app at the checkout that holds it.
    let manifest = std::env::var("CARGO_MANIFEST_DIR").expect("cargo sets CARGO_MANIFEST_DIR");
    let repo = Path::new(&manifest).parent().expect("app/ sits in the repo");
    let main: std::path::PathBuf = repo
        .components()
        .take_while(|part| part.as_os_str() != ".claude")
        .collect();
    println!("cargo:rustc-env=JOB_HUNT_DEFAULT_ROOT={}", main.display());
    tauri_build::build()
}
