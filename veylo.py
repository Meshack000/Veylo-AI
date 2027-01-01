import os
from dotenv import load_dotenv
from google import genai
import pyttsx3
import speech_recognition as sr

# 1. Load environment variables from the .env file into the process
load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    raise RuntimeError("Missing GEMINI_API_KEY in .env")

# 2. Initialize the Gemini client (reads GEMINI_API_KEY automatically or explicitly)
client = genai.Client(api_key=api_key)

# 3. Initialize the offline text-to-speech engine
tts = pyttsx3.init()


def speak(text: str) -> None:
    """Print Veylo's reply and speak it out loud."""
    print(f"Veylo: {text}")
    tts.say(text)
    tts.runAndWait()


def listen() -> str | None:
    """Listen to the microphone and convert speech to text using Google's recognizer."""
    recognizer = sr.Recognizer()
    with sr.Microphone() as source:
        print("\nListening...")
        # Adjust briefly for room/fan noise so speech stands out
        recognizer.adjust_for_ambient_noise(source, duration=0.5)
        audio = recognizer.listen(source)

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
