import argparse

from cipher.app import Assistant

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Local offline voice assistant")
    parser.add_argument("--text", action="store_true", help="type instead of talking (no microphone)")
    parser.add_argument("--mute", action="store_true", help="print replies without speaking")
    args = parser.parse_args()
    assistant = Assistant(mute=args.mute, use_mic=not args.text)
    if args.text:
        assistant.run_text()
    else:
        assistant.run_voice()
