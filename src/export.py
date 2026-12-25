"""CSV export shared by every screen."""
import csv
import io

NOTICE = "Research use only. Not for diagnosis or treatment decisions."


def to_csv(rows):
    """CSV text with a Notice column, so the warning travels with every row."""
    columns = list(dict.fromkeys(key for row in rows for key in row)) + ["Notice"]
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=columns)
    writer.writeheader()
    for row in rows:
        # A leading =, +, -, @ would be run as a formula by spreadsheets; VCF IDs are user input.
        safe = {k: f"'{v}" if str(v).startswith(("=", "+", "-", "@", "\t", "\r")) else v for k, v in row.items()}
        writer.writerow({**safe, "Notice": NOTICE})
    return out.getvalue()
