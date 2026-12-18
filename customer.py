"""Launch the installed offline edition. Keep customer data outside the program."""
import argparse
import ipaddress
import os
from pathlib import Path
import sys
import threading
import webbrowser


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8077)
    parser.add_argument("--lan", type=ipaddress.IPv4Address)
    args = parser.parse_args()
    if args.lan and (not args.lan.is_private or args.lan.is_unspecified or args.lan.is_reserved):
        parser.error("Choose a private IPv4 address.")
    if not 1 <= args.port <= 65535:
        parser.error("Invalid port.")
    os.chdir(Path(__file__).resolve().parent)
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    if args.lan:
        os.environ["TAILOR_HOST"] = str(args.lan)

    from django.conf import settings
    if not settings.CUSTOMER_MODE:
        sys.exit("Use start.py for the management edition.")
    from django.core.management import call_command
    from config.wsgi import application
    from waitress import create_server

    listen = f"127.0.0.1:{args.port}"
    if args.lan:
        listen += f" {args.lan}:{args.port}"
        print("Private network only. HTTP is unencrypted.")
    call_command("migrate", interactive=False, verbosity=0)
    server = create_server(application, listen=listen, max_request_body_size=1048576)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Tailor Hub is running at {url}. Keep this window open. Stop with Ctrl+C.")
    threading.Timer(0.6, webbrowser.open, args=[url]).start()
    server.run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as error:
        print("Tailor Hub could not start.", error)
        input("Press Enter to close.")
        sys.exit(1)
