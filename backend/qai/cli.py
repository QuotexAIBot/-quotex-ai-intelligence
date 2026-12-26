"""Admin tools.  python -m qai.cli create-admin you@example.com   (password is prompted, never stored in files)"""
import argparse
import getpass
import sys

from .auth import ApiError
from .service import App


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("create-admin").add_argument("email")
    t = sub.add_parser("train")
    t.add_argument("asset")
    t.add_argument("timeframe")
    args = ap.parse_args()
    app = App()
    try:
        if args.cmd == "create-admin":
            pw = getpass.getpass("New admin password (12+ characters): ")
            if pw != getpass.getpass("Repeat: "):
                sys.exit("Passwords do not match")
            app.auth.create_user(args.email, pw, "admin")
            print("Admin created:", args.email)
        else:
            print(app.train(app.asset(args.asset), args.timeframe))
    except ApiError as e:
        sys.exit(e.message)


if __name__ == "__main__":
    main()
