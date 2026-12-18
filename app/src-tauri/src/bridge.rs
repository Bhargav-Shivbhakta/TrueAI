//! The engine process and its pipe. One JSON object per line goes in on stdin and comes out on stdout
//! (docs/APP_BRIDGE.md). This file only moves lines; it does not look inside them.

use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use tauri::{AppHandle, Emitter, State};

/// Same limit as the engine (app_bridge/protocol.py): a 25 MB photo is about 34 MB as base64.
pub const MAX_LINE_BYTES: usize = 40_000_000;
/// How long the engine gets to finish after its input closes (a live session reports its time and saves its
/// debrief) before it is killed.
const GRACE: Duration = Duration::from_secs(5);

#[derive(Default)]
pub struct Engine {
    inner: Mutex<Option<Running>>,
    /// Which engine is current. Lines and the "closed" event of an engine that was replaced are dropped, so a
    /// page reload never hears the old engine's exit as its own.
    generation: Arc<AtomicU64>,
}

struct Running {
    child: Child,
    stdin: ChildStdin,
}

impl Engine {
    /// Close the engine's input (its signal to stop), give it a few seconds to finish, then kill it.
    pub fn stop(&self) {
        let taken = self.inner.lock().ok().and_then(|mut g| g.take());
        if let Some(r) = taken {
            self.generation.fetch_add(1, Ordering::SeqCst);
            stop_child(r, GRACE);
        }
    }
}

fn stop_child(r: Running, grace: Duration) {
    let Running { mut child, stdin } = r;
    drop(stdin);
    let deadline = Instant::now() + grace;
    while Instant::now() < deadline {
        match child.try_wait() {
            Ok(Some(_)) => return,
            Ok(None) => std::thread::sleep(Duration::from_millis(50)),
            Err(_) => break,
        }
    }
    let _ = child.kill();
    let _ = child.wait();
}

/// A line the page may send: one JSON object, no line breaks (they would split it into two requests), not huge.
pub fn check_line(line: &str) -> Result<(), String> {
    if line.len() > MAX_LINE_BYTES {
        return Err("That file is too large to send. Pick a smaller one.".into());
    }
    if line.contains('\n') || line.contains('\r') {
        return Err("The app sent a broken request. Restart TrueAI.".into());
    }
    Ok(())
}

/// Where the engine program is. Order: TRUEAI_ENGINE_CMD (development; split on spaces and run directly, never
/// through a shell), the engine bundled next to the app, then `python -m app_bridge` from the repository.
fn engine_command() -> Result<Command, String> {
    if let Ok(cmd) = std::env::var("TRUEAI_ENGINE_CMD") {
        if !cmd.trim().is_empty() {
            return Ok(dev_engine_command(Some(cmd)));
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            let name = if cfg!(windows) { "trueai-engine.exe" } else { "trueai-engine" };
            let bundled: PathBuf = dir.join(name);
            if bundled.exists() {
                return Ok(Command::new(bundled));
            }
        }
    }
    Ok(dev_engine_command(None))
}

fn dev_engine_command(env_cmd: Option<String>) -> Command {
    if let Some(cmd) = env_cmd {
        let mut parts = cmd.split_whitespace();
        if let Some(program) = parts.next() {
            let mut c = Command::new(program);
            c.args(parts);
            return c;
        }
    }
    let python = if cfg!(windows) { "python" } else { "python3" };
    let mut c = Command::new(python);
    c.args(["-m", "app_bridge"]);
    // The repository root is two levels above this crate (app/src-tauri).
    if let Some(root) = PathBuf::from(env!("CARGO_MANIFEST_DIR")).ancestors().nth(2) {
        c.current_dir(root);
    }
    c
}

/// Which kind of shell started the engine: "debug" (development) or "release".
pub fn build_kind() -> &'static str {
    if cfg!(debug_assertions) {
        "debug"
    } else {
        "release"
    }
}

/// Starts the engine. If one is already running (the page was reloaded, often because it was stuck), that one
/// is stopped first, so the page and the engine always start together and the page gets a fresh "ready".
#[tauri::command]
pub fn bridge_start(app: AppHandle, engine: State<'_, Engine>) -> Result<(), String> {
    // Stop the old engine in the background: commands run on the main thread, which must not wait.
    if let Some(old) = engine.inner.lock().ok().and_then(|mut g| g.take()) {
        engine.generation.fetch_add(1, Ordering::SeqCst);
        std::thread::spawn(move || stop_child(old, GRACE));
    }
    let mut cmd = engine_command()?;
    // Always set, so a value inherited from the environment can't claim otherwise: a release engine then refuses a
    // backend on this computer or over plain http (app_bridge/backend_http.py).
    cmd.env("TRUEAI_BUILD", build_kind());
    cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::inherit());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000; // no console window next to the app
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    let mut child = cmd
        .spawn()
        .map_err(|e| format!("TrueAI's engine could not start ({e}). Reinstall TrueAI if this keeps happening."))?;
    let stdout = child.stdout.take().ok_or("The engine has no output.")?;
    let stdin = child.stdin.take().ok_or("The engine has no input.")?;
    let mut guard = engine.inner.lock().map_err(|_| "The engine is busy.".to_string())?;
    let gen = engine.generation.fetch_add(1, Ordering::SeqCst) + 1;
    let current = engine.generation.clone();
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines() {
            match line {
                Ok(l) if current.load(Ordering::SeqCst) == gen => {
                    let _ = app.emit("bridge://line", l);
                }
                Ok(_) => {}
                Err(_) => break,
            }
        }
        if current.load(Ordering::SeqCst) == gen {
            let _ = app.emit("bridge://closed", ());
        }
    });
    *guard = Some(Running { child, stdin });
    Ok(())
}

#[tauri::command]
pub fn bridge_send(line: String, engine: State<'_, Engine>) -> Result<(), String> {
    check_line(&line)?;
    let mut guard = engine.inner.lock().map_err(|_| "The engine is busy.".to_string())?;
    let running = guard.as_mut().ok_or("The engine is not running.")?;
    running
        .stdin
        .write_all(line.as_bytes())
        .and_then(|_| running.stdin.write_all(b"\n"))
        .and_then(|_| running.stdin.flush())
        .map_err(|e| format!("The engine stopped ({e})."))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_engine_is_told_which_kind_of_build_started_it() {
        assert_eq!(build_kind(), if cfg!(debug_assertions) { "debug" } else { "release" });
    }

    #[test]
    fn stop_without_an_engine_is_fine() {
        Engine::default().stop();
    }

    #[test]
    fn a_line_cannot_carry_a_second_request_or_be_huge() {
        assert!(check_line(r#"{"id":1,"method":"app.hello"}"#).is_ok());
        assert!(check_line("{\"id\":1}\n{\"id\":2,\"method\":\"live.start\"}").is_err());
        assert!(check_line("a\rb").is_err());
        assert!(check_line(&"x".repeat(MAX_LINE_BYTES + 1)).is_err());
    }

    #[test]
    fn the_dev_command_is_split_not_run_through_a_shell() {
        let c = dev_engine_command(Some("python3 -m app_bridge --engine fake; rm -rf /".into()));
        assert_eq!(c.get_program(), "python3");
        let args: Vec<_> = c.get_args().map(|a| a.to_string_lossy().into_owned()).collect();
        // the ";" and what follows are plain arguments to python, never a second command
        assert_eq!(args, ["-m", "app_bridge", "--engine", "fake;", "rm", "-rf", "/"]);
    }

    #[cfg(unix)]
    #[test]
    fn stop_gives_the_engine_time_to_finish_then_kills_it() {
        // An engine that exits as soon as its input closes is not killed ...
        let mut c = Command::new("cat");
        c.stdin(Stdio::piped()).stdout(Stdio::null());
        let mut child = c.spawn().unwrap();
        let stdin = child.stdin.take().unwrap();
        let t = Instant::now();
        stop_child(Running { child, stdin }, Duration::from_secs(5));
        assert!(t.elapsed() < Duration::from_secs(2));
        // ... and one that ignores it is killed after the grace period.
        let mut c = Command::new("sleep");
        c.arg("30").stdin(Stdio::piped());
        let mut child = c.spawn().unwrap();
        let stdin = child.stdin.take().unwrap();
        let t = Instant::now();
        stop_child(Running { child, stdin }, Duration::from_millis(300));
        assert!(t.elapsed() < Duration::from_secs(5));
    }
}
