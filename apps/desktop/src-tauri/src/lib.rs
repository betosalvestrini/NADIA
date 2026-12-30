use serde::Serialize;
use tauri::{
    menu::{Menu, MenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    AppHandle, Manager,
};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};
use tauri_plugin_notification::NotificationExt;

#[derive(Serialize)]
struct DesktopRuntimeInfo {
    platform: &'static str,
    arch: &'static str,
    app_version: &'static str,
    hotkey: &'static str,
}

#[tauri::command]
fn get_desktop_runtime_info() -> DesktopRuntimeInfo {
    DesktopRuntimeInfo {
        platform: std::env::consts::OS,
        arch: std::env::consts::ARCH,
        app_version: env!("CARGO_PKG_VERSION"),
        hotkey: "Ctrl+Space",
    }
}

#[tauri::command]
fn toggle_quick_mochi(app: AppHandle) -> Result<bool, String> {
    let win = app
        .get_webview_window("quick-mochi")
        .ok_or_else(|| "quick-mochi window not found".to_string())?;
    let is_visible = win.is_visible().unwrap_or(false);
    if is_visible {
        win.hide().map_err(|e| e.to_string())?;
        Ok(false)
    } else {
        win.show().map_err(|e| e.to_string())?;
        let _ = win.set_focus();
        Ok(true)
    }
}

#[tauri::command]
fn send_native_notification(app: AppHandle, title: String, body: String) -> Result<(), String> {
    app.notification()
        .builder()
        .title(&title)
        .body(&body)
        .show()
        .map_err(|e| e.to_string())
}

fn focus_main_window(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.show();
        let _ = win.set_focus();
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let quick_shortcut = Shortcut::new(Some(Modifiers::CONTROL), Code::Space);

    tauri::Builder::default()
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_shell::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(move |app, shortcut, event| {
                    if shortcut == &quick_shortcut && event.state() == ShortcutState::Pressed {
                        let _ = toggle_quick_mochi(app.clone());
                    }
                })
                .build(),
        )
        .setup(move |app| {
            let open_item = MenuItem::with_id(app, "open", "Open N.A.D.I.A.", true, None::<&str>)?;
            let quick_item =
                MenuItem::with_id(app, "quick", "Quick Ask (Ctrl+Space)", true, None::<&str>)?;
            let host_item =
                MenuItem::with_id(app, "host", "Local / Remote Host...", true, None::<&str>)?;
            let hibernate_item =
                MenuItem::with_id(app, "hibernate", "Hibernate (Free RAM)", true, None::<&str>)?;
            let quit_item = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
            let menu = Menu::with_items(
                app,
                &[&open_item, &quick_item, &host_item, &hibernate_item, &quit_item],
            )?;

            let _tray = TrayIconBuilder::new()
                .menu(&menu)
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "open" => focus_main_window(app),
                    "quick" => {
                        let _ = toggle_quick_mochi(app.clone());
                    }
                    "host" => {
                        focus_main_window(app);
                        if let Some(win) = app.get_webview_window("main") {
                            let _ = win.eval("window.location.search='?settings=integrations'");
                        }
                    }
                    "hibernate" => {
                        if let Some(win) = app.get_webview_window("main") {
                            let _ = win.eval("fetch('/nadia/hibernate',{method:'POST'})");
                        }
                    }
                    "quit" => app.exit(0),
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        focus_main_window(tray.app_handle());
                    }
                })
                .build(app)?;

            let _ = app.global_shortcut().register(quick_shortcut);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_desktop_runtime_info,
            toggle_quick_mochi,
            send_native_notification
        ])
        .run(tauri::generate_context!())
        .expect("error while running N.A.D.I.A. desktop application");
}
