import argparse
import random
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app import config, db, queue, worker

MERCHANTS = [
    "Sharma General Store", "Chai Point", "Apollo Pharmacy", "Uber India", "Airtel Broadband",
    "Amazon Pay", "Anita Verma", "Green Leaf Restaurant", "City Metro", "Raju Fruits",
]
FONTS = ["arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]


def load_font(size: int):
    for name in FONTS:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    raise SystemExit(f"install one of these fonts: {', '.join(FONTS)}")


def sample(rng: random.Random) -> dict:
    paid_at = datetime(2026, 11, 1) + timedelta(minutes=rng.randrange(25 * 24 * 60))
    return {
        "merchant": rng.choice(MERCHANTS),
        "amount_paise": rng.choice([rng.randrange(1, 999), rng.randrange(1000, 90000)]) * 100,
        "utr": str(rng.randrange(10**11, 10**12)),
        "paid_at": paid_at.isoformat(timespec="minutes"),
    }


def render(truth: dict, layout: int, path: Path, rng: random.Random) -> None:
    paid_at = datetime.fromisoformat(truth["paid_at"])
    amount = f"₹{truth['amount_paise'] // 100:,}"
    stamp = paid_at.strftime("%d %b %Y, %I:%M %p")
    rows = [
        [("Payment Successful", 36), (amount, 80), ("Paid to", 30), (truth["merchant"], 40),
         ("UPI transaction ID", 28), (truth["utr"], 32), (stamp, 30)],
        [(f"Paid to {truth['merchant']}", 38), (amount, 90), ("Completed", 30), (stamp, 30),
         (f"UPI Ref No: {truth['utr']}", 30)],
        [(amount, 72), (f"To: {truth['merchant']}", 36), ("Transaction Successful", 30),
         (paid_at.strftime("%d/%m/%Y %I:%M %p"), 28), (f"UTR: {truth['utr']}", 28)],
    ][layout]
    dark = rng.random() < 0.3
    image = Image.new("RGB", (720, 1000), "#121212" if dark else "white")
    draw = ImageDraw.Draw(image)
    y = 60
    for text, size in rows:
        draw.text((60, y), text, font=load_font(size), fill="#eeeeee" if dark else "#111111")
        y += size + 50
    scale = rng.uniform(0.55, 1.0)
    image = image.resize((int(720 * scale), int(1000 * scale)))
    image.save(path, "JPEG", quality=rng.randrange(35, 95))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    rng = random.Random(args.seed)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        config.DB_PATH = root / "eval.db"
        db.init()
        conn = db.connect()
        truths = {}
        for i in range(args.count):
            truth, path = sample(rng), root / f"{i}.jpg"
            render(truth, i % 3, path, rng)
            upload_id = conn.execute(
                "INSERT INTO uploads (sha256, path, filename, created_at) VALUES (?,?,?,0)",
                (str(i), str(path), path.name),
            ).lastrowid
            queue.enqueue(conn, upload_id)
            truths[upload_id] = truth

        started = datetime.now()
        while worker.run_once(conn):
            pass
        seconds = (datetime.now() - started).total_seconds()

        correct = dict.fromkeys(["merchant", "amount_paise", "utr", "paid_at"], 0)
        accepted = silent_errors = 0
        for row in conn.execute("SELECT * FROM transactions"):
            truth = truths[row["upload_id"]]
            matches = {}
            for field in correct:
                got, want = row[field], truth[field]
                if field == "merchant":
                    got, want = (str(v).replace(" ", "").lower() for v in (got, want))
                matches[field] = got == want
                correct[field] += matches[field]
            if row["status"] == "ok":
                accepted += 1
                silent_errors += not all(matches.values())
        conn.close()

    print(f"receipts: {args.count}  seconds per receipt: {seconds / args.count:.2f}")
    for field, value in correct.items():
        print(f"{field:14} {value / args.count:6.1%}")
    print(f"auto-accepted  {accepted / args.count:6.1%}")
    print(f"wrong but auto-accepted: {silent_errors}")


if __name__ == "__main__":
    main()
