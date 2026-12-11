"""Manage administrator accounts from the server's working directory."""

import argparse
import getpass
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import warnings

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from open_llm_vtuber.auth import AuthError, AuthService  # noqa: E402

DEFAULT_DB = "mental_health_memory/auth.sqlite3"


def database_path(args):
    if args.db is not None:
        return args.db
    if args.config is None:
        return DEFAULT_DB
    try:
        config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8-sig"))
        path = config.get("system_config", {}).get("auth_db_path", DEFAULT_DB)
        if not isinstance(path, str) or not path.strip():
            raise ValueError
        path = re.sub(r"\$\{(\w+)\}", lambda match: os.environ[match[1]], path)
    except (OSError, ValueError, AttributeError, KeyError, yaml.YAMLError):
        raise AuthError("无法从配置读取 system_config.auth_db_path。") from None
    return path


def parse_args(argv):
    def add_db_options(parser, default):
        parser.add_argument(
            "--db", default=default, help=f"Auth database (default: {DEFAULT_DB})"
        )
        parser.add_argument(
            "--config",
            default=default,
            help="Read system_config.auth_db_path from YAML",
        )

    parser = argparse.ArgumentParser(description=__doc__)
    add_db_options(parser, None)
    subcommands = parser.add_subparsers(dest="command", required=True)
    for command in ("promote", "demote", "create", "list"):
        subcommand = subcommands.add_parser(command)
        add_db_options(subcommand, argparse.SUPPRESS)
        if command != "list":
            subcommand.add_argument("--username", required=True)
        if command == "create":
            subcommand.add_argument("--display-name")
    args = parser.parse_args(argv)
    if args.db is not None and args.config is not None:
        parser.error("use only one of --db and --config")
    return args


def run(args):
    auth = AuthService(database_path(args))
    if args.command == "list":
        fields = ("id", "username", "display_name", "disabled", "created_at")
        admins = [
            {key: user[key] for key in fields}
            for user in auth.list_users()
            if user["role"] == "admin"
        ]
        print(json.dumps(admins, ensure_ascii=False, indent=2))
        return
    if args.command == "create":
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("管理员密码：")
            confirmation = getpass.getpass("再次输入密码：")
        if password != confirmation:
            raise AuthError("两次输入的密码不一致。")
        auth.admin_create_user(args.username, password, args.display_name, role="admin")
        print("管理员账号已创建。")
        return
    user = auth.find_user(args.username)
    if user is None:
        raise AuthError("账号不存在。", 404)
    if args.command == "promote":
        auth.update_user(user.id, role="admin", disabled=False)
        print("账号已启用并授予管理员权限。")
    else:
        auth.set_user_role(user.id, "user")
        print("已撤销账号的管理员权限。")


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        run(args)
    except AuthError as error:
        print(error.message, file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        print("需要在支持隐藏输入的终端确认密码，操作已取消。", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error):
        print("无法打开或更新账号数据库。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
