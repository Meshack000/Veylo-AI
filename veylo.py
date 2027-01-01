import os
import shutil
import subprocess
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv
from google import genai
from google.genai import types
import pyaudio
import psutil
import pyautogui
import pyttsx3
import speech_recognition as sr
import msvcrt

# 1. Load environment variables from the .env file into the process
load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    raise RuntimeError("Missing GEMINI_API_KEY in .env")

# 2. Initialize the Gemini client (reads GEMINI_API_KEY automatically or explicitly)
client = genai.Client(api_key=api_key)
pending_power_action: str | None = None
active_engine = None
speaking_event = threading.Event()


def _location_path(location: str) -> Path:
    """Resolve a friendly location name or a custom path to an absolute path."""
    location = location.strip()
    friendly_locations = {
        "desktop": Path.home() / "Desktop",
        "home": Path.home(),
        "documents": Path.home() / "Documents",
        "downloads": Path.home() / "Downloads",
        "current": Path.cwd(),
        "temp": Path(os.environ.get("TEMP", Path.cwd())),
    }
    if location.lower() in friendly_locations:
        return friendly_locations[location.lower()]

    custom_path = Path(location).expanduser()
    if custom_path.is_absolute():
        return custom_path
    return Path.cwd() / custom_path


def _resolve_existing_path(path_or_name: str, location: str) -> Path | None:
    """Resolve an absolute path, a location-relative path, or a matching name."""
    candidate = Path(path_or_name).expanduser()
    if candidate.is_absolute() and candidate.exists():
        return candidate

    base = _location_path(location)
    relative_candidate = base / path_or_name
    if relative_candidate.exists():
        return relative_candidate

    for current in (Path.cwd() / path_or_name, Path.home() / path_or_name):
        if current.exists():
            return current

    query = path_or_name.casefold()
    try:
        matches = (
            path
            for path in base.rglob("*")
            if query in path.name.casefold()
        )
        return next(matches, None)
    except OSError:
        return None


def get_current_time() -> str:
    """Return the current local date and time in a human-readable format."""
    return datetime.now().astimezone().strftime("%A, %B %d, %Y at %I:%M:%S %p %Z")


def create_folder(folder_name: str, location: str = "desktop") -> str:
    """Create a folder at a friendly location or custom path."""
    folder_name = folder_name.strip()
    if not folder_name:
        return "Folder name can't be empty."

    folder = Path(folder_name).expanduser()
    if not folder.is_absolute():
        folder = _location_path(location) / folder

    try:
        folder.mkdir(parents=True, exist_ok=True)
        return f"Created folder: {folder}"
    except OSError as exc:
        return f"Could not create folder: {exc}"


def create_or_write_file(
    filename: str,
    content: str,
    location: str = "desktop",
) -> str:
    """Create or overwrite a text file at a friendly location or custom path."""
    filename = filename.strip()
    if not filename:
        return "Filename can't be empty."

    file_path = Path(filename).expanduser()
    if not file_path.is_absolute():
        file_path = _location_path(location) / file_path

    try:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")
        return f"Created or updated file: {file_path}"
    except OSError as exc:
        return f"Could not write file: {exc}"


def search_files(query: str, location: str = "home") -> str:
    """Search file and folder names under a location and return up to 10 matches."""
    query = query.strip().casefold()
    if not query:
        return "Search query can't be empty."

    base = _location_path(location)
    matches: list[str] = []
    try:
        for path in base.rglob("*"):
            if query in path.name.casefold():
                matches.append(str(path))
                if len(matches) == 10:
                    break
    except OSError as exc:
        return f"Search encountered an error: {exc}"

    if not matches:
        return f"No files or folders matched '{query}' under {base}."
    return "Matches:\n" + "\n".join(matches)


def open_path(path_or_name: str, location: str = "desktop") -> str:
    """Open a file or folder by absolute path, location-relative path, or name."""
    path = _resolve_existing_path(path_or_name, location)
    if path is None:
        return f"Could not find '{path_or_name}' under {location}."

    try:
        os.startfile(path)
        return f"Opened: {path}"
    except OSError as exc:
        return f"Could not open '{path}': {exc}"


def move_or_rename(source: str, destination: str) -> str:
    """Safely move or rename an existing file/folder without overwriting."""
    source_path = _resolve_existing_path(source, "desktop")
    if source_path is None:
        return f"Could not find source '{source}'."

    destination_path = Path(destination).expanduser()
    if not destination_path.is_absolute():
        destination_path = Path.home() / "Desktop" / destination_path

    if destination_path.exists():
        return f"Destination already exists: {destination_path}"

    try:
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source_path), str(destination_path))
        return f"Moved or renamed '{source_path}' to '{destination_path}'."
    except OSError as exc:
        return f"Could not move or rename: {exc}"


def open_website(url: str) -> str:
    """Ensure a URL uses HTTPS and open it in the default web browser."""
    url = url.strip()
    if url.lower().startswith("http://"):
        url = "https://" + url[7:]
    elif not url.lower().startswith("https://"):
        url = "https://" + url

    opened = webbrowser.open(url)
    if opened:
        return f"Opened {url}."
    return f"Could not open {url}."


def search_google(query: str) -> str:
    """Open a Google search for the given query."""
    query = query.strip()
    if not query:
        return "Search query can't be empty."
    url = "https://www.google.com/search?q=" + quote_plus(query)
    webbrowser.open(url)
    return f"Opened Google search for '{query}'."


def play_on_youtube(query: str) -> str:
    """Open YouTube search results for a query."""
    query = query.strip()
    if not query:
        return "Search query can't be empty."
    url = "https://www.youtube.com/results?search_query=" + quote_plus(query)
    webbrowser.open(url)
    return f"Opened YouTube search for '{query}'."


def open_app(app_name: str) -> str:
    """Open a recognized common Windows app and return a status message."""
    app_name = app_name.strip().lower()
    app_commands: dict[str, list[str]] = {
        "chrome": ["cmd", "/c", "start", "", "chrome"],
        "edge": ["cmd", "/c", "start", "", "msedge"],
        "firefox": ["cmd", "/c", "start", "", "firefox"],
        "notepad": ["notepad.exe"],
        "calculator": ["calc.exe"],
        "vscode": ["code"],
        "code": ["code"],
        "explorer": ["explorer.exe"],
        "files": ["explorer.exe"],
        "cmd": ["cmd.exe"],
        "terminal": ["wt.exe"],
        "powershell": ["powershell.exe"],
        "task manager": ["taskmgr.exe"],
        "taskmgr": ["taskmgr.exe"],
        "paint": ["mspaint.exe"],
        "settings": ["cmd", "/c", "start", "", "ms-settings:"],
        "outlook": ["outlook.exe"],
        "word": ["winword.exe"],
        "excel": ["excel.exe"],
        "powerpoint": ["powerpnt.exe"],
        "teams": ["teams.exe"],
    }

    if app_name in {"spotify", "spotify app"}:
        try:
            os.startfile("spotify:")
            return "Opened Spotify."
        except OSError as exc:
            return f"Could not open Spotify: {exc}"

    command = app_commands.get(app_name)
    if command is None:
        return (
            f"App '{app_name}' isn't recognized. Try chrome, notepad, calculator, "
            "vscode, code, explorer, cmd, spotify, edge, terminal, or settings."
        )

    try:
        subprocess.Popen(command)
        return f"Opened {app_name}."
    except OSError as exc:
        return f"Could not open {app_name}: {exc}"


def close_app(app_name: str) -> str:
    """Close a recognized running Windows app cleanly using taskkill /im."""
    app_name = app_name.strip().lower()
    app_executables = {
        "chrome": "chrome.exe",
        "edge": "msedge.exe",
        "firefox": "firefox.exe",
        "notepad": "notepad.exe",
        "calculator": "CalculatorApp.exe",
        "vscode": "Code.exe",
        "code": "Code.exe",
        "explorer": "explorer.exe",
        "files": "explorer.exe",
        "cmd": "cmd.exe",
        "terminal": "WindowsTerminal.exe",
        "powershell": "powershell.exe",
        "task manager": "Taskmgr.exe",
        "taskmgr": "Taskmgr.exe",
        "paint": "mspaint.exe",
        "outlook": "OUTLOOK.EXE",
        "word": "WINWORD.EXE",
        "excel": "EXCEL.EXE",
        "powerpoint": "POWERPNT.EXE",
        "teams": "Teams.exe",
        "spotify": "Spotify.exe",
    }
    executable = app_executables.get(app_name)
    if executable is None:
        return f"App '{app_name}' isn't recognized for closing."

    result = subprocess.run(
        ["taskkill", "/im", executable],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        return f"Closed {app_name}."
    return f"Could not close {app_name}: {result.stderr.strip() or result.stdout.strip()}"


def media_control(action: str) -> str:
    """Press a media key for play/pause, tracks, volume, or mute."""
    action = action.strip().lower().replace("-", "_").replace(" ", "_")
    key_map = {
        "play_pause": "playpause",
        "next": "nexttrack",
        "previous": "prevtrack",
        "volume_up": "volumeup",
        "volume_down": "volumedown",
        "mute": "volumemute",
    }
    key = key_map.get(action)
    if key is None:
        return (
            "Media action isn't recognized. Use play_pause, next, previous, "
            "volume_up, volume_down, or mute."
        )

    try:
        pyautogui.press(key)
        return f"Media action '{action}' completed."
    except Exception as exc:
        return f"Could not perform media action '{action}': {exc}"


def get_system_status() -> str:
    """Report current CPU, RAM, and battery percentages."""
    cpu_percent = psutil.cpu_percent(interval=0.2)
    ram_percent = psutil.virtual_memory().percent
    battery = psutil.sensors_battery()
    if battery is None:
        battery_text = "Battery: not present."
    else:
        battery_text = f"Battery: {battery.percent:.0f}%."
    return (
        f"CPU: {cpu_percent:.0f}%. "
        f"RAM: {ram_percent:.0f}%. "
        f"{battery_text}"
    )


def take_screenshot(filename: str = "screenshot.png") -> str:
    """Capture the screen and save it on the Desktop."""
    filename = Path(filename).name.strip()
    if not filename:
        filename = "screenshot.png"
    screenshot_path = Path.home() / "Desktop" / filename

    try:
        screenshot_path.parent.mkdir(parents=True, exist_ok=True)
        pyautogui.screenshot(str(screenshot_path))
        return f"Screenshot saved to: {screenshot_path}"
    except Exception as exc:
        return f"Could not take screenshot: {exc}"


def check_gmail_visually() -> str:
    """Open Gmail, capture the loaded page, and summarize the latest inbox email."""
    try:
        webbrowser.open("https://mail.google.com")
        time.sleep(5)
        screenshot = pyautogui.screenshot()
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[
                screenshot,
                "Look at this Gmail inbox screenshot and briefly state the sender, "
                "subject, and snippet of the latest email at the top. If Gmail is "
                "not loaded or logged in, say so.",
            ],
        )
        return (response.text or "I couldn't read the Gmail screenshot.").strip()
    except Exception as exc:
        return f"Could not check Gmail visually: {exc}"


def look_at_screen(question: str) -> str:
    """Take a current screen screenshot and answer a question about it."""
    try:
        screenshot = pyautogui.screenshot()
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[screenshot, question],
        )
        return (response.text or "I couldn't read the screen screenshot.").strip()
    except Exception as exc:
        return f"Could not look at the screen: {exc}"


def power_action(action: str) -> str:
    """Lock, sleep, restart, or shut down Windows with restart confirmation."""
    global pending_power_action

    action = action.strip().lower()
    if action == "lock":
        try:
            subprocess.Popen(
                ["rundll32.exe", "user32.dll,LockWorkStation"],
            )
            return "Windows locked."
        except OSError as exc:
            return f"Could not lock Windows: {exc}"

    if action == "sleep":
        try:
            subprocess.Popen(
                ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
            )
            return "Windows sleep requested."
        except OSError as exc:
            return f"Could not sleep Windows: {exc}"

    if action in {"restart", "shutdown"}:
        if pending_power_action != action:
            pending_power_action = action
            return (
                f"Confirmation required. Ask the user to clearly confirm "
                f"{action} before calling power_action('{action}') again."
            )

        pending_power_action = None
        command = (
            ["shutdown", "/r", "/t", "0"]
            if action == "restart"
            else ["shutdown", "/s", "/t", "0"]
        )
        try:
            subprocess.Popen(command)
            return f"Windows {action} initiated."
        except OSError as exc:
            return f"Could not {action} Windows: {exc}"

    return "Power action isn't recognized. Use lock, sleep, restart, or shutdown."


def stop_speaking() -> None:
    """Immediately stop the active SAPI5 engine."""
    global active_engine
    if active_engine is not None:
        active_engine.stop()
    speaking_event.clear()


def _tts_worker(clean_text: str) -> None:
    """Play clean text on a fresh SAPI5 engine."""
    global active_engine
    try:
        engine = pyttsx3.init("sapi5")
        active_engine = engine
        engine.setProperty("rate", 180)
        engine.say(clean_text)
        engine.runAndWait()
    except Exception as exc:
        print(f"TTS error: {exc}")
    finally:
        if active_engine is not None:
            active_engine.stop()
        active_engine = None
        speaking_event.clear()


def _interrupt_monitor() -> None:
    """Stop TTS when Spacebar or Enter is pressed during playback."""
    while speaking_event.is_set():
        if msvcrt.kbhit():
            key = msvcrt.getwch()
            if key in {" ", "\r", "\n"}:
                while active_engine is None and speaking_event.is_set():
                    time.sleep(0.01)
                stop_speaking()
                break
        time.sleep(0.01)


def speak(text: str) -> None:
    """Print and speak text on a background SAPI5 thread with barge-in."""
    global active_engine
    clean_text = text.replace("*", "").replace("#", "")
    print(f"Veylo: {text}")
    active_engine = None
    speaking_event.set()
    threading.Thread(
        target=_tts_worker,
        args=(clean_text,),
        daemon=True,
    ).start()
    threading.Thread(
        target=_interrupt_monitor,
        daemon=True,
    ).start()


def print_default_microphone() -> None:
    """Print the system default input device name using SpeechRecognition's device list."""
    microphone_names = sr.Microphone.list_microphone_names()
    try:
        audio = pyaudio.PyAudio()
        try:
            default_name = str(audio.get_default_input_device_info().get("name", "Unknown"))
        finally:
            audio.terminate()
    except OSError as exc:
        print(f"Default microphone unavailable: {exc}")
        return

    if default_name in microphone_names:
        print(f"Default microphone: {default_name}")
    else:
        print(f"Default microphone: {default_name} (not returned by SpeechRecognition)")


def listen() -> str | None:
    """Listen to the microphone and convert speech to text using Google's recognizer."""
    recognizer = sr.Recognizer()
    recognizer.pause_threshold = 1.2
    try:
        with sr.Microphone() as source:
            print("\nListening...")
            recognizer.adjust_for_ambient_noise(source, duration=1.0)
            audio = recognizer.listen(source, timeout=5, phrase_time_limit=10)
    except sr.WaitTimeoutError:
        print("Listening timed out, trying again...")
        return None

    try:
        text = recognizer.recognize_google(audio)
        print(f"You: {text}")
        return text
    except sr.UnknownValueError:
        print("(didn't catch that)")
        return None
    except sr.RequestError as exc:
        print(f"Veylo: Speech recognition service error: {exc}")
        return None


def main() -> None:
    print_default_microphone()
    chat = client.chats.create(
        model="gemini-3.5-flash-lite",
        config=types.GenerateContentConfig(
            tools=[
                get_current_time,
                create_folder,
                create_or_write_file,
                search_files,
                open_path,
                move_or_rename,
                open_app,
                close_app,
                open_website,
                search_google,
                play_on_youtube,
                media_control,
                get_system_status,
                take_screenshot,
                check_gmail_visually,
                look_at_screen,
                power_action,
            ],
            system_instruction=(
                "You are Veylo, a capable Windows Jarvis-style voice "
                "assistant. Use these tools proactively when the user "
                "asks for desktop actions, files, apps, web searches, "
                "media control, system status, screenshots, or power "
                "actions. Use screen vision tools when the user asks "
                "about what's currently on screen or wants Gmail read "
                "visually. Keep spoken replies short, natural, and plain "
                "text without Markdown. For restart or shutdown, call "
                "power_action once to request confirmation, ask the user "
                "for clear spoken or text confirmation, then call "
                "power_action again with the same action only after "
                "that confirmation."
            ),
        ),
    )
    speak("Veylo online. Say exit or quit to stop.")
    while True:
        user_text = listen()
        if not user_text:
            continue

        if user_text.strip().lower() in {"exit", "quit", "stop"}:
            speak("Shutting down.")
            break

        # Send the transcribed speech to Gemini for a concise spoken-friendly reply
        try:
            response = chat.send_message(user_text)
        except Exception as exc:
            print(f"Gemini API error: {exc}")
            speak("Sorry, I ran into an error contacting Gemini.")
            continue

        reply = (response.text or "I didn't get a response back.").strip()
        speak(reply)


if __name__ == "__main__":
    main()
