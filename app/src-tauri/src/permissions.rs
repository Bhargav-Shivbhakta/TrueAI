//! Operating-system permissions the app explains to the user. Microphone and camera are asked for by the web view
//! itself (getUserMedia); Screen Recording on macOS is what lets TrueAI capture one window when the user asks.

use serde::Serialize;

#[derive(Serialize)]
pub struct Permissions {
    pub os: &'static str,
    /// "granted" | "denied" | "unknown" | "not_needed"
    pub screen_recording: &'static str,
}

#[cfg(target_os = "macos")]
mod mac {
    use core_graphics::access::ScreenCaptureAccess;
    pub fn has() -> bool {
        ScreenCaptureAccess.preflight()
    }
    /// Shows the system's own prompt (once). The user then turns it on in System Settings and restarts the app.
    pub fn request() -> bool {
        ScreenCaptureAccess.request()
    }
}

#[tauri::command]
pub fn permission_status() -> Permissions {
    #[cfg(target_os = "macos")]
    {
        return Permissions { os: "macos", screen_recording: if mac::has() { "granted" } else { "denied" } };
    }
    #[cfg(target_os = "windows")]
    {
        return Permissions { os: "windows", screen_recording: "not_needed" };
    }
    #[cfg(not(any(target_os = "macos", target_os = "windows")))]
    {
        Permissions { os: "linux", screen_recording: "unknown" }
    }
}

#[tauri::command]
pub fn request_screen_recording() -> bool {
    #[cfg(target_os = "macos")]
    {
        return mac::request();
    }
    #[cfg(not(target_os = "macos"))]
    {
        true
    }
}
