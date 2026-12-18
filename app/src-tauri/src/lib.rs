//! The TrueAI desktop shell. It shows the window, owns the Python engine process, and answers the few questions
//! only the operating system can answer (is Screen Recording allowed?). It never hides the window from screen
//! capture or sharing: the app is meant to be visible.

mod bridge;
mod checkout;
mod permissions;

use tauri::Manager;

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(tauri_plugin_opener::init())
        .manage(bridge::Engine::default())
        .invoke_handler(tauri::generate_handler![
            bridge::bridge_start,
            bridge::bridge_send,
            checkout::open_checkout_url,
            permissions::permission_status,
            permissions::request_screen_recording,
        ])
        .on_window_event(|window, event| {
            // Closing the window ends the engine, so no process is left running with the user's microphone open.
            if let tauri::WindowEvent::Destroyed = event {
                window.app_handle().state::<bridge::Engine>().stop();
            }
        })
        .build(tauri::generate_context!())
        .expect("TrueAI could not start")
        .run(|app, event| {
            // And however the app quits (the menu, the dock, the OS logging out), the engine goes with it.
            if let tauri::RunEvent::Exit = event {
                app.state::<bridge::Engine>().stop();
            }
        });
}
