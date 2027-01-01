import os
from dotenv import load_dotenv
from google import genai
import pyaudio
import pyttsx3
import speech_recognition as sr

# 1. Load environment variables from the .env file into the process
load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    raise RuntimeError("Missing GEMINI_API_KEY in .env")

# 2. Initialize the Gemini client (reads GEMINI_API_KEY automatically or explicitly)
client = genai.Client(api_key=api_key)

def speak(text: str) -> None:
    """Print Veylo's reply and speak it out loud."""
    clean_text = text.replace("*", "").replace("#", "")
    print(f"Veylo: {text}")
    engine = pyttsx3.init("sapi5")
    engine.setProperty("rate", 180)
    engine.say(clean_text)
    engine.runAndWait()
    engine.stop()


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
    recognizer.pause_threshold = 0.8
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
        print("Veylo: Sorry, I didn't catch that.")
        return None
    except sr.RequestError as exc:
        print(f"Veylo: Speech recognition service error: {exc}")
        return None


def main() -> None:
    print_default_microphone()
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
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=user_text,
            )
        except Exception as exc:
            print(f"Gemini API error: {exc}")
            speak("Sorry, I ran into an error contacting Gemini.")
            continue

        reply = (response.text or "I didn't get a response back.").strip()
        speak(reply)


if __name__ == "__main__":
    main()
