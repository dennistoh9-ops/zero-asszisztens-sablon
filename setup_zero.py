"""Zero első beállítása: üres adatbázis, cégadatok és levelezés. Minden adat ezen a gépen marad, a .gitignore kihagyja a feltöltésből.

Indítás:  engine\\.venv\\Scripts\\python.exe -X utf8 setup_zero.py
"""
import getpass
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / "engine" / "data" / "db.sqlite3"
CFG = ROOT / "engine" / "agent_ter" / "beallitas.json"
TABLE = "openoutreach_config_siteconfig"


def create_db(path=DB):
    """Üres adatbázis egyetlen, kitöltetlen beállítás-sorral. Meglévő adatbázishoz nem nyúl."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path)
    try:
        c.executescript((ROOT / "engine" / "schema.sql").read_text(encoding="utf-8"))
        cols = [r for r in c.execute(f"pragma table_info({TABLE})") if r[3] and r[4] is None and not r[5]]
        names = ["id"] + [r[1] for r in cols]
        vals = [1] + [0 if any(k in r[2].lower() for k in ("int", "bool", "real", "dec")) else "" for r in cols]
        c.execute(f"insert into {TABLE} ({', '.join(names)}) values ({', '.join('?' * len(vals))})", vals)
        c.commit()
    finally:
        c.close()
    return True


def save_mail(d, path=DB):
    c = sqlite3.connect(path)
    try:
        c.execute(f"update {TABLE} set operator_name=?, mailbox_address=?, mailbox_password=?, smtp_host=?, smtp_port=?, imap_host=?, imap_port=?, signature=?",
                  [d[k] for k in ("name", "address", "password", "smtp_host", "smtp_port", "imap_host", "imap_port", "signature")])
        c.commit()
    finally:
        c.close()


def save_company(company, owner, role, path=CFG):
    d = json.loads((path.parent / "beallitas.example.json").read_text(encoding="utf-8"))
    if path.exists():
        d.update(json.loads(path.read_text(encoding="utf-8-sig")))
    d.update(ceg=company, tulajdonos=owner, szerep=role)
    path.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def ask(q, default=""):
    return input(f"{q}{f' [{default}]' if default else ''}: ").strip() or default


def main():
    print("Új, üres adatbázis készült." if create_db() else "Az adatbázis már megvan, nem írtam felül.")
    company, owner = ask("A cég neve"), ask("Az Ön neve")
    save_company(company, owner, ask("A szerepe (például ügyvezető)"))
    if ask("Beállítja most a levelezést? (i/n)", "i").lower().startswith("i"):
        addr = ask("Email-cím")
        save_mail({"name": owner, "address": addr, "password": getpass.getpass("Az email jelszava (nem látszik gépelés közben): "),
                   "smtp_host": ask("SMTP-kiszolgáló"), "smtp_port": int(ask("SMTP-port", "465")),
                   "imap_host": ask("IMAP-kiszolgáló"), "imap_port": int(ask("IMAP-port", "993")), "signature": ask("Aláírás")})
    print("Kész. Indítás: START_ZERO.bat. Az API-kulcsokat és a Telegramot az Integrációk oldalon adhatja meg.")


if __name__ == "__main__":
    main()
