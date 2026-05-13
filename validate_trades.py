import argparse
import datetime
import os
import re
import sys

import openpyxl

TENOR_THRESHOLDS = [
    (1, "ON"), (2, "TN"), (3, "SN"), (7, "1W"), (14, "2W"), (21, "3W"),
    (30, "1M"), (60, "2M"), (90, "3M"), (120, "4M"), (150, "5M"), (180, "6M"),
    (210, "7M"), (240, "8M"), (270, "9M"), (300, "10M"), (330, "11M"), (365, "1Y"),
]

CURRENCY_GELD_COLUMNS = {"EUR": 2, "USD": 5, "GBP": 8, "JPY": 11, "CHF": 14}

GELDHANDEL_SHEET = "Geldhandelsliste"
BLOOMBERG_SHEET = "Bloomberg Geldhandel"
TENOR_REGEX = re.compile(r"^\d+\)\s*(.+)$")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Validate Geldhandelsliste trades against Bloomberg reference rates."
    )
    parser.add_argument("--geldhandel", required=True, help="Path to Geldhandelsliste Excel file")
    parser.add_argument("--bloomberg", required=True, help="Path to Bloomberg Geldhandel Excel file")
    return parser.parse_args()


def load_bloomberg_rates(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    if BLOOMBERG_SHEET not in wb.sheetnames:
        print(f"Sheet '{BLOOMBERG_SHEET}' not found in {path}", file=sys.stderr)
        sys.exit(2)
    ws = wb[BLOOMBERG_SHEET]

    rates = {}
    for row in range(2, ws.max_row + 1):
        raw_tenor = ws.cell(row=row, column=1).value
        if not raw_tenor:
            continue
        m = TENOR_REGEX.match(str(raw_tenor).strip())
        if not m:
            continue
        tenor = m.group(1).strip()

        for currency, col in CURRENCY_GELD_COLUMNS.items():
            val = ws.cell(row=row, column=col).value
            if val is not None:
                rates[(currency, tenor)] = float(val)

    return rates


def map_days_to_tenor(days):
    for threshold, tenor in TENOR_THRESHOLDS:
        if threshold >= days:
            return tenor
    return None


def validate_row(row_num, ws, bloomberg_rates, now):
    errors = []

    currency = ws.cell(row=row_num, column=4).value
    if currency is None:
        return errors

    lfz_beginn = ws.cell(row=row_num, column=9).value
    lfz_ende = ws.cell(row=row_num, column=10).value
    lfz_tage = ws.cell(row=row_num, column=11).value
    prozent = ws.cell(row=row_num, column=12).value
    uhrz_handel = ws.cell(row=row_num, column=19).value

    # Check 1: Duration
    try:
        computed_days = (lfz_ende - lfz_beginn).days
        if computed_days != lfz_tage:
            errors.append(
                f"Row {row_num}: Duration mismatch: "
                f"(LfzEnde - LfzBeginn) = {computed_days} days, "
                f"but Lfz.Tage = {lfz_tage}"
            )
    except (TypeError, AttributeError):
        errors.append(
            f"Row {row_num}: Cannot compute duration: "
            f"LfzBeginn={lfz_beginn!r}, LfzEnde={lfz_ende!r}"
        )

    # Check 2: UhrzHandel within 30 minutes
    try:
        trade_time = datetime.datetime.strptime(str(uhrz_handel), "%H:%M:%S").time()
        trade_dt = datetime.datetime.combine(now.date(), trade_time)
        diff = now - trade_dt
        if diff.total_seconds() < 0:
            errors.append(
                f"Row {row_num}: UhrzHandel {uhrz_handel} is in the future "
                f"(current time: {now.strftime('%H:%M:%S')})"
            )
        elif diff.total_seconds() > 30 * 60:
            errors.append(
                f"Row {row_num}: UhrzHandel {uhrz_handel} is more than 30 minutes ago "
                f"(current time: {now.strftime('%H:%M:%S')}, "
                f"delta: {int(diff.total_seconds())}s)"
            )
    except (ValueError, TypeError):
        errors.append(f"Row {row_num}: Cannot parse UhrzHandel: {uhrz_handel!r}")

    # Check 3: Rate vs Bloomberg
    if lfz_tage is None:
        errors.append(f"Row {row_num}: Lfz.Tage is missing")
        return errors
    if prozent is None:
        errors.append(f"Row {row_num}: Prozent is missing")
        return errors

    tenor = map_days_to_tenor(lfz_tage)
    if tenor is None:
        errors.append(
            f"Row {row_num}: No Bloomberg tenor for {lfz_tage} days (exceeds maximum 365)"
        )
    else:
        key = (currency, tenor)
        if key not in bloomberg_rates:
            errors.append(
                f"Row {row_num}: No Bloomberg Geld rate for "
                f"{currency} {tenor} (mapped from {lfz_tage} days)"
            )
        else:
            expected = bloomberg_rates[key]
            if abs(float(prozent) - expected) > 1e-9:
                errors.append(
                    f"Row {row_num}: Rate mismatch for {currency} "
                    f"{tenor}: trade rate = {prozent}, "
                    f"Bloomberg Geld rate = {expected}"
                )

    return errors


def main():
    args = parse_args()

    for label, path in [("Geldhandelsliste", args.geldhandel), ("Bloomberg", args.bloomberg)]:
        if not os.path.isfile(path):
            print(f"{label} file not found: {path}", file=sys.stderr)
            sys.exit(2)

    try:
        bloomberg_rates = load_bloomberg_rates(args.bloomberg)
    except Exception as e:
        print(f"Failed to load Bloomberg file: {e}", file=sys.stderr)
        sys.exit(2)

    try:
        wb = openpyxl.load_workbook(args.geldhandel, data_only=True)
    except Exception as e:
        print(f"Failed to load Geldhandelsliste file: {e}", file=sys.stderr)
        sys.exit(2)

    if GELDHANDEL_SHEET not in wb.sheetnames:
        print(f"Sheet '{GELDHANDEL_SHEET}' not found in {args.geldhandel}", file=sys.stderr)
        sys.exit(2)
    ws = wb[GELDHANDEL_SHEET]

    now = datetime.datetime.now()
    all_errors = []

    for row in range(2, ws.max_row + 1):
        row_errors = validate_row(row, ws, bloomberg_rates, now)
        all_errors.extend(row_errors)

    if all_errors:
        for msg in all_errors:
            print(msg, file=sys.stderr)
        sys.exit(1)

    sys.exit(0)


if __name__ == "__main__":
    main()
