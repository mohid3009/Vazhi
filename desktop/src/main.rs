//! The Vazhi window. Shows a starting page while the Python app starts, then the app's own page.
//! Closing the window stops Python and the database.
//!
//! vazhi.exe [--demo] [--data FOLDER]
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{BufRead, BufReader};
use std::os::windows::process::CommandExt;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex, OnceLock};
use std::thread;

use tauri::{RunEvent, WebviewUrl, WebviewWindow, WebviewWindowBuilder};

const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[tauri::command]
async fn pick_folder(window: WebviewWindow) -> Option<String> {
    let chosen = rfd::AsyncFileDialog::new().set_parent(&window).pick_folder().await?;
    Some(chosen.path().to_string_lossy().into_owned())
}

/// A second window on made-up data, in a folder of its own.
#[tauri::command]
fn open_demo() -> bool {
    std::env::current_exe().and_then(|exe| Command::new(exe).arg("--demo").spawn()).is_ok()
}

/// The folder that holds app/desktop.py: this program's own folder or one above it.
fn root() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    exe.ancestors().find(|p| p.join("app/desktop.py").is_file()).map(PathBuf::from)
}

/// Starts Python and waits for its first line: the address, or a message for the officer.
/// `running` gets the process at once, so closing the window early still stops it.
fn start(running: &Mutex<Option<Child>>) -> Result<tauri::Url, String> {
    const FAILED: &str = "Vazhi could not start.";
    let root = root().ok_or("The Vazhi files were not found next to this program.")?;
    // A package made with desktop/package.py brings its own Python. While developing there is .venv.
    let packed = root.join("python/python.exe");
    let python = if packed.is_file() { packed } else { root.join(".venv/Scripts/python.exe") };
    let mut child = Command::new(python)
        .args(["-X", "utf8", "-m", "app.desktop", "--window"])
        .args(std::env::args_os().skip(1))
        .current_dir(&root)
        .stdin(Stdio::piped()) // when this closes, even in a crash, Python stops the database and exits
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()
        .map_err(|_| "Python was not found. See the set-up steps in README.md.")?;
    let mut line = String::new();
    let out = child.stdout.take().ok_or(FAILED)?;
    *running.lock().unwrap() = Some(child);
    BufReader::new(out).read_line(&mut line).map_err(|_| FAILED)?;
    match line.trim() {
        "" => Err(FAILED.into()),
        text => match tauri::Url::parse(text) {
            Ok(url) if url.host_str() == Some("127.0.0.1") => Ok(url),
            _ => Err(text.into()),
        },
    }
}

fn say(text: &str) {
    rfd::MessageDialog::new().set_title("Vazhi").set_description(text).show();
}

fn main() {
    let running = Arc::new(Mutex::new(None));
    let starting = running.clone();
    let app = tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![pick_folder, open_demo])
        .setup(move |app| {
            let home: Arc<OnceLock<tauri::Url>> = Arc::default();
            let allowed = home.clone();
            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
                .title(if std::env::args().any(|a| a == "--demo") { "Vazhi demo" } else { "Vazhi" })
                .theme(Some(tauri::Theme::Light)) // the frame matches the app, which starts light
                .inner_size(1360.0, 860.0)
                .min_inner_size(960.0, 640.0)
                .incognito(true) // no case data in a browser profile
                // The starting page first; after that, only the app's own address.
                .on_navigation(move |to| match allowed.get() {
                    Some(home) => to.origin() == home.origin(),
                    None => to.host_str() == Some("tauri.localhost"),
                })
                .build()?;
            let handle = app.handle().clone();
            thread::spawn(move || match start(&starting) {
                Ok(url) => {
                    let _ = home.set(url.clone());
                    let _ = window.navigate(url);
                }
                Err(text) => {
                    if window.is_visible().is_ok() {
                        say(&text); // not when the officer has already closed the window
                    }
                    handle.exit(1);
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!());
    match app {
        Ok(app) => app.run(move |_, event| {
            if let RunEvent::Exit = event {
                let child = running.lock().unwrap().take();
                if let Some(mut child) = child {
                    drop(child.stdin.take());
                    let _ = child.wait();
                }
            }
        }),
        Err(_) => say("The window could not open. Microsoft Edge WebView2 may be missing."),
    }
}
